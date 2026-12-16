# Contributing

Thanks for helping out. Small, focused pull requests are easiest to review.

## Setup

No dependencies are needed to run the dashboard. To run the tests:

```sh
pip install pytest
pytest -q
```

`python3 agent_usage.py --demo` starts the dashboard with made-up data, so you can work on the page without any agent installed.

## Guidelines

- Keep it standard library only. A new dependency needs a good reason.
- Keep it read-only. The dashboard must never write to an agent's files or read credentials.
- A provider that is not installed must be hidden, not crash the page.
- Escape everything that ends up in the HTML (see `esc()` in the page script).
- Add or update a test when you change behavior.

## Adding a provider

Add a function that returns a dict (or raises `FileNotFoundError` when the tool is missing), register it in `collect()` and `demo()`, and add a section to the page. Gemini CLI and Aider are on the wish list.

## Reporting bugs

Open an issue with your OS, Python version and which providers you have installed. Please do not paste account e-mail addresses or tokens.
