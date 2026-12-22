"""The API must not say which seasons were dry or wet (KNOWN_ISSUES HY-01).

The flow is modelled. Checked against official Toktogul inflow, the old 20 % rule put 8 of 29 seasons in the wrong
class and its "in a row" count was 8 where the official record gives 2.
"""

import csv
import io
import re

import pytest

CLAIM = re.compile(r"\b(dry|drier|driest|wet|wetter|wettest)\b|in a row|below-average", re.I)
PATHS = ["/api/v1/overview", "/api/v1/water/flow", "/api/v1/water/seasons", "/api/v1/water/carryover"]


@pytest.mark.parametrize("path", PATHS)
def test_text_makes_no_dry_or_wet_claim(client, path):
    body = client.get(path).json()
    texts = [body["meta"]["method"], *body["meta"]["notes"]]
    texts += [m[k] for m in body["data"].get("metrics", []) for k in ("label", "detail")]
    claims = [t for t in texts if CLAIM.search(t.replace("does not show whether a season was dry or wet", ""))]
    assert claims == []


@pytest.mark.parametrize("path", PATHS[1:])
def test_flow_notes_name_the_model_and_the_official_inflow(client, path):
    notes = " ".join(client.get(path).json()["meta"]["notes"])
    assert "not a gauge measurement" in notes and "can differ from it" in notes


def test_overview_flow_metrics_say_modelled(client):
    metrics = {m["key"]: m for m in client.get("/api/v1/overview").json()["data"]["metrics"]}
    for key in ("season_deviation", "latest_month_flow"):
        assert "Modelled" in metrics[key]["label"]
        assert "can differ from official inflow" in metrics[key]["detail"]


def test_no_count_of_seasons_in_a_row(client):
    assert client.get("/api/v1/overview").json()["data"]["dry_season_streak"] is None
    assert client.get("/api/v1/water/seasons").json()["data"]["dry_season_streak"] is None


def test_pages_from_before_the_change_still_get_the_fields_they_read(client):
    """The page before 2026-12-22 reads these three. Without `classification` it would say that no season was more
    than 20 % below average, which is a new false statement. Remove this test with the fields (HY-01)."""
    data = client.get("/api/v1/water/seasons").json()["data"]
    assert data["threshold_pct"] == 20.0 and "dry_season_streak" in data
    for r in data["rows"]:
        expected = "dry" if r["anomaly_pct"] < -20 else "wet" if r["anomaly_pct"] > 20 else "near normal"
        assert r["classification"] == expected


def test_old_fields_are_marked_deprecated(client):
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    for model, field in [("SeasonRow", "classification"), ("SeasonsData", "dry_season_streak"),
                         ("SeasonsData", "threshold_pct"), ("OverviewData", "dry_season_streak")]:
        assert schemas[model]["properties"][field]["deprecated"] is True


@pytest.mark.parametrize("dataset", ["river-flow", "growing-seasons"])
def test_flow_exports_say_modelled_in_every_row(client, dataset):
    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/v1/exports/{dataset}.csv").text)))
    assert rows and {r["flow_basis"] for r in rows} == {"modelled (GloFAS), not measured; can differ from official inflow"}
    assert not {"classification", "dry_season_streak"} & set(rows[0])


def test_reservoir_note_does_not_say_that_volumes_are_not_public(client):
    """ICWC bulletins print the Toktogul volume after May 2025 too (KNOWN_ISSUES HY-02)."""
    meta = client.get("/api/v1/water/reservoirs").json()["meta"]
    assert "officials" not in meta["method"]  # Two of the four figures were published by the operator itself.
    notes = " ".join(meta["notes"])
    assert "Not a full record" in notes and "still print the volume" in notes
