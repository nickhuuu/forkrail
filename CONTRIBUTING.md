# Development and deployment

Use Python 3.11 or newer. The core is dependency-free. Run from the repository root:

```sh
python -m unittest discover -s tests
python -m examples.sqlite_replay
python -m examples.otlp_replay
python -m forkrail build --out docs/demo.html
```

Install optional tools in a virtual environment:

```sh
python -m pip install -e '.[dev,otel]'
python -m playwright install --only-shell chromium
ruff check .
ruff format --check .
python -m examples.otel_sdk
python -m tests.browser_smoke
```

The browser smoke test runs against a local file in an offline browser context at 1440, 820, 390 and 320 px. To use an existing test browser, set `FORKRAIL_CHROMIUM` to its executable. The test checks that the UI's downloaded JSON and lock match the CLI exactly.

## Change boundaries

- `forkrail/replay.py` and `score.py`: domain-neutral read replay and paired grading.
- `forkrail/expense.py`, `lab.py`: domain rules, split controls, constrained search and report index.
- `forkrail/otlp.py`: explicit OTLP compatibility subset. Reject data rather than guess.
- `forkrail/web/`: the report renderer. Do not introduce remote resources.
- `examples/make_demo.py`: authored scenario labels. Regenerate the JSONL with `python -m examples.make_demo > forkrail/data/expense-v1.jsonl` in a UTF-8 shell. When intentionally revising the public benchmark, update the two reviewed split fingerprints in `DEMO_DIGESTS`. Never derive labels from candidate output.
- `docs/demo.html`: generated artifact. Rebuild it from the bundled synthetic corpus only. The screenshot is a capture of the actual offline dashboard.

For changes, include a failing example, explain what evidence the new policy can observe, and test both the supported and missing-data paths. Do not commit raw production traces, private labels, credentials or customer data. Until an explicit source license is selected, this is a review repository; the notes here are not a grant of reuse rights.

## Static hosting

`docker compose up --build -d` builds the public demo and serves it at `http://127.0.0.1:8080/`. The builder uses Python; the runtime runs as a non-root user and contains only the generated report alongside the base image's static-server files. The compose configuration binds to loopback with a read-only root filesystem and writable temporary storage. Stop with `docker compose down`.

For an existing server, generate `dist/index.html` and copy that file to a directory readable by the server. Use an authenticated, access-controlled origin for any non-public report. The report contains data; it has no login layer. For repeatable production deployments pin tested base-image digests instead of relying on the demo's rolling tags. Do not publish a sensitive report as a CI artifact.

In release pipelines, retain the ordinary nonzero exit status of `verify`. The repository's own workflow explicitly expects exit 1 because this particular synthetic regression must be detected.
