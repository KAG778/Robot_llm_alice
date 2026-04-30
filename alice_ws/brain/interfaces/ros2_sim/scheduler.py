import heapq
from typing import Callable, Any, List, Tuple
from .clock import SimClock


class SimScheduler:
    """Event scheduler for deterministic async simulation"""

    def __init__(self, clock: SimClock):
        self._clock = clock
        self._events: List[Tuple[float, int, Callable, tuple]] = []
        self._event_counter = 0

    def schedule_at(self, t: float, fn: Callable, *args: Any) -> int:
        """Schedule function to execute at time t"""
        event_id = self._event_counter
        self._event_counter += 1
        heapq.heappush(self._events, (t, event_id, fn, args))
        return event_id

    def schedule_after(self, dt: float, fn: Callable, *args: Any) -> int:
        """Schedule function to execute after dt seconds"""
        return self.schedule_at(self._clock.now() + dt, fn, *args)

    def run_until(self, t: float) -> None:
        """Process all events until time t"""
        while self._events and self._events[0][0] <= t:
            event_time, _, fn, args = heapq.heappop(self._events)
            self._clock.advance(event_time - self._clock.now())
            fn(*args)

        if self._clock.now() < t:
            self._clock.advance(t - self._clock.now())

    def run_until_idle(self) -> None:
        """Process all pending events"""
        while self._events:
            event_time, _, fn, args = heapq.heappop(self._events)
            self._clock.advance(event_time - self._clock.now())
            fn(*args)
