"""The Streamlit page itself, run without network on the packaged backup data."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from energy_dashboard import data_sources, water
from energy_dashboard.derived import ensure_national_metrics
from energy_dashboard.forecasting import forecast_from_month


def test_busiest_months_come_from_the_same_12_months_as_the_total(monkeypatch):
    """Live test of 2026-12-22, finding 7: with a longer horizon the busiest month was taken from beyond the 12 months."""
    national = data_sources._fallback_national_data()
    monkeypatch.setattr(data_sources, "load_energy_dataset", lambda: (national.copy(), []))

    def offline():
        raise RuntimeError("no network in this test")

    monkeypatch.setattr(water, "load_naryn_monthly", offline)
    app = AppTest.from_file(str(Path(__file__).parent.parent / "app.py"), default_timeout=120)
    app.run()
    app.radio(key="page").set_value("Electricity").run()
    next(s for s in app.slider if s.label == "Months ahead").set_value(36).run()
    assert not app.exception
    shown = {m.label: m.value for m in app.metric}
    rows = forecast_from_month(ensure_national_metrics(national), months=36, scenario="Normal year")
    rows = rows[rows["period"].eq("Forecast")]
    demand, month = rows["forecast_twh"], rows["date"].dt.month
    first = rows.index[:12]
    for label, months in (("Busiest winter month", (12, 1, 2)), ("Busiest summer month", (6, 7, 8))):
        in_season = demand[month.isin(months)]
        within, beyond = in_season[in_season.index.isin(first)].max(), in_season.max()
        assert f"{within:.2f}" != f"{beyond:.2f}"  # otherwise this test could not tell the two apart
        assert shown[label] == f"{within:.2f} TWh"
