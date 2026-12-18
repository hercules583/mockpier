# Contributing to MockPier

Use Python 3.10+ and Node for the JavaScript syntax check. No web build, remote service, database server or production key is required.

```sh
python -m unittest discover -s tests -v
node --check mockpier/static/app.js
python start.py
```

Before sending a change, exercise the dashboard in both languages. Run the example, change a state and fast-forward an event. Generate a partner ZIP, extract into an empty directory and repeat its self-test. Update the package's launcher copies in `mockpier/kit` if changing the top-level launchers.

For a new provider, submit an original, synthetic JSON contract, an example journey, expected results and limitations. Do not commit customer traces, credentials, real names, production endpoints, vendor secrets or generated databases. Avoid implying official SDK compatibility.

Please report reproducible issues with a minimal synthetic contract, commands, platform and expected result. For private security reports use GitHub's private vulnerability reporting if enabled. Never post keys or real customer information in issues.
