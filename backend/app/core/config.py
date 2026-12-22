from __future__ import annotations

import os
import sys
from pathlib import Path

# Make the shared ``energy_dashboard`` package importable when the backend runs from /backend.
REPO_ROOT = Path(__file__).resolve().parents[3]
if (REPO_ROOT / "energy_dashboard").is_dir() and str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))


def _list(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


class Settings:
    api_prefix = "/api/v1"
    # The iPhone app (mobile/) serves its own files from capacitor://localhost. Always allowed, so a deployment's
    # CORS_ORIGINS setting cannot leave the app without analysis.
    cors_origins = _list("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000") + ["capacitor://localhost"]
    cors_origin_regex = os.getenv("CORS_ORIGIN_REGEX", r"https://.*\.vercel\.app")
    national_ttl_seconds = int(os.getenv("NATIONAL_CACHE_TTL", "3600"))
    water_ttl_seconds = int(os.getenv("WATER_CACHE_TTL", "21600"))
    warm_cache_on_startup = os.getenv("WARM_CACHE_ON_STARTUP", "true").lower() == "true"


settings = Settings()
