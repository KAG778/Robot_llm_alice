"""
Debug test to troubleshoot event processing.
"""

from ..stories.level1_tasks import CustomerFindProductStory
from ..runtime import SimulatedClock, ScenarioRunner
from ..adapters import create_test_brain
from ..world import SupermarketWorld


def test_debug_event_processing():
    """Debug: Check if events are being processed correctly."""

    world = SupermarketWorld.create_minimal()
    story = CustomerFindProductStory()
    clock = SimulatedClock(scale=100.0)
    brain = create_test_brain(world, clock, llm_mode="mock")

    # Setup story
    story.setup(world)

    # Get events
    events = story.get_script_events()
    print(f"\nScript events: {len(events)}")
    for event in events:
        print(f"  - {event.event_type}: {event.content if hasattr(event, 'content') else ''}")

    # Manually inject event
    print(f"\nBefore injection:")
    print(f"  Pending events: {len(brain._pending_events)}")
    print(f"  Action queue: {len(brain._action_queue)}")

    brain.inject_event(events[0])

    print(f"\nAfter injection:")
    print(f"  Pending events: {len(brain._pending_events)}")
    print(f"  Action queue: {len(brain._action_queue)}")

    # Check event type
    print(f"\nEvent details:")
    event = events[0]
    print(f"  Event type: '{event.event_type}'")
    print(f"  Has handler: {event.event_type in brain._event_handlers}")
    print(f"  Available handlers: {list(brain._event_handlers.keys())}")

    # Tick brain
    print(f"\nTicking brain...")
    brain.tick()

    print(f"\nAfter tick:")
    print(f"  Pending events: {len(brain._pending_events)}")
    print(f"  Action queue: {len(brain._action_queue)}")
    print(f"  Processed events: {len(brain._processed_events)}")
    print(f"  Action history: {len(brain.get_action_history())}")

    # Check processed event
    if brain._processed_events:
        proc_evt = brain._processed_events[0]
        print(f"  Processed event type: '{proc_evt.event_type}'")
        print(f"  Processed event content: {getattr(proc_evt, 'content', 'N/A')}")

    # Show what actions were queued/executed
    for i, action in enumerate(brain._action_queue):
        print(f"  Queued action {i}: {action['type']} {action['params']}")

    for i, action in enumerate(brain.get_action_history()):
        print(f"  Executed action {i}: {action['action_type']} -> {action['status']}")

    # Check speech
    print(f"\nSpeech records: {len(world.speech_records)}")
    for record in world.speech_records:
        print(f"  - {record.text}")

    # Check robot movement
    print(f"\nRobot position: {world.robot.position.x}, {world.robot.position.y}")


if __name__ == "__main__":
    test_debug_event_processing()
