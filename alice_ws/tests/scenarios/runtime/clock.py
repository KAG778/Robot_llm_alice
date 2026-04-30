"""
Simulated clock for scenario testing.

Provides time acceleration and control for long-running scenario tests.
"""

import time
from dataclasses import dataclass
from typing import Optional


@dataclass
class ClockState:
    """Snapshot of clock state for serialization."""
    sim_time: float
    scale: float
    paused: bool


class SimulatedClock:
    """
    A simulated clock that can run faster than real time.

    Features:
    - Time scaling (e.g., 100x means 1 real second = 100 simulated seconds)
    - Pause/resume
    - Jump to specific time
    - Time string formatting (HH:MM:SS)

    Usage:
        clock = SimulatedClock(start_time="06:00", scale=100)
        while clock.now < end_time:
            # Do work
            clock.tick()  # or just access clock.now
    """

    def __init__(self, start_time: str = "00:00", scale: float = 1.0):
        """
        Initialize the clock.

        Args:
            start_time: Starting time in "HH:MM" or "HH:MM:SS" format
            scale: Time multiplier (100 = 100x speed)
        """
        self.scale = scale
        self.paused = False

        # Parse start time to seconds since midnight
        self._sim_time = self._parse_time(start_time)

        # Real time tracking
        self._last_real_time = time.time()
        self._pause_sim_time = 0.0

    @staticmethod
    def _parse_time(time_str: str) -> float:
        """Parse time string to seconds since midnight."""
        parts = time_str.split(":")
        hours = int(parts[0])
        minutes = int(parts[1]) if len(parts) > 1 else 0
        seconds = int(parts[2]) if len(parts) > 2 else 0
        return hours * 3600 + minutes * 60 + seconds

    @property
    def now(self) -> float:
        """
        Get current simulated time in seconds since midnight.

        Automatically advances based on real time elapsed and scale.
        """
        if self.paused:
            return self._pause_sim_time

        current_real = time.time()
        elapsed_real = current_real - self._last_real_time
        self._last_real_time = current_real
        self._sim_time += elapsed_real * self.scale

        return self._sim_time

    @property
    def now_ms(self) -> int:
        """Get current simulated time in milliseconds."""
        return int(self.now * 1000)

    @property
    def time_str(self) -> str:
        """
        Get current simulated time as HH:MM:SS string.

        Wraps around at 24 hours.
        """
        total_seconds = int(self.now) % 86400  # 86400 = seconds per day
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60
        seconds = total_seconds % 60
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    @property
    def hour(self) -> int:
        """Get current hour (0-23)."""
        return (int(self.now) // 3600) % 24

    @property
    def minute(self) -> int:
        """Get current minute (0-59)."""
        return (int(self.now) % 3600) // 60

    def pause(self):
        """Pause the clock."""
        if not self.paused:
            self._pause_sim_time = self.now
            self.paused = True

    def resume(self):
        """Resume the clock from pause."""
        if self.paused:
            self._sim_time = self._pause_sim_time
            self._last_real_time = time.time()
            self.paused = False

    def jump_to(self, time_str: str):
        """
        Jump to a specific time.

        Args:
            time_str: Target time in "HH:MM" or "HH:MM:SS" format
        """
        self._sim_time = self._parse_time(time_str)
        self._last_real_time = time.time()
        if self.paused:
            self._pause_sim_time = self._sim_time

    def jump_to_seconds(self, seconds: float):
        """
        Jump to a specific time in seconds.

        Args:
            seconds: Target time in seconds since midnight
        """
        self._sim_time = seconds
        self._last_real_time = time.time()
        if self.paused:
            self._pause_sim_time = self._sim_time

    def advance(self, seconds: float):
        """
        Advance the clock by a fixed amount (ignoring scale).

        Args:
            seconds: Simulated seconds to advance
        """
        if self.paused:
            self._pause_sim_time += seconds
        else:
            self._sim_time += seconds

    def set_scale(self, scale: float):
        """
        Change the time scale.

        Args:
            scale: New time multiplier
        """
        # Sync current time before changing scale
        _ = self.now
        self.scale = scale

    def tick(self, dt: float = 0.01):
        """
        Wait for real time (useful for main loops).

        Args:
            dt: Real time to wait in seconds
        """
        time.sleep(dt)

    def is_between(self, start: str, end: str) -> bool:
        """
        Check if current time is between two times.

        Args:
            start: Start time in "HH:MM" format
            end: End time in "HH:MM" format

        Returns:
            True if current time is within the range
        """
        start_sec = self._parse_time(start)
        end_sec = self._parse_time(end)
        current = self.now % 86400

        if start_sec <= end_sec:
            return start_sec <= current <= end_sec
        else:
            # Spans midnight
            return current >= start_sec or current <= end_sec

    # =========================================================================
    # Serialization
    # =========================================================================

    def get_state(self) -> ClockState:
        """Get current clock state for serialization."""
        return ClockState(
            sim_time=self.now,
            scale=self.scale,
            paused=self.paused,
        )

    def restore_state(self, state: ClockState):
        """Restore clock from a saved state."""
        self._sim_time = state.sim_time
        self.scale = state.scale
        self.paused = state.paused
        self._last_real_time = time.time()
        if self.paused:
            self._pause_sim_time = state.sim_time

    def __repr__(self) -> str:
        status = "paused" if self.paused else f"{self.scale}x"
        return f"SimulatedClock({self.time_str}, {status})"
