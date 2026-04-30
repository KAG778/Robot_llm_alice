import pytest
from brain.interfaces.ros2_sim.clock import SimClock
from brain.interfaces.ros2_sim.scheduler import SimScheduler
from brain.interfaces.ros2_sim.topics import TopicBus
from brain.interfaces.ros2_sim.actions import ActionBus


def test_topic_pub_sub():
    clock = SimClock()
    scheduler = SimScheduler(clock)
    bus = TopicBus(scheduler)

    received = []
    bus.subscribe("/test", lambda msg: received.append(msg))

    bus.publish("/test", "message1")
    bus.publish("/test", "message2")

    scheduler.run_until_idle()

    assert received == ["message1", "message2"]


def test_action_goal_execution():
    clock = SimClock()
    scheduler = SimScheduler(clock)
    bus = ActionBus(scheduler)

    results = []

    def handler(goal_id, goal):
        results.append((goal_id, goal))

    bus.register_server("/my_action", handler)

    goal_id = bus.send_goal("/my_action", {"target": "object_01"})
    scheduler.run_until_idle()

    assert len(results) == 1
    assert results[0][0] == goal_id
    assert results[0][1]["target"] == "object_01"


def test_action_cancel():
    clock = SimClock()
    scheduler = SimScheduler(clock)
    bus = ActionBus(scheduler)

    executed = []

    def handler(goal_id, goal):
        executed.append(goal_id)

    bus.register_server("/action", handler)

    goal_id = bus.send_goal("/action", {})
    bus.cancel_goal(goal_id)
    scheduler.run_until_idle()

    # Handler should not execute (cancelled before execution)
    assert len(executed) == 0
