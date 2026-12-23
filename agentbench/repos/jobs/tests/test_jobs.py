import pytest
from backoff import Backoff
from clock import FakeClock
from graph import CycleError, order
from report import markdown_report, text_report
from runner import Result, Runner

DEPS = {"build": [], "lint": [], "test": ["build"], "deploy": ["test", "lint"]}


def fail():
    raise RuntimeError("boom")


def test_order():
    assert order(DEPS) == ["build", "lint", "test", "deploy"]
    with pytest.raises(CycleError):
        order({"a": ["b"], "b": ["a"]})
    with pytest.raises(KeyError):
        order({"a": ["zzz"]})


def test_all_ok():
    ran = []
    results = Runner(DEPS, {j: (lambda j=j: ran.append(j)) for j in DEPS}, clock=FakeClock()).run()
    assert ran == ["build", "lint", "test", "deploy"]
    assert all(r.status == "ok" for r in results.values())


def test_failure_skips_the_job_that_needs_it():
    results = Runner({"a": [], "b": ["a"]}, {"a": fail, "b": lambda: None}, clock=FakeClock()).run()
    assert results["a"].status == "failed"
    assert results["b"].status == "skipped"


def test_retries_wait_longer_each_time():
    clock = FakeClock()
    result = Runner({"a": []}, {"a": fail}, Backoff(retries=3, base=2, limit=5), clock).run()["a"]
    assert result.attempts == 4
    assert clock.sleeps == [2, 4, 5]


def test_reports():
    results = {"a": Result("ok", 1, 2.0), "b": Result("failed", 1, 1.0, "boom")}
    assert text_report(results) == "a: ok\nb: failed (boom)\n1 ok, 1 failed, 0 skipped in 3.0s\nslowest: a"
    assert "| b | failed | boom |" in markdown_report(results)
