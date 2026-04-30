"""
Level 1 story tests - single task scenarios.
"""

import pytest

from ..stories.level1_tasks import CustomerFindProductStory
from ..runtime import ScenarioRunner
from ..adapters import create_test_brain


@pytest.mark.level1
class TestLevel1Stories:
    """Test Level 1 single-task stories."""

    def test_customer_find_product(self, minimal_world):
        """
        Test: Customer asks where a product is.

        Expected:
        - Robot responds with product location
        - Robot moves to the shelf
        - Customer receives help within timeout
        """
        from ..runtime import SimulatedClock

        story = CustomerFindProductStory()
        clock = SimulatedClock(scale=100.0)
        brain = create_test_brain(minimal_world, clock, llm_mode="mock")

        with ScenarioRunner(
            world=minimal_world,
            story=story,
            brain_adapter=brain,
            time_scale=100.0,
        ) as runner:
            result = runner.run()

        # Print results for debugging
        print(f"\n=== Test Results ===")
        print(f"Duration: {result.duration_simulated:.1f}s simulated, {result.duration_real:.2f}s real")
        print(f"Events processed: {result.events_processed}")
        print(f"Assertions: {len(result.assertions)} total")

        for assertion in result.assertions:
            status = "✓" if assertion.passed else "✗"
            print(f"  {status} {assertion.assertion_name}: {assertion.message}")

        # Check overall success
        assert result.success, f"Scenario failed: {result.errors}"
        assert result.all_assertions_passed, "Some assertions failed"

        # Specific checks
        assert result.events_processed > 0, "No events were processed"

    def test_customer_find_product_robot_speech(self, minimal_world):
        """
        Test: Verify robot actually speaks about the product.
        """
        from ..runtime import SimulatedClock

        story = CustomerFindProductStory()
        clock = SimulatedClock(scale=100.0)
        brain = create_test_brain(minimal_world, clock, llm_mode="mock")

        with ScenarioRunner(
            world=minimal_world,
            story=story,
            brain_adapter=brain,
            time_scale=100.0,
        ) as runner:
            result = runner.run()

        # Check speech records
        assert len(minimal_world.speech_records) > 0, "Robot never spoke"

        # Find speech about milk
        milk_mentioned = any(
            "牛奶" in record.text or "milk" in record.text.lower()
            for record in minimal_world.speech_records
        )
        assert milk_mentioned, f"Robot never mentioned milk. Said: {[r.text for r in minimal_world.speech_records]}"

    def test_customer_find_product_robot_movement(self, minimal_world):
        """
        Test: Verify robot moves toward the product location.
        """
        from ..runtime import SimulatedClock

        story = CustomerFindProductStory()
        clock = SimulatedClock(scale=100.0)
        brain = create_test_brain(minimal_world, clock, llm_mode="mock")

        # Record initial position
        initial_pos = minimal_world.robot.position

        with ScenarioRunner(
            world=minimal_world,
            story=story,
            brain_adapter=brain,
            time_scale=100.0,
        ) as runner:
            result = runner.run()

        final_pos = minimal_world.robot.position

        # Robot should have moved
        distance_moved = initial_pos.distance_to(final_pos)
        assert distance_moved > 0, f"Robot didn't move (still at {initial_pos.x}, {initial_pos.y})"

        # Check actions were executed
        action_history = brain.get_action_history()
        assert len(action_history) > 0, "No actions were executed"

        # Should have at least GOTO and SAY actions
        action_types = [a["action_type"] for a in action_history]
        assert "GOTO" in action_types, f"No GOTO action. Actions: {action_types}"
        assert "SAY" in action_types, f"No SAY action. Actions: {action_types}"

    def test_world_state_consistency(self, minimal_world):
        """
        Test: World state remains consistent after scenario.
        """
        from ..runtime import SimulatedClock

        story = CustomerFindProductStory()
        clock = SimulatedClock(scale=100.0)
        brain = create_test_brain(minimal_world, clock, llm_mode="mock")

        with ScenarioRunner(
            world=minimal_world,
            story=story,
            brain_adapter=brain,
            time_scale=100.0,
        ) as runner:
            result = runner.run()

        # Check world state
        assert minimal_world.robot.battery >= 0, "Battery went negative"
        assert minimal_world.robot.battery <= 100, "Battery exceeded 100%"

        # Customer should still exist
        assert "C1" in minimal_world.customers, "Customer disappeared"

        # Product should still exist
        assert "milk_001" in minimal_world.products, "Product disappeared"


@pytest.mark.level1
@pytest.mark.parametrize("time_scale", [1.0, 10.0, 100.0])
def test_time_scaling(minimal_world, time_scale):
    """
    Test: Scenario works at different time scales.
    """
    from ..runtime import SimulatedClock
    import time

    story = CustomerFindProductStory()
    clock = SimulatedClock(scale=time_scale)
    brain = create_test_brain(minimal_world, clock, llm_mode="mock")

    start_real = time.time()

    with ScenarioRunner(
        world=minimal_world,
        story=story,
        brain_adapter=brain,
        time_scale=time_scale,
    ) as runner:
        result = runner.run(until=10.0)  # Run for 10 simulated seconds

    end_real = time.time()
    elapsed_real = end_real - start_real

    print(f"\nTime scale {time_scale}x:")
    print(f"  Simulated: {result.duration_simulated:.2f}s")
    print(f"  Real: {elapsed_real:.2f}s")
    print(f"  Ratio: {result.duration_simulated / max(elapsed_real, 0.001):.1f}x")

    # At higher scales, should complete faster
    assert result.duration_simulated >= 10.0, "Didn't run long enough"
