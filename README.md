# Forkrail

**Would a cheaper agent policy still make the same decisions?** Replay it against recorded read-only tools, inspect the first different step, and block a release when evidence is missing.

[简体中文](README_CN.md) · [Download the offline demo](https://github.com/nickhuuu/forkrail/raw/refs/heads/main/docs/demo.html) · [Design & limits](docs/design.md) · [OpenTelemetry bridge](docs/otlp.md)

The included Chinese-language demo tells a deliberately uncomfortable story. Reading fewer documents looks like a win on the tuning set. On the holdout set, a travel-policy agent approves a ¥580 claim after reading a ¥620 limit. The third document would have lowered the limit to ¥520. The release gate catches the error.

![Offline replay comparing a baseline that reads the third rule with a candidate that stops early](docs/review.png)

## Try it

Download [`docs/demo.html`](docs/demo.html) with GitHub's **Download raw file** button and open it locally. The file contains the results of a complete Python run, not a remote service. No account, model credentials, build tools, or connection needed.

1. **回放审查 → 留出集 → H01**: click the fourth step on either side. Look at the rule the candidate never reads.
2. **调参集 → 增加重试**: inspect T09. A third identical tool attempt is missing. The candidate cannot claim a cost saving based on an unfinished run.
3. **策略寻优**: inspect the 72 tuning policies, export the selected policy lock, then compare the held-out evidence. Only the selected profile is evaluated on holdout.

### Reproduce from source

Python 3.11+; the core, CLI, built-in dataset and HTML report use the standard library only.

```sh
python -m forkrail build
python -m forkrail search --out pick.json
python -m forkrail verify pick.json --out result.json --junit gate.xml
```

Open `dist/index.html`. **The last command should exit 1** on the demo: the candidate regresses on a critical case. Exit 0 means success or a passed gate; 1 means blocked or no eligible policy; 2 means invalid input or I/O error. A successful HTML build is not a release decision.

| Synthetic split | Baseline exact | Candidate exact | Context weights | Recorded tool P95 |
|---|---:|---:|---:|---:|
| Tune | 16/16 | 16/16 | 21,539 → 11,878 | 928 → 928 ms |
| Holdout | 8/8 | 7/8 | 11,168 → 5,683 | 904 → 633 ms |

These are **authored examples and synthetic resource weights**. They are not measurements of a deployed model, an actual token bill or a production performance improvement. The holdout distribution shift was intentional.

## What runs

- **Tool replay.** Each trace gets fresh per-request queues keyed by tool name and canonical JSON arguments. Repeated calls consume observations in order. An unseen request ends the run as `unknown`; the reader has no live fallback.
- **Paired grading.** A policy receives the request and reader, not reference labels. The built-in grader requires both the verdict and citations. A new critical failure cannot be offset by unrelated improvements.
- **Budgeted search.** Sweep read depth, retry count, relevance floor and rule selection. Among eligible profiles, minimize context weights and then P95. A lock binds the selection to the dataset fingerprints, gate settings and grid. Verification recomputes selection before testing the winner.
- **Inspectable evidence.** JSON, JUnit XML, and a self-contained HTML report expose the decisions. View a three-objective frontier or the nearest passing tuning configuration measured in changed knobs.

The demo is a **deterministic orchestration policy**, not an LLM simulator. Replay is valid only for independent reads whose outcomes remain stable under the tested changes. There is no support for replaying writes, hidden state, new prompts, or unobserved model responses. A first difference is a debugging lead, not proof of causation.

## Connect real reads

```sh
python -m examples.sqlite_replay
python -m examples.otlp_replay
```

The [SQLite example](examples/sqlite_replay.py) actually queries a local inventory, closes the database, then compares a correct policy, a boundary regression and an unrecorded SKU. The inventory is fictional. The [OTLP example](examples/otlp_replay.py) reads a synthetic JSON trace.

For a live **local** integration, install the optional OpenTelemetry Python SDK in a virtual environment. It instruments two real SQLite reads, encodes spans in memory, then runs offline comparisons with new database connections forbidden.

```sh
python -m pip install -e '.[otel]'
python -m examples.otel_sdk
```

The adapter accepts an [explicit OTLP/JSON subset](docs/otlp.md): serial read-only `execute_tool` spans with arguments, results or typed errors, and an explicit `forkrail.context.tokens` weight. Typical exported traces may not include these fields.

## Run your own checks

```sh
python -m forkrail validate --data cases.jsonl
python -m forkrail gate k2-r1-s50-latest --data cases.jsonl --min-saving 10 --out result.json
python -m forkrail build --data cases.jsonl --out dist/index.html
```

The CLI understands the [expense contract](docs/design.md#expense-contract). Other domains use the Python SDK: pass trusted policy functions to `forkrail.compare`. It is dependency injection, **not** a sandbox. Do not use untrusted policy code. Reports contain requests, labels and returned tool data. Sanitize the input before recording.

## Serve the demo

```sh
docker compose up --build -d
# http://127.0.0.1:8080/
docker compose down
```

The multi-stage [Dockerfile](Dockerfile) serves only the generated static report. Compose binds to loopback, not the public internet. Alternatively copy `dist/index.html` to an existing static server. See [deployment and test notes](CONTRIBUTING.md). No deployment is needed for the demo.

## Background

[Anthropic's agent evaluation guide](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) distinguishes a trajectory from the outcome it produced. [OpenTelemetry](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/execute-tool.md) provides a vocabulary for tool spans. [Microsoft Waza](https://github.com/microsoft/waza) covers broader skill evaluation; [AgentVCR](https://github.com/Victorchatter/AgentVCR) covers capture and playback. Forkrail focuses on the narrower intersection of **supported policy changes, constrained selection, and a reproducible veto**. See [dependencies and attribution](THIRD_PARTY.md).
