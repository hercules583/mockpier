# MockPier

For a sandbox request, read [the short agent workflow](skills/mockpier/SKILL.md) first. Use the checked-out version of the examples and CLI together. The built-in examples need Python 3.10+, loopback sockets and no third-party packages.

For contributions, preserve uncommitted work. Keep client-facing changes documented in both READMEs. Run `python -m unittest discover -s tests -v` and `node --check mockpier/static/app.js`. Verify exported ZIPs from a separate directory. A new runtime module also belongs in the file list in `mockpier/bundle.py`. Keep top-level launcher scripts in sync with `mockpier/kit`.

Use fictional data. Keep databases, credentials, traces from customer systems and generated artifacts out of Git. See [the roadmap](ROADMAP.md) for open work and [contributing notes](CONTRIBUTING.md) for release checks.
