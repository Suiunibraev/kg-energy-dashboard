"""The public name of the API and the legacy Streamlit app (owner decision 2026-12-20, KNOWN_ISSUES DOC-03)."""

from pathlib import Path

from app.main import app

ROOT = Path(__file__).resolve().parents[2]


def test_api_title_carries_the_dala_byline():
    assert app.title == "Kyrgyzstan Water & Energy Intelligence API, by DALA"
    assert app.openapi()["info"]["title"] == app.title


def test_streamlit_titles_carry_the_dala_byline():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert 'page_title="Kyrgyzstan Water & Energy Dashboard, by DALA"' in source
    assert '"Rivers, farms and the power grid · by DALA"' in source
