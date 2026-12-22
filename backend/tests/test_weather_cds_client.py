"""The ERA5 builder's requests through the REAL Copernicus client (cdsapi, ecmwf-datastores-client, multiurl) against
a fake service: only the network transport and the clock are replaced, nothing is sent. All answers are SYNTHETIC.
Skipped where the client is not installed; CI runs it in its own environment (.github/workflows/ci.yml)."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

if not os.environ.get("REQUIRE_CDS_CLIENT"):
    pytest.importorskip("ecmwf.datastores")
import requests  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
spec = importlib.util.spec_from_file_location("era5_baseline_cds", ROOT / "scripts/weather/era5_baseline.py")
bl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bl)

API = "https://cds.climate.copernicus.eu/api/retrieve/v1"
YEARS = (2020, 2020)
ACTIVE = ("accepted", "running")


class Service:
    """Jobs run for ``duration`` seconds. ``post(n)`` / ``poll(job)`` may name another answer."""

    def __init__(self, monkeypatch, duration=30.0, post=None, poll=None, outcome="successful", delete=None):
        self.now, self.jobs, self.posts, self.deleted, self.max_active, self.downloads = 0.0, {}, [], [], 0, 0
        self.duration, self.post, self.poll, self.outcome, self.delete = duration, post, poll, outcome, delete
        self.log: list[tuple[str, str]] = []
        for name, f in (("monotonic", lambda: self.now), ("time", lambda: self.now), ("sleep", self._sleep)):
            monkeypatch.setattr(bl.time, name, f)
        monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", lambda ad, req, **k: self.send(req))

    def _sleep(self, s):
        self.now += s
        assert self.now < 24 * 3600, "still waiting after a day"

    def status(self, job):
        return "running" if self.now < self.jobs[job] else self.outcome

    def active(self):
        return [j for j in self.jobs if self.status(j) in ACTIVE]

    def send(self, req):
        url = req.url.split("?")[0]
        self.log.append((req.method, url.replace(API, "")))

        def answer(code, body):
            r = requests.Response()
            r.status_code, r.reason, r.url, r.request = code, "x", req.url, req
            r._content = body if isinstance(body, bytes) else json.dumps(body).encode()
            r.headers["Content-Length"] = str(len(r._content))
            return r
        if url.endswith("/execution"):
            self.posts.append(self.now)
            mode = self.post(len(self.posts)) if self.post else None
            if isinstance(mode, int):
                return answer(mode, {"title": "refused"})
            job = f"j{len(self.posts)}"
            self.jobs[job] = self.now + self.duration
            self.max_active = max(self.max_active, len(self.active()))
            if mode == "lost":
                raise requests.exceptions.ReadTimeout("answer lost")
            return answer(201, {"jobID": job, "status": "accepted", "links": [{"rel": "monitor", "href": f"{API}/jobs/{job}"}]})
        if "/processes/" in url:
            return answer(200, {"id": "d", "links": []})
        if url == f"{API}/jobs":
            assert "status=accepted&status=running" in req.url
            return answer(200, {"jobs": [{"jobID": j, "status": self.status(j)} for j in self.active()], "links": []})
        if url.startswith(f"{API}/jobs/"):
            job = url.split("/jobs/")[1].split("/")[0]
            if req.method == "DELETE":
                if self.delete:
                    return answer(self.delete, {})
                self.deleted.append(job)
                self.jobs[job] = -1.0
                return answer(200, {"status": "dismissed"})
            mode = self.poll(job) if self.poll else None
            if isinstance(mode, int):
                return answer(mode, {"title": "bad gateway"})
            if url.endswith("/results"):
                if self.outcome != "successful":
                    return answer(400, {"title": "The job has been rejected", "detail": "too many requests"})
                return answer(200, {"asset": {"value": {"href": "https://files/x.csv", "file:size": 3, "type": "csv"}}})
            return answer(200, {"jobID": job, "status": self.status(job), "links": [{"rel": "self", "href": url}]})
        return answer(200, {"messages": [], "links": []})


def fetcher(monkeypatch, deadline=280 * 60):
    def download(self, target=None):  # the file transfer itself; multiurl's streaming is not imitated
        Path(target).write_text("csv")
        return target
    from ecmwf.datastores.processing import Results
    monkeypatch.setattr(Results, "download", download)
    f = bl.Fetcher(key="SECRET-KEY")
    f.deadline = deadline
    return f


def gaps(s):
    return [round(b - a) for a, b in zip(s.posts, s.posts[1:])]


def test_a_point_is_one_submission(monkeypatch):
    s = Service(monkeypatch)
    f = fetcher(monkeypatch)
    assert [f.series(42.0, lon, YEARS) for lon in (74.0, 74.25)] == ["csv", "csv"]
    assert len(s.posts) == 2 and s.max_active == 1 and f.fetched == 2


@pytest.mark.parametrize("post", [429, 503])
def test_a_refused_submission_is_sent_once_per_wait(monkeypatch, post):
    s = Service(monkeypatch, post=lambda n: post)
    with pytest.raises(bl.CdsError) as e:
        fetcher(monkeypatch).series(42.0, 74.0, YEARS)
    assert not e.value.fatal and gaps(s) == [60, 300, 900]


@pytest.mark.parametrize("post", [400, 401, 403])
def test_a_refused_key_licence_or_request_is_final(monkeypatch, post):
    s = Service(monkeypatch, post=lambda n: post)
    with pytest.raises(bl.CdsError) as e:
        fetcher(monkeypatch).series(42.0, 74.0, YEARS)
    assert e.value.fatal and len(s.posts) == 1


def test_a_lost_answer_does_not_start_a_second_job_beside_the_first(monkeypatch):
    # review of 3076ec8, finding 1: four jobs were in flight
    s = Service(monkeypatch, duration=3600.0, post=lambda n: "lost" if n == 1 else None)
    assert fetcher(monkeypatch).series(42.0, 74.0, YEARS) == "csv"
    assert len(s.posts) == 2 and s.max_active == 1 and s.posts[1] >= 3600


def test_a_polling_failure_resumes_the_same_job(monkeypatch):
    s = Service(monkeypatch, duration=2000.0, poll=lambda j: 502 if 100 < s.now < 1500 else None)
    assert fetcher(monkeypatch).series(42.0, 74.0, YEARS) == "csv"
    assert len(s.posts) == 1


def test_an_abandoned_job_is_deleted_or_waited_for(monkeypatch):
    for delete in (None, 502):
        s = Service(monkeypatch, duration=6 * 3600.0, poll=lambda j: 502 if j == "j1" else None, delete=delete)
        f = fetcher(monkeypatch, deadline=20 * 3600)
        with pytest.raises(bl.CdsError):
            f.series(42.0, 74.0, YEARS)
        assert s.deleted == ([] if delete else ["j1"]) and len(s.posts) == 1
        given_up = s.now
        assert f.series(42.0, 74.25, YEARS) == "csv" and s.max_active == 1
        assert s.posts[1] >= (6 * 3600 if delete else given_up + 900)  # finding 4: the next tile waits as well


def test_rejected_jobs_are_retried_with_waits_also_across_tiles(monkeypatch):
    s = Service(monkeypatch, duration=1.0, outcome="rejected")
    f = fetcher(monkeypatch)
    for lon in (74.0, 75.0):
        with pytest.raises(bl.CdsError, match="too many requests") as e:
            f.series(42.0, lon, YEARS)
        assert not e.value.fatal
    assert [g // 60 for g in gaps(s)] == [1, 5, 15, 15, 1, 5, 15] and s.max_active == 1


def test_a_job_that_never_ends_is_deleted_after_the_grace(monkeypatch):
    s = Service(monkeypatch, duration=1e9)  # finding 2: it was polled for ever
    with pytest.raises(bl.BudgetReached):
        fetcher(monkeypatch).series(42.0, 74.0, YEARS)
    assert s.deleted == ["j1"] and 280 * 60 < s.now <= (280 + bl.JOB_GRACE_MINUTES + 2) * 60


def test_a_job_left_by_another_run_is_waited_for_not_deleted(monkeypatch, capsys):
    s = Service(monkeypatch)
    s.jobs["old"] = 5000.0
    assert fetcher(monkeypatch).series(42.0, 74.0, YEARS) == "csv"
    assert s.posts[0] >= 5000 and s.deleted == [] and "waiting for it" in capsys.readouterr().out
    s = Service(monkeypatch)
    s.jobs["old"] = 1e9
    with pytest.raises(bl.BudgetReached):
        fetcher(monkeypatch).series(42.0, 74.0, YEARS)
    assert s.posts == [] and s.deleted == []


def test_nothing_is_submitted_when_the_clients_own_retries_pass_the_deadline(monkeypatch):
    s = Service(monkeypatch)
    f = fetcher(monkeypatch, deadline=100.0)
    send = s.send

    def slow(req):
        s.now += 101 if "/processes/" in req.url else 0
        return send(req)
    s.send = slow
    with pytest.raises(bl.BudgetReached):
        f.series(42.0, 74.0, YEARS)
    assert s.posts == []


def test_the_key_is_not_printed(monkeypatch, capfd):
    s = Service(monkeypatch, post=lambda n: 503)
    with pytest.raises(bl.CdsError) as e:
        fetcher(monkeypatch).series(42.0, 74.0, YEARS)
    out = capfd.readouterr()
    assert "SECRET-KEY" not in out.out + out.err + str(e.value) and s.posts
