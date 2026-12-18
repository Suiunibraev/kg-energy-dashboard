# Render Workflows starter

A small, separate Render Workflow used to learn the platform. It does not touch the dashboard, the API service or `render.yaml`.

`main.py` registers one durable flow and three tasks:

| Name | Kind | What it shows |
| --- | --- | --- |
| `research_agent` | flow | checkpointed steps, a step that fails once and retries, a caught `StepError` with a fallback, a 10 second durable sleep, and handing work to a task with `ctx.invoke` |
| `analyze_sources` | task | parallel fan-out with `ctx.run` and `asyncio.gather` |
| `analyze_source` | task | one child job with its own retry policy |
| `ping` | task | quick health check, returns `"pong"` |

The data is placeholder text, so no API keys are needed.

## Run locally

Needs Python 3.11+ and the Render CLI 2.42+.

```bash
cd workflows
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
render workflows dev -- .venv/bin/python main.py
```

In a second terminal:

```bash
render workflows flows list --local
render workflows start research_agent --local --input='["render workflows"]' -o json
render workflows tasks runs show <run-id> --local -o json
RENDER_USE_LOCAL_DEV=true .venv/bin/python client.py "render workflows"
```

The SDK is pinned below 1.16 because `render` 1.16.0 cannot read the local dev server's reply in CLI 2.45.0.
