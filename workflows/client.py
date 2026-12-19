"""Trigger the starter flow from Python.

Local:    RENDER_USE_LOCAL_DEV=true python client.py "render workflows"
Deployed: RENDER_API_KEY=... WORKFLOW_SLUG=<slug> python client.py "render workflows"
"""

import json
import os
import sys

from render import Render

topic = sys.argv[1] if len(sys.argv) > 1 else "render workflows"
render = Render()

if os.environ.get("RENDER_USE_LOCAL_DEV") == "true":
    run = render.workflows.run_task("research_agent", [topic])
else:
    slug = os.environ.get("WORKFLOW_SLUG", "kg-research-agent")
    run = render.workflows.run_flow(f"{slug}/research_agent", [topic])

print(json.dumps(run.results, indent=2, default=str))
