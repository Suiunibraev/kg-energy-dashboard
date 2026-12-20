"""Native-library self-check (KNOWN_ISSUES PROD-01, 2026-12-20).

Production answered 500 to every satellite request because ``rasterio`` could not load
(``libexpat.so.1`` missing from the image) while ``/health`` and ``/status`` stayed green. These tests
cover the self-check that the image build now runs, the readiness flag in ``/status``, and that the
Dockerfile keeps both the library and the build-time check. The image itself is built and checked by
the ``backend-image`` CI job; nothing here replaces that.
"""

import builtins
import json
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from app.fieldanalysis import selfcheck
from app.main import app

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"


def _block_rasterio(monkeypatch):
    """Make ``import rasterio`` fail the way it did on production."""
    real_import = builtins.__import__

    def fake(name, *a, **k):
        if name == "rasterio" or name.startswith("rasterio."):
            raise ImportError("libexpat.so.1: cannot open shared object file: No such file or directory")
        return real_import(name, *a, **k)

    for mod in [m for m in sys.modules if m == "rasterio" or m.startswith("rasterio.")]:
        monkeypatch.delitem(sys.modules, mod)
    monkeypatch.setattr(builtins, "__import__", fake)


def test_selfcheck_passes_and_reports_versions():
    v = selfcheck.run()
    assert set(v) == {"rasterio", "gdal", "pyproj", "proj", "shapely", "geos"}
    assert all(isinstance(x, str) and x for x in v.values())


def test_selfcheck_command_exits_zero_when_ready():
    r = subprocess.run([sys.executable, "-m", "app.fieldanalysis.selfcheck"], cwd=BACKEND, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads(r.stdout)["ready"] is True


def test_selfcheck_command_fails_when_rasterio_cannot_load(monkeypatch, capsys):
    _block_rasterio(monkeypatch)
    assert selfcheck.main() == 1
    out = json.loads(capsys.readouterr().out)
    assert out["ready"] is False and "libexpat" in out["error"]


def test_status_reports_raster_ready():
    selfcheck.raster_ready.cache_clear()
    assert TestClient(app).get("/api/v1/fields/analysis/status").json()["rasterReady"] is True


def test_status_reports_raster_not_ready_when_rasterio_cannot_load(monkeypatch):
    selfcheck.raster_ready.cache_clear()
    _block_rasterio(monkeypatch)
    try:
        r = TestClient(app).get("/api/v1/fields/analysis/status")
        assert r.status_code == 200
        assert r.json()["rasterReady"] is False
    finally:
        selfcheck.raster_ready.cache_clear()


def test_dockerfile_installs_libexpat_and_runs_the_selfcheck():
    text = (BACKEND / "Dockerfile").read_text()
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    assert any("apt-get install" in ln and "libexpat1" in ln for ln in lines), "libexpat1 must be installed in the image"
    run_check = [i for i, ln in enumerate(lines) if ln.startswith("RUN") and "app.fieldanalysis.selfcheck" in ln]
    copy_app = [i for i, ln in enumerate(lines) if ln.startswith("COPY backend/app/")]
    assert run_check and copy_app and run_check[0] > copy_app[0], "the build must run the self-check after copying the app"


def test_ci_builds_the_backend_image():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "docker build -f backend/Dockerfile" in ci
    assert "app.fieldanalysis.selfcheck" in ci
