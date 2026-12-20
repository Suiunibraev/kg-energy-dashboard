"""The public name of the API (owner decision 2026-12-20, KNOWN_ISSUES DOC-03)."""

from app.main import app


def test_api_title_carries_the_dala_byline():
    assert app.title == "Kyrgyzstan Water & Energy Intelligence API, by DALA"
    assert app.openapi()["info"]["title"] == app.title
