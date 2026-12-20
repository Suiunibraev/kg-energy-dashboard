"""Engineering tooling checks (no product code): the project skills are well formed, and the independent
irrigation arithmetic used by the dala-math skill matches hand-calculated values and the engine.

Hand calculation for the reference case (fictional field): 10 mm over 1 ha = 0.010 m x 10 000 m2 = 100 m3 net;
at efficiency 0.8 the pump must deliver 100 / 0.8 = 125 m3; at 10 m3/h that takes 12.5 h. At 1 L/s
(3.6 m3/h) it takes 125 / 3.6 = 34.72 h, which does not fit in one day.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from app.fieldanalysis.waterbalance import daily_net_capacity_mm, irrigation_amount

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "dala" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


check = _load("irrigation_check")
skills = _load("validate_skills")


def test_reference_case_hand_values():
    r = check.irrigation_check(net_mm=10, area_ha=1, efficiency=0.8, flow_m3h=10)
    assert r["netVolumeM3"] == pytest.approx(100.0, abs=1e-9)
    assert r["grossVolumeM3"] == pytest.approx(125.0, abs=1e-9)
    assert r["grossDepthMm"] == pytest.approx(12.5, abs=1e-9)
    assert r["pumpHours"] == pytest.approx(12.5, abs=1e-9)
    assert r["feasible"] is True


def test_infeasible_within_one_day():
    r = check.irrigation_check(net_mm=10, area_ha=1, efficiency=0.8, flow_m3h=3.6)
    assert round(r["pumpHours"], 2) == 34.72
    assert r["feasible"] is False
    # the most that fits: 24 h x 3.6 m3/h x 0.8 / 10 m3 per mm = 6.912 mm
    assert r["maxNetMmInWindow"] == pytest.approx(6.912, abs=1e-9)


def test_boundary_exactly_24_hours_is_feasible_and_just_over_is_not():
    cap = 24 * 36 * 0.8 / 20  # reviewer example: 10 L/s, 2 ha, 0.8 -> 34.56 mm
    assert cap == pytest.approx(34.56, abs=1e-12)
    assert check.irrigation_check(cap, 2, 0.8, 36)["feasible"] is True
    assert check.irrigation_check(cap + 0.01, 2, 0.8, 36)["feasible"] is False


@pytest.mark.parametrize("kwargs", [
    dict(net_mm=10, area_ha=1, efficiency=80, flow_m3h=10),  # percentage given as a fraction
    dict(net_mm=10, area_ha=1, efficiency=0, flow_m3h=10),
    dict(net_mm=10, area_ha=0, efficiency=0.8, flow_m3h=10),
    dict(net_mm=-1, area_ha=1, efficiency=0.8, flow_m3h=10),
    dict(net_mm=10, area_ha=1, efficiency=0.8, flow_m3h=0),  # unknown flow must not be entered as zero
    dict(net_mm=float("nan"), area_ha=1, efficiency=0.8, flow_m3h=10),
    dict(net_mm=10, area_ha=1, efficiency=0.8, flow_m3h=10, hours_available=25),
])
def test_impossible_inputs_are_refused(kwargs):
    with pytest.raises(ValueError):
        check.irrigation_check(**kwargs)


@pytest.mark.parametrize("net,area,eff,flow_ls", [(10, 1, 0.8, 10 / 3.6), (25, 2, 0.8, 10), (7.3, 0.35, 0.55, 1.2), (120, 14.2, 0.9, 30), (0, 1, 1.0, 5)])
def test_engine_and_independent_check_agree(net, area, eff, flow_ls):
    """Two separately written implementations. Agreement is arithmetic only, not field accuracy."""
    ours = check.irrigation_check(net, area, eff, flow_ls * check.M3H_PER_LS)
    engine = irrigation_amount(net, area, eff, flow_ls)
    assert engine.volume_m3 == pytest.approx(ours["grossVolumeM3"], rel=1e-12, abs=1e-12)
    assert engine.hours == pytest.approx(ours["pumpHours"], rel=1e-12, abs=1e-12)
    assert daily_net_capacity_mm(area, eff, flow_ls) == pytest.approx(ours["maxNetMmInWindow"], rel=1e-12)


def test_cli_exit_codes():
    script = str(ROOT / "scripts" / "dala" / "irrigation_check.py")
    base = [sys.executable, script, "--net-mm", "10", "--area-ha", "1", "--efficiency", "0.8"]
    assert subprocess.run([*base, "--flow-m3h", "10"], capture_output=True).returncode == 0
    assert subprocess.run([*base, "--flow-ls", "1"], capture_output=True).returncode == 1
    assert subprocess.run([*base[:-1], "80", "--flow-m3h", "10"], capture_output=True).returncode == 2


def test_project_skills_are_valid():
    result = skills.validate()
    assert result["errors"] == []
    assert tuple(result["skills"]) == skills.EXPECTED


def test_validator_detects_a_broken_skill(tmp_path, monkeypatch):
    """The validator must fail on a wrong name, a missing section and a dead path (it is not a rubber stamp)."""
    bad = tmp_path / ".claude" / "skills" / "dala-math"
    bad.mkdir(parents=True)
    (bad / "SKILL.md").write_text("---\nname: wrong-name\ndescription: too short\nallowed-tools: Bash\n---\n\n## Steps\n\nRun `python scripts/dala/does_not_exist.py`.\n")
    monkeypatch.setattr(skills, "SKILLS", tmp_path / ".claude" / "skills")
    errors = "\n".join(skills.validate()["errors"])
    for expected in ("expected", "allowed-tools", "does not equal the directory name", "80 to 1024", "section missing: ## Inputs", "scripts/dala/does_not_exist.py"):
        assert expected in errors
