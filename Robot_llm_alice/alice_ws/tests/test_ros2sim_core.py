import pytest
from brain.interfaces.ros2_sim.clock import SimClock
from brain.interfaces.ros2_sim.scheduler import SimScheduler


def test_clock_advance():
    clock = SimClock()
    assert clock.now() == 0.0

    clock.advance(1.5)
    assert clock.now() == 1.5


def test_scheduler_ordering():
    clock = SimClock()
    scheduler = SimScheduler(clock)

    results = []
    scheduler.schedule_at(2.0, lambda x: results.append(x), "second")
    scheduler.schedule_at(1.0, lambda x: results.append(x), "first")
    scheduler.schedule_at(3.0, lambda x: results.append(x), "third")

    scheduler.run_until_idle()

    assert results == ["first", "second", "third"]
    assert clock.now() == 3.0


def test_scheduler_run_until():
    clock = SimClock()
    scheduler = SimScheduler(clock)

    results = []
    scheduler.schedule_at(5.0, lambda: results.append("late"))
    scheduler.schedule_at(1.0, lambda: results.append("early"))

    scheduler.run_until(2.0)
    assert results == ["early"]
    assert clock.now() == 2.0

    scheduler.run_until(10.0)
    assert results == ["early", "late"]
