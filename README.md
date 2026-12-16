# agent-usage-dashboard

One page that shows how much of the rate limits of your coding agents you have used:

- **Claude Code**: every account managed by [claude-swap](https://pypi.org/project/claude-swap/) (5-hour and weekly usage)
- **Codex**: 5-hour and weekly limits, read through `codex app-server`
- **OpenCode**: messages, tokens and cost per model over the last 5 hours, 24 hours and 7 days, from its local SQLite database

![Dashboard with demo data](docs/screenshot.png)

If you run several agents and several accounts, you otherwise find out that you hit a limit when the work stops.
This tells you earlier. A provider that is not installed is hidden.

Read-only, Python 3.9+ standard library only, no dependencies, no credentials are read or sent anywhere.

## Run

```sh
git clone https://github.com/samjansen-nlw/agent-usage-dashboard
cd agent-usage-dashboard
python3 agent_usage.py            # http://127.0.0.1:8801
python3 agent_usage.py --json     # print the data once and exit
python3 agent_usage.py --demo     # made-up data, for trying it out or screenshots
```

Options: `--port 8801`, `--bind 127.0.0.1` (comma-separated for more addresses).
**There is no authentication.** Only bind to addresses you trust, for example a VPN interface.
A systemd user unit is in `examples/agent-usage.service`.

## Configuration

Environment variables, all optional:

| variable | default |
|---|---|
| `CSWAP_DIR` | `~/.local/share/claude-swap` |
| `CODEX_BIN` | `codex` from `PATH` |
| `OPENCODE_DB` | `~/.local/share/opencode/opencode.db` |

## Limits

- The Claude numbers come from claude-swap's own usage cache, so they are as fresh as claude-swap's last check.
- OpenCode numbers cover this machine only.
- The Codex and OpenCode interfaces are not stable public APIs and may change.

## Contributing

Issues and pull requests are welcome. Support for more agents (Gemini CLI, Aider, ...) is the obvious next step.

## License

MIT
