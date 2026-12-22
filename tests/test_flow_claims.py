"""The Streamlit app must not say which seasons were dry or wet (docs/KNOWN_ISSUES.md HY-01)."""

import re
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from energy_dashboard import data_sources, water
from energy_dashboard.ui import irrigation_season_chart

ROOT = Path(__file__).resolve().parents[1]
CLAIM = re.compile(
    r"growing seasons were dry|(dry|wet)(ter|test)? (and wet )?(growing )?seasons|wetter or drier|in a row|"
    r"no longer published|stopped being published|below-average growing|less river water|red bars|teal bars",
    re.I,
)


@pytest.fixture()
def offline(monkeypatch):
    """No network: the app falls back to the packaged data."""

    def refuse(*args, **kwargs):
        raise water.requests.ConnectionError("offline test")

    monkeypatch.setattr(water.requests, "get", refuse)
    monkeypatch.setattr(data_sources.requests, "get", refuse)
    monkeypatch.setattr(water.requests.Session, "request", refuse)


def page_text(at: AppTest) -> str:
    parts = [e.value for e in [*at.markdown, *at.caption, *at.info, *at.warning, *at.error]]
    parts += [f"{m.label} {m.value} {m.delta} {m.help}" for m in at.metric]
    return "\n".join(str(p) for p in parts)


@pytest.mark.parametrize("page", ["Home", "Water & farming", "About the data"])
def test_page_makes_no_dry_or_wet_claim(offline, page):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    if page != "Home":
        at.sidebar.radio[0].set_value(page).run()
    assert not at.exception
    text = page_text(at)
    assert CLAIM.findall(text) == []
    assert re.search(r"[Mm]odelled", text) and re.search(r"can differ from (the )?official", text)


def test_river_metrics_are_not_red_or_green(offline):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    at.sidebar.radio[0].set_value("Water & farming").run()
    river = [m for m in at.metric if "odelled" in m.label]
    assert len(river) == 2 and all(m.proto.color == m.proto.MetricColor.GRAY for m in river)


def test_season_chart_has_one_colour():
    season = pd.DataFrame({"year": [2001, 2002, 2003], "anomaly_pct": [-45.0, 0.0, 45.0]})  # synthetic
    assert isinstance(irrigation_season_chart(season).data[0].marker.color, str)
