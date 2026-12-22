"""The 30-day rain is ranked against past years only when both come from comparable sources (KNOWN_ISSUES WX-12).

Station comparison of 2026-12-22 (docs/MATHEMATICS.md 15.6): ERA5 and ECMWF differ in wetness by a factor that changes from
place to place, so a rank of one against the other reports a dry period where there is none. SYNTHETIC inputs.
"""
import datetime as dt

import pytest

from app.fieldanalysis import drought, service
from tests.test_fa_ecmwf import make_tile, run_ecmwf
from tests.test_fa_era5 import _om_days, era5_fetch, synthetic_tile

SENTENCE_KEYS = ("p30Percentile", "cwb30Percentile", "years", "n")


def _wet_history(*a):
    """35 past years that are all wetter than the current window: a rank would be 0 and raise a notice."""
    return {"years": "1991-2025", "n": 35, "p30": [500.0] * 35, "cwb30": [400.0] * 35, "source": "SYNTHETIC archive"}


def _assert_withheld(out, current):
    b = out["baseline"]
    assert out["indicators"]["p30Mm"] is not None  # the measured window itself is still given
    assert out["notice"] is None
    assert b["status"] == "withheld" and b["reason"] == "precipitation_sources_differ" and b["comparable"] is False
    assert b["currentSource"] == current and b["baselineSource"] == "era5"
    assert not any(k in b for k in SENTENCE_KEYS)


def test_ecmwf_rain_is_not_ranked_against_era5_tiles():
    fetch = era5_fetch(synthetic_tile(p=20.0, e=0.5))
    _assert_withheld(run_ecmwf(make_tile(), fetch_baseline=fetch), "ecmwf-ifs")
    assert fetch.calls == []  # a baseline that cannot be used is not downloaded


def test_ecmwf_rain_is_not_ranked_against_the_archive(monkeypatch):
    monkeypatch.setattr(service, "_baseline", _wet_history)
    _assert_withheld(run_ecmwf(make_tile()), "ecmwf-ifs")


def test_open_meteo_forecast_rain_is_not_ranked_against_era5(monkeypatch):
    monkeypatch.setattr(service, "_baseline", lambda *a: pytest.fail("the archive must not be requested"))
    out = service._summarize(_om_days(), {"gridElevationM": 800.0}, 42.8, 74.6, "2026-12-11", None, None,
                             cwb_et0="provider", head={}, extra_flags=[], src={})
    _assert_withheld(out, "open-meteo-forecast")


def test_incomplete_window_keeps_its_own_state():
    out = run_ecmwf(make_tile(missing_dates={"2026-12-10"}))
    assert out["indicators"]["p30Mm"] is None and out["baseline"] == {"status": "unavailable"} and out["notice"] is None


def test_comparable_sources_are_ranked_and_marked(monkeypatch):
    monkeypatch.setattr(service, "_baseline", _wet_history)
    monkeypatch.setattr(drought, "COMPARABLE_PRECIP", frozenset({("open-meteo-forecast", "era5-open-meteo-archive")}))
    out = service._summarize(_om_days(), {"gridElevationM": 800.0}, 42.8, 74.6, "2026-12-11", None, None,
                             cwb_et0="provider", head={}, extra_flags=[], src={})
    assert out["baseline"]["comparable"] is True and out["baseline"]["p30Percentile"] == 0.0
    assert out["notice"]["level"] == "dry_period"


def test_only_listed_pairs_or_one_source_are_comparable():
    assert drought.precip_comparable("era5-tiles", "era5-tiles")
    for current in ("ecmwf-ifs", "open-meteo-forecast", "", "something-new"):
        for baseline in (drought.ERA5_TILES, drought.ERA5_ARCHIVE):
            assert not drought.precip_comparable(current, baseline)


def _tiles_down(lat0, lon0):
    raise service.ProviderError("era5-baseline-store", "http_error", "HTTP 500")


def test_listing_the_tiles_does_not_also_allow_the_archive(monkeypatch):
    """Pre-check of c5882fb, F1: DALA's ERA5 tiles and Open-Meteo's archive pick different cells, so each is listed on its own."""
    monkeypatch.setattr(service, "_baseline", lambda *a: pytest.fail("the archive is not listed as comparable"))
    monkeypatch.setattr(drought, "COMPARABLE_PRECIP", frozenset({(drought.ECMWF_IFS, drought.ERA5_TILES)}))
    out = run_ecmwf(make_tile(), fetch_baseline=_tiles_down)
    assert out["baseline"] == {"status": "unavailable", "reason": "http_error"} and out["notice"] is None
    ok = run_ecmwf(make_tile(), fetch_baseline=era5_fetch(synthetic_tile(p=1.0, e=0.5)))["baseline"]
    assert ok["comparable"] is True and ok["p30Percentile"] is not None


def test_listing_the_archive_does_not_also_allow_the_tiles(monkeypatch):
    monkeypatch.setattr(service, "_baseline", _wet_history)
    monkeypatch.setattr(drought, "COMPARABLE_PRECIP", frozenset({(drought.ECMWF_IFS, drought.ERA5_ARCHIVE)}))
    fetch = era5_fetch(synthetic_tile(p=1.0, e=0.5))
    b = run_ecmwf(make_tile(), fetch_baseline=fetch)["baseline"]
    assert fetch.calls == [] and b["source"] == "SYNTHETIC archive" and "fallbackFrom" not in b and b["comparable"] is True
