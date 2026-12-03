import subprocess
import threading
import time
from contextlib import contextmanager

import pytest

from app import heavy_jobs, macro_build, macro_price_job
from app.heavy_jobs import HeavyBusy, heavy_slot, holder


# ------------------------------------------------------------------ 1. the slot
def test_a_second_holder_waits_until_the_first_lets_go():
    order: list[str] = []
    first_in, release_first = threading.Event(), threading.Event()

    def first():
        with heavy_slot("first"):
            order.append("first in")
            first_in.set()
            release_first.wait(5)
            order.append("first out")

    def second():
        first_in.wait(5)
        with heavy_slot("second"):
            order.append("second in")

    threads = [threading.Thread(target=first), threading.Thread(target=second)]
    for thread in threads:
        thread.start()
    first_in.wait(5)
    time.sleep(0.2)
    assert order == ["first in"] and holder() == "first"                       # the second is waiting, not running
    release_first.set()
    for thread in threads:
        thread.join(5)
    assert order == ["first in", "first out", "second in"] and holder() is None


def test_a_timeout_raises_heavy_busy_and_does_not_take_the_slot():
    with heavy_slot("held"):
        with pytest.raises(HeavyBusy, match="held"):
            with heavy_slot("other", timeout_s=0.1):
                raise AssertionError("the slot was taken twice")
        assert holder() == "held"
    assert holder() is None
    with heavy_slot("after", timeout_s=0.1):                                   # free again
        assert holder() == "after"


def test_the_slot_is_released_when_the_body_raises():
    with pytest.raises(ValueError):
        with heavy_slot("boom"):
            raise ValueError("boom")
    assert holder() is None
    assert not heavy_jobs._SLOT.locked()


# ------------------------------------------------------------------ 2. the Markets jobs take it
@pytest.fixture
def recorded_slots(monkeypatch):
    names: list[str | None] = []

    @contextmanager
    def record(name, timeout_s=None):
        names.append(name)
        yield

    monkeypatch.setattr(macro_build, "heavy_slot", record)
    monkeypatch.setattr(macro_price_job, "heavy_slot", record)
    return names


def test_the_markets_rebuild_worker_runs_its_child_inside_the_slot(monkeypatch, recorded_slots):
    inside = []

    def fake_run(*args, **kwargs):
        inside.append(list(recorded_slots))                                     # the slot was entered before the child started
        return subprocess.CompletedProcess(args, 0, stdout="built", stderr="")

    @contextmanager
    def no_record(*args, **kwargs):
        yield {}

    monkeypatch.setattr(macro_build.subprocess, "run", fake_run)
    monkeypatch.setattr(macro_build, "record_run", no_record)

    macro_build._run_worker()

    assert recorded_slots == ["macro_rebuild"] and inside == [["macro_rebuild"]]


def test_the_price_download_worker_runs_its_child_inside_the_slot(monkeypatch, recorded_slots):
    started = []

    class FakeProcess:
        def __init__(self, *args, **kwargs):
            started.append(list(recorded_slots))                                # the slot was entered before the child started
            self.stdout = iter(["  chunk 1/1: 3 tickers\n", "requested 3 tickers, wrote 3 rows\n"])

        def wait(self):
            return 0

        def kill(self):
            pass

    monkeypatch.setattr(macro_price_job.subprocess, "Popen", FakeProcess)

    macro_price_job._run_worker({})

    assert recorded_slots == ["macro_prices"] and started == [["macro_prices"]]


def test_real_markets_jobs_hold_the_real_slot_while_their_child_runs(monkeypatch):
    seen = []

    def fake_run(*args, **kwargs):
        seen.append(holder())
        return subprocess.CompletedProcess(args, 0, stdout="built", stderr="")

    @contextmanager
    def no_record(*args, **kwargs):
        yield {}

    monkeypatch.setattr(macro_build.subprocess, "run", fake_run)
    monkeypatch.setattr(macro_build, "record_run", no_record)
    macro_build._run_worker()
    assert seen == ["macro_rebuild"] and holder() is None
