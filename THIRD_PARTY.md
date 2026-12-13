# References and optional components

Forkrail's core, dashboard, examples and fixtures in this repository are original. No third-party implementation, font, image asset or package is vendored. The optional packages and container images remain subject to their own upstream terms.

| Upstream | Role |
|---|---|
| [OpenTelemetry Python](https://github.com/open-telemetry/opentelemetry-python) · [license](https://github.com/open-telemetry/opentelemetry-python/blob/main/LICENSE) | SDK tracer, in-memory exporter and OTLP encoder for the optional integration |
| [Protocol Buffers](https://github.com/protocolbuffers/protobuf) · [license](https://github.com/protocolbuffers/protobuf/blob/main/LICENSE) | Optional OTLP message-to-dictionary conversion |
| [OTLP specification](https://opentelemetry.io/docs/specs/otlp/) and [GenAI tool conventions](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/execute-tool.md) | Wire-format and attribute references for an independently implemented adapter |
| [Playwright Python](https://github.com/microsoft/playwright-python), [Ruff](https://github.com/astral-sh/ruff), [setuptools](https://github.com/pypa/setuptools) | Optional browser checks, formatting and packaging |
| [Python container](https://github.com/docker-library/python), [NGINX unprivileged](https://github.com/nginx/docker-nginx-unprivileged) | Local multi-stage build and static hosting |

The OpenTelemetry name identifies the upstream technology; no endorsement is implied. This file does not grant a license for the project's original materials.
