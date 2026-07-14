class SimClock:
    """Simulated clock for deterministic testing"""

    def __init__(self):
        self._time: float = 0.0

    def now(self) -> float:
        return self._time

    def advance(self, dt: float) -> None:
        if dt < 0:
            raise ValueError("Cannot advance time backwards")
        self._time += dt
