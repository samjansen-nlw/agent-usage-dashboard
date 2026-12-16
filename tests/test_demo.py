import json, subprocess, sys, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_demo_json_has_all_providers():
    out = subprocess.run([sys.executable, "-I", str(ROOT / "agent_usage.py"), "--demo", "--json"],
                         capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    assert {"claude", "codex", "opencode"} <= set(data)
    assert len(data["claude"]["accounts"]) == 3


def test_missing_providers_are_hidden_not_fatal(tmp_path):
    env = {"CSWAP_DIR": str(tmp_path), "OPENCODE_DB": str(tmp_path / "none.db"), "CODEX_BIN": "", "PATH": "/nonexistent"}
    out = subprocess.run([sys.executable, "-I", str(ROOT / "agent_usage.py"), "--json"],
                         capture_output=True, text=True, check=True, env=env).stdout
    data = json.loads(out)
    assert all(data[k].get("unavailable") for k in ("claude", "codex", "opencode"))
