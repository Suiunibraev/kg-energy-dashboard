import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND.parent))
sys.path.insert(0, str(BACKEND))  # backend first: the repo root has a legacy app.py


@pytest.fixture(scope="session")
def offline():
    """Force every upstream call to fail so tests use packaged data and run offline."""
    import energy_dashboard.data_sources as ds
    import energy_dashboard.water as w

    def boom(*_a, **_k):
        raise ConnectionError("offline test")

    mp = pytest.MonkeyPatch()
    mp.setattr(ds.requests, "get", boom)
    mp.setattr(w.requests, "get", boom)
    from app.core.cache import cache

    cache.clear()
    yield
    mp.undo()
    cache.clear()


@pytest.fixture(scope="session")
def client(offline):
    from fastapi.testclient import TestClient

    from app.core.config import settings
    from app.main import app

    settings.warm_cache_on_startup = False
    with TestClient(app) as c:
        yield c
