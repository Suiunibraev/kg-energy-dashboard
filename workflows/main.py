"""Starter Render Workflow: a zero-key "research agent".

It shows the main Render Workflows features in one small file:

- a durable flow (``research_agent``) made of checkpointed steps (``ctx.step``)
- per-step retries, including a step that fails once on purpose and then succeeds
- a catchable ``StepError`` with a fallback step
- a durable sleep (``ctx.sleep``) that pauses the flow between steps
- handing heavier work to a registered task on its own compute (``ctx.invoke``)
- a task that fans out in parallel with ``ctx.run`` and ``asyncio.gather``

The data is placeholder text, so it needs no API keys. It is separate from the
dashboard code and does not touch the existing web service or render.yaml.
"""

import asyncio
import os

from render import FlowContext, Retry, TaskContext, Workflows
from render.workflows import StepError

app = Workflows()

STEP_RETRY = Retry(max_retries=2, wait_duration_ms=500, backoff_scaling=2.0)

# Tracks attempts of the flaky step inside one process, so the demo can show a retry.
_attempts: dict[str, int] = {}


# ---------- plain helpers, run inline as flow steps ----------


def search_sources(topic: str) -> list[dict]:
    """Pretend search. Returns placeholder notes for the topic."""
    return [
        {"source": "docs", "note": f"Core concepts for {topic}"},
        {"source": "examples", "note": f"Worked examples for {topic}"},
        {"source": "limits", "note": f"Limits and pricing notes for {topic}"},
    ]


def flaky_rank(topic: str, docs: list[dict]) -> list[dict]:
    """Fails on its first attempt in a process, then succeeds, to show step retries."""
    key = f"rank:{topic}"
    _attempts[key] = _attempts.get(key, 0) + 1
    if _attempts[key] == 1:
        raise RuntimeError("Simulated transient error (attempt 1). The step will retry.")
    return sorted(docs, key=lambda d: d["source"])


def always_fails(topic: str) -> None:
    raise RuntimeError(f"Simulated permanent failure for {topic}")


def synthesize(topic: str, analysis: dict) -> dict:
    has_key = bool(os.environ.get("OPENAI_API_KEY") or os.environ.get("ANTHROPIC_API_KEY"))
    bullets = "\n".join(f"- {p}" for p in analysis["points"])
    return {
        "topic": topic,
        "mode": "model-ready" if has_key else "zero-key-demo",
        "summary": f'Brief for "{topic}":\n{bullets}',
        "analysis_task_run_id": analysis["task_run_id"],
    }


# ---------- registered tasks, each run on its own compute ----------


@app.task(retry=Retry(max_retries=3, wait_duration_ms=1000, backoff_scaling=2.0))
def analyze_source(ctx: TaskContext, topic: str, doc: dict) -> str:
    return f"[{doc['source']}] {doc['note']} (topic: {topic})"


@app.task
async def analyze_sources(ctx: TaskContext, topic: str, docs: list[dict]) -> dict:
    """Fans out one child task per source, in parallel, and gathers the results."""
    points = await asyncio.gather(*(ctx.run(analyze_source, topic, d) for d in docs))
    return {"points": list(points), "task_run_id": ctx.metadata.task_run_id}


@app.task
def ping(ctx: TaskContext) -> str:
    """Smallest possible task, handy for checking that the service is up."""
    return "pong"


# ---------- the durable flow ----------


@app.flow
async def research_agent(ctx: FlowContext, topic: str) -> dict:
    # 1. Checkpointed step. On replay its recorded result is reused, not re-run.
    docs = await ctx.step("search_sources", search_sources, topic, retry=STEP_RETRY)

    # 2. A step that fails once and succeeds on retry.
    docs = await ctx.step("rank_sources", flaky_rank, topic, docs, retry=STEP_RETRY)

    # 3. A step that always fails. The flow catches StepError and runs a fallback.
    try:
        await ctx.step("optional_enrichment", always_fails, topic)
    except StepError:
        await ctx.step("enrichment_fallback", lambda t: f"Skipped enrichment for {t}", topic)

    # 4. Durable sleep. The flow pauses here and resumes after the wait.
    await ctx.sleep("10s")

    # 5. Hand the heavier work to a registered task on separate compute.
    analysis = await ctx.invoke(analyze_sources, topic, docs)

    # 6. Final checkpointed step.
    return await ctx.step("synthesize", synthesize, topic, analysis)


if __name__ == "__main__":
    app.start()
