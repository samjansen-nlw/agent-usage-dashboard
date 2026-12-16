#!/usr/bin/env python3
"""agent-usage-dashboard: one page showing the rate-limit usage of your coding agents.

Providers (each one is optional and disappears when it is not set up):
  * Claude Code accounts, read from claude-swap (https://pypi.org/project/claude-swap/)
  * Codex, via `codex app-server` (account/rateLimits/read)
  * OpenCode, token and cost totals from its local SQLite database

Read-only, standard library only. Nothing leaves your machine; no credentials are read.
"""
import argparse
import json
import os
import select
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOME = os.path.expanduser("~")
CSWAP_DIR = os.environ.get("CSWAP_DIR", os.path.join(HOME, ".local/share/claude-swap"))
OPENCODE_DB = os.environ.get("OPENCODE_DB", os.path.join(HOME, ".local/share/opencode/opencode.db"))
CODEX_BIN = os.environ.get("CODEX_BIN") or shutil.which("codex")

_cache, _lock = {}, threading.Lock()


def cached(key, ttl, fn):
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
    try:
        value = fn()
    except FileNotFoundError:
        value = {"unavailable": True}
    except Exception as exc:  # one broken provider must not break the page
        value = {"error": str(exc)[:200]}
    with _lock:
        _cache[key] = (time.time(), value)
    return value


def claude():
    with open(os.path.join(CSWAP_DIR, "sequence.json")) as f:
        active = json.load(f).get("activeAccountNumber")
    with open(os.path.join(CSWAP_DIR, "cache/usage.json")) as f:
        accounts = json.load(f)["accounts"]
    out = []
    for num, acc in sorted(accounts.items(), key=lambda kv: int(kv[0])):
        good = acc.get("lastGood") or {}
        out.append({
            "number": int(num), "email": acc.get("email"), "active": int(num) == active,
            "five_hour": good.get("five_hour"), "week": good.get("seven_day"),
            "updated": acc.get("fetchedAt"), "error": acc.get("lastError"),
        })
    return {"accounts": out}


def codex():
    if not CODEX_BIN:
        raise FileNotFoundError("codex")
    proc = subprocess.Popen([CODEX_BIN, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    try:
        def send(obj):
            proc.stdin.write(json.dumps(obj) + "\n")
            proc.stdin.flush()

        def wait_for(msg_id, timeout=10):
            end = time.time() + timeout
            while time.time() < end:
                ready, _, _ = select.select([proc.stdout], [], [], 0.5)
                if not ready:
                    continue
                line = proc.stdout.readline()
                if not line:
                    break
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if data.get("id") == msg_id:
                    return data
            raise RuntimeError("no answer from codex app-server")

        send({"id": 1, "method": "initialize",
              "params": {"clientInfo": {"name": "agent-usage-dashboard", "version": "0.1"}}})
        wait_for(1)
        send({"method": "initialized"})
        send({"id": 2, "method": "account/rateLimits/read"})
        limits = wait_for(2)["result"]["rateLimits"]

        def window(w):
            if not w:
                return None
            return {"pct": w["usedPercent"], "resets_ts": w["resetsAt"], "minutes": w["windowDurationMins"]}

        return {"plan": limits.get("planType"), "five_hour": window(limits.get("primary")),
                "week": window(limits.get("secondary")), "reached": limits.get("rateLimitReachedType")}
    finally:
        proc.kill()


def opencode():
    if not os.path.exists(OPENCODE_DB):
        raise FileNotFoundError(OPENCODE_DB)
    db = sqlite3.connect(f"file:{OPENCODE_DB}?mode=ro", uri=True, timeout=5)
    try:
        now = int(time.time() * 1000)
        result = {}
        for name, hours in (("five_hour", 5), ("day", 24), ("week", 168)):
            since = now - hours * 3600 * 1000
            rows = db.execute(
                """select json_extract(data,'$.providerID'), json_extract(data,'$.modelID'), count(*),
                          sum(coalesce(json_extract(data,'$.tokens.input'),0)),
                          sum(coalesce(json_extract(data,'$.tokens.output'),0)),
                          sum(coalesce(json_extract(data,'$.tokens.cache.read'),0)),
                          sum(coalesce(json_extract(data,'$.cost'),0))
                   from message where json_extract(data,'$.role')='assistant' and time_created>=?
                   group by 1,2 order by 3 desc""", (since,)).fetchall()
            result[name] = [{"provider": r[0], "model": r[1], "messages": r[2], "input": r[3],
                             "output": r[4], "cache": r[5], "cost": round(r[6] or 0, 4)} for r in rows]
        return result
    finally:
        db.close()


DEMO = False


def demo():
    now = time.time()
    win = lambda pct, h: {"pct": pct, "clock": time.strftime("%a %H:%M", time.localtime(now + h * 3600))}
    return {"now": now,
            "claude": {"accounts": [
                {"number": 1, "email": "alice@example.com", "active": False, "five_hour": win(93, 1.5), "week": win(71, 60), "error": None},
                {"number": 2, "email": "alice.work@example.com", "active": True, "five_hour": win(34, 3), "week": win(48, 90), "error": None},
                {"number": 3, "email": "ci-bot@example.com", "active": False, "five_hour": win(8, 4), "week": win(12, 120), "error": None}]},
            "codex": {"plan": "pro", "reached": None,
                      "five_hour": {"pct": 22, "resets_ts": now + 2 * 3600, "minutes": 300},
                      "week": {"pct": 57, "resets_ts": now + 70 * 3600, "minutes": 10080}},
            "opencode": {
                "five_hour": [{"provider": "anthropic", "model": "claude-sonnet", "messages": 41, "input": 182000, "output": 21000, "cache": 1900000, "cost": 0.83}],
                "day": [{"provider": "anthropic", "model": "claude-sonnet", "messages": 188, "input": 910000, "output": 96000, "cache": 8400000, "cost": 3.9},
                        {"provider": "openai", "model": "gpt-5-codex", "messages": 23, "input": 120000, "output": 18000, "cache": 640000, "cost": 0.61}],
                "week": [{"provider": "anthropic", "model": "claude-sonnet", "messages": 902, "input": 4800000, "output": 510000, "cache": 41000000, "cost": 19.4},
                         {"provider": "openai", "model": "gpt-5-codex", "messages": 140, "input": 760000, "output": 99000, "cache": 3900000, "cost": 3.7}]}}


def collect():
    if DEMO:
        return demo()
    return {"now": time.time(),
            "claude": cached("claude", 20, claude),
            "codex": cached("codex", 120, codex),
            "opencode": cached("opencode", 60, opencode)}


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Agent usage</title><style>
:root{--bg:#0b0d10;--card:#14181d;--line:#262c34;--tx:#e8ecf1;--dim:#9aa5b1;--ok:#4cc38a;--warn:#f0b429;--bad:#ff6b6b;--acc:#6ea8fe}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:15px/1.5 system-ui,sans-serif;padding:14px;max-width:1100px;margin-inline:auto;overflow-x:hidden}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:28px 0 10px;color:var(--acc)}.sub{color:var(--dim);font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;min-width:0}.card.act{border-color:var(--acc)}
.top{display:flex;justify-content:space-between;gap:8px;margin-bottom:8px;font-weight:600}.top span{min-width:0;overflow-wrap:anywhere}
.tag{font-size:12px;color:var(--bg);background:var(--acc);border-radius:99px;padding:1px 8px}
.row{margin:8px 0}.lab{display:flex;justify-content:space-between;font-size:13px;color:var(--dim)}.lab b{color:var(--tx)}
.bar{height:10px;background:#222a33;border-radius:99px;overflow:hidden;margin-top:3px}.bar i{display:block;height:100%}
.tw{overflow-x:auto}table{min-width:520px;width:100%;border-collapse:collapse;font-size:13px}
td,th{padding:5px 8px;border-bottom:1px solid var(--line);text-align:left}th{color:var(--dim);font-weight:500}td.n,th.n{text-align:right}.err{color:var(--bad)}
</style></head><body>
<h1>Agent usage</h1><div class="sub" id="upd">loading…</div>
<div id="claude-s"><h2>Claude Code accounts</h2><div class="grid" id="claude"></div></div>
<div id="codex-s"><h2>Codex</h2><div class="grid" id="codex"></div></div>
<div id="oc-s"><h2>OpenCode (local database)</h2><div id="oc"></div></div>
<script>
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const col=p=>p>=90?'var(--bad)':p>=70?'var(--warn)':'var(--ok)';
const word=p=>p>=90?'almost out':p>=70?'watch out':'plenty left';
function bar(l,p,reset){if(p==null)return`<div class="row"><div class="lab"><span>${l}</span><b>unknown</b></div></div>`;
return`<div class="row"><div class="lab"><span>${l}</span><b>${Math.round(p)}% · ${word(p)}</b></div><div class="bar"><i style="width:${Math.min(100,p)}%;background:${col(p)}"></i></div><div class="lab"><span>resets ${esc(reset||'?')}</span></div></div>`}
const tm=ts=>new Date(ts*1000).toLocaleString([],{weekday:'short',hour:'2-digit',minute:'2-digit'});
const n=x=>x>=1e6?(x/1e6).toFixed(1)+'M':x>=1e3?(x/1e3).toFixed(1)+'k':x;
function section(id,d,render){const s=document.getElementById(id+'-s');
 if(d.unavailable){s.hidden=true;return}s.hidden=false;
 document.getElementById(id).innerHTML=d.error?`<div class="err">${esc(d.error)}</div>`:render(d)}
async function go(){const d=await (await fetch('/api/usage')).json();
document.getElementById('upd').textContent='Updated '+new Date(d.now*1000).toLocaleTimeString()+' · refreshes every 30 s';
section('claude',d.claude,c=>c.accounts.map(a=>`<div class="card${a.active?' act':''}"><div class="top"><span>${esc(a.number)}. ${esc(a.email)}</span>${a.active?'<span class="tag">active</span>':''}</div>${bar('5 hours',a.five_hour&&a.five_hour.pct,a.five_hour&&a.five_hour.clock)}${bar('Week',a.week&&a.week.pct,a.week&&a.week.clock)}${a.error?`<div class="err">error: ${esc(a.error)}</div>`:''}</div>`).join(''));
section('codex',d.codex,x=>`<div class="card"><div class="top"><span>Codex (${esc(x.plan||'?')})</span></div>${bar('5 hours',x.five_hour&&x.five_hour.pct,x.five_hour&&tm(x.five_hour.resets_ts))}${bar('Week',x.week&&x.week.pct,x.week&&tm(x.week.resets_ts))}${x.reached?`<div class="err">limit reached: ${esc(x.reached)}</div>`:''}</div>`);
section('oc',d.opencode,o=>['five_hour','day','week'].map(k=>{const lab={five_hour:'Last 5 hours',day:'Last 24 hours',week:'Last 7 days'}[k];const r=o[k];
return`<div class="card" style="margin-bottom:12px"><div class="top"><span>${lab}</span></div>`+(r.length?`<div class="tw"><table><tr><th>Model</th><th class="n">Messages</th><th class="n">Input</th><th class="n">Output</th><th class="n">Cache</th><th class="n">Cost</th></tr>${r.slice(0,8).map(m=>`<tr><td>${esc(m.provider)}/${esc(m.model)}</td><td class="n">${esc(m.messages)}</td><td class="n">${n(m.input)}</td><td class="n">${n(m.output)}</td><td class="n">${n(m.cache)}</td><td class="n">$${esc(m.cost)}</td></tr>`).join('')}</table></div>`:'<div class="sub">no usage</div>')+'</div>'}).join(''))}
go();setInterval(go,30000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/api/usage"):
            body, ctype = json.dumps(collect()).encode(), "application/json"
        elif self.path in ("/", "/index.html"):
            body, ctype = PAGE.encode(), "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    ap = argparse.ArgumentParser(description="Usage dashboard for Claude Code, Codex and OpenCode.")
    ap.add_argument("--bind", default="127.0.0.1",
                    help="comma-separated addresses to listen on (default 127.0.0.1; there is no authentication)")
    ap.add_argument("--port", type=int, default=8801)
    ap.add_argument("--demo", action="store_true", help="show made-up data (for screenshots)")
    ap.add_argument("--json", action="store_true", help="print the data once as JSON and exit")
    args = ap.parse_args()
    global DEMO
    DEMO = args.demo
    if args.json:
        print(json.dumps(collect(), indent=2))
        return
    hosts = args.bind.split(",")
    for host in hosts[1:]:
        threading.Thread(target=lambda h=host: ThreadingHTTPServer((h, args.port), Handler).serve_forever(),
                         daemon=True).start()
    print(f"Listening on http://{hosts[0]}:{args.port}", file=sys.stderr)
    ThreadingHTTPServer((hosts[0], args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
