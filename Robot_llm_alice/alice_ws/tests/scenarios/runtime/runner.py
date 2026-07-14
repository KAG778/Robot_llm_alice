"""
Scenario Runner - executes scenario tests.

The runner orchestrates:
- World simulation
- Event generation and injection
- Brain system interaction
- Metrics collection
- Assertion verification
"""

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, TYPE_CHECKING

from .clock import SimulatedClock
from ..events import EventEngine
from ..metrics import MetricsCollector

if TYPE_CHECKING:
    from ..world import SupermarketWorld
    from ..stories import Story, Assertion, AssertionResult


@dataclass
class RunResult:
    """Result of a scenario run."""
    success: bool
    duration_simulated: float  # Simulated time elapsed
    duration_real: float       # Real time elapsed
    time_scale: float

    # Assertion results
    assertions: List["AssertionResult"] = field(default_factory=list)
    all_assertions_passed: bool = True

    # Metrics summary (simplified for Phase 1)
    events_processed: int = 0
    tasks_completed: int = 0
    tasks_failed: int = 0

    # Errors encountered
    errors: List[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return self.success


class HookRegistry:
    """Registry for lifecycle hooks."""

    def __init__(self):
        self.hooks: Dict[str, List[Callable]] = {}

    def register(self, event: str, callback: Callable):
        """Register a callback for an event."""
        if event not in self.hooks:
            self.hooks[event] = []
        self.hooks[event].append(callback)

    def trigger(self, event: str, *args, **kwargs):
        """Trigger all callbacks for an event."""
        for callback in self.hooks.get(event, []):
            try:
                callback(*args, **kwargs)
            except Exception as e:
                print(f"Hook error ({event}): {e}")


class ScenarioRunner:
    """
    Runs scenario tests by coordinating world, events, and brain system.

    Usage:
        world = SupermarketWorld.from_config("minimal.yaml")
        story = CustomerFindProductStory()

        with ScenarioRunner(world, story) as runner:
            result = runner.run()

        assert result.success
    """

    def __init__(
        self,
        world: "SupermarketWorld",
        story: "Story",
        brain_adapter: Optional[Any] = None,  # BrainSystemAdapter
        time_scale: float = 1.0,
        tick_interval: float = 0.01,  # Real seconds between ticks
    ):
        self.world = world
        self.story = story
        self.brain = brain_adapter
        self.time_scale = time_scale
        self.tick_interval = tick_interval

        # Initialize components
        self.clock = SimulatedClock(scale=time_scale)
        self.event_engine = EventEngine(world)
        self.metrics = MetricsCollector()
        self.hooks = HookRegistry()

        # State
        self._running = False
        self._start_real_time = 0.0
        self._events_processed = 0

        # Record all events for later analysis
        self.processed_events: List[Any] = []

    def setup(self):
        """Initialize the scenario."""
        # Setup story (configure world state)
        self.story.setup(self.world)

        # Load story events into event engine
        script_events = self.story.get_script_events()
        if script_events:
            self.event_engine.add_script(script_events)

        # Sync world time with clock
        if self.world.time_of_day:
            self.clock.jump_to(self.world.time_of_day)

        self.hooks.trigger("on_setup", self)

    def run(
        self,
        until: Optional[float] = None,
        until_idle: bool = False,
        max_ticks: int = 100000,
    ) -> RunResult:
        """
        Run the scenario.

        Args:
            until: Run until this simulated time (seconds). If None, uses story duration.
            until_idle: Stop when brain is idle and no pending events.
            max_ticks: Maximum number of ticks to prevent infinite loops.

        Returns:
            RunResult with success status and metrics.
        """
        import time as real_time

        # Determine end time
        if until is not None:
            end_time = until
        else:
            end_time = self.story.meta.duration_minutes * 60

        self._running = True
        self._start_real_time = real_time.time()
        tick_count = 0
        errors: List[str] = []

        try:
            while self._running and tick_count < max_ticks:
                current_time = self.clock.now

                # Check end conditions
                if current_time >= end_time:
                    break

                # 1. Generate events for this tick
                events = self.event_engine.tick(current_time)
                self._events_processed += len(events)
                self.processed_events.extend(events)

                # 2. Process events (inject into brain or handle directly)
                for event in events:
                    self._process_event(event)
                    self.hooks.trigger("on_event", event)

                # 3. Tick brain system if available
                if self.brain is not None:
                    try:
                        self.brain.tick()
                    except Exception as e:
                        errors.append(f"Brain tick error: {e}")

                # 4. Sync world state
                self._sync_world()

                # 5. Collect metrics
                self.metrics.collect(current_time, self.world, self.brain)

                # 6. Check early exit conditions
                if until_idle and self._is_idle() and not events:
                    # Wait a bit more to see if new events come
                    if not self.event_engine.has_pending_events():
                        break

                # 7. Wait for next tick
                self.clock.tick(self.tick_interval)
                tick_count += 1

        except Exception as e:
            errors.append(f"Runner error: {e}")
            import traceback
            traceback.print_exc()

        finally:
            self._running = False

        # Calculate durations
        end_real_time = real_time.time()
        duration_real = end_real_time - self._start_real_time
        duration_sim = self.clock.now

        # Verify assertions
        assertion_results = self._verify_assertions()
        all_passed = all(r.passed for r in assertion_results)

        return RunResult(
            success=all_passed and len(errors) == 0,
            duration_simulated=duration_sim,
            duration_real=duration_real,
            time_scale=self.time_scale,
            assertions=assertion_results,
            all_assertions_passed=all_passed,
            events_processed=self._events_processed,
            errors=errors,
        )

    def _process_event(self, event):
        """Process a single event."""
        # For Phase 1: just log it
        # When brain adapter is ready, inject into brain
        if self.brain is not None:
            self.brain.inject_event(event)

        # Update world based on event type
        from ..events.types import CustomerArrivedEvent, CustomerAskHelpEvent

        if isinstance(event, CustomerArrivedEvent):
            # Spawn customer in world
            self.world.spawn_customer(
                event.customer_id,
                position=event.entry_point,
                intent=event.intent,
            )

        elif isinstance(event, CustomerAskHelpEvent):
            # Update customer state
            if event.customer_id in self.world.customers:
                customer = self.world.customers[event.customer_id]
                customer.state = customer.state  # Will update to WAITING_HELP
                customer.request_content = event.content
                customer.start_waiting(self.clock.now)

    def _sync_world(self):
        """Sync world state with clock and brain."""
        self.world.current_time = self.clock.now

        # Update customer patience
        for customer in self.world.customers.values():
            customer.update_patience(self.clock.now)

    def _is_idle(self) -> bool:
        """Check if the system is idle."""
        if self.brain is not None:
            return self.brain.is_idle
        return True

    def _verify_assertions(self) -> List["AssertionResult"]:
        """Run all story assertions."""
        results = []
        assertions = self.story.get_assertions()

        for assertion in assertions:
            try:
                result = assertion.check(
                    self.metrics,
                    self.processed_events,
                    self.world,
                )
                results.append(result)
            except Exception as e:
                from ..stories.base import AssertionResult
                results.append(AssertionResult(
                    passed=False,
                    assertion_name=assertion.__class__.__name__,
                    message=f"Assertion error: {e}",
                ))

        return results

    # =========================================================================
    # Control Methods
    # =========================================================================

    def stop(self):
        """Stop the running scenario."""
        self._running = False

    def pause(self):
        """Pause the scenario."""
        self.clock.pause()

    def resume(self):
        """Resume a paused scenario."""
        self.clock.resume()

    def inject_event(self, event):
        """Manually inject an event."""
        self.event_engine.inject(event)

    # =========================================================================
    # Context Manager
    # =========================================================================

    def __enter__(self) -> "ScenarioRunner":
        self.setup()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop()
        if self.brain is not None and hasattr(self.brain, "shutdown"):
            self.brain.shutdown()
