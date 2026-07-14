"""
Pytest configuration and fixtures for scenario tests.
"""

import pytest
from pathlib import Path

from .world import SupermarketWorld
from .runtime import SimulatedClock, ScenarioRunner
from .adapters import create_test_brain


# =============================================================================
# World Fixtures
# =============================================================================

@pytest.fixture
def minimal_world():
    """Create a minimal supermarket world."""
    return SupermarketWorld.create_minimal()


@pytest.fixture
def world_from_yaml():
    """Factory fixture to create world from YAML config."""
    def _create(config_name: str):
        return SupermarketWorld.from_config(f"{config_name}.yaml")
    return _create


# =============================================================================
# Clock Fixtures
# =============================================================================

@pytest.fixture
def clock_1x():
    """Create a real-time clock (1x speed)."""
    return SimulatedClock(scale=1.0)


@pytest.fixture
def clock_100x():
    """Create a 100x accelerated clock."""
    return SimulatedClock(scale=100.0)


# =============================================================================
# Brain Adapter Fixtures
# =============================================================================

@pytest.fixture
def brain_factory(minimal_world):
    """Factory to create brain adapters."""
    def _create(llm_mode="mock"):
        clock = SimulatedClock(scale=100.0)
        return create_test_brain(minimal_world, clock, llm_mode=llm_mode)
    return _create


# =============================================================================
# Runner Fixtures
# =============================================================================

@pytest.fixture
def scenario_runner_factory(minimal_world):
    """Factory to create scenario runners with a story."""
    def _create(story, time_scale=100.0, llm_mode="mock"):
        clock = SimulatedClock(scale=time_scale)
        brain = create_test_brain(minimal_world, clock, llm_mode=llm_mode)
        runner = ScenarioRunner(
            world=minimal_world,
            story=story,
            brain_adapter=brain,
            time_scale=time_scale,
        )
        return runner
    return _create


# =============================================================================
# Configuration
# =============================================================================

def pytest_configure(config):
    """Register custom markers."""
    config.addinivalue_line(
        "markers",
        "level1: Level 1 single-task stories"
    )
    config.addinivalue_line(
        "markers",
        "level2: Level 2 multi-task stories"
    )
    config.addinivalue_line(
        "markers",
        "level3: Level 3 shift-length stories"
    )
    config.addinivalue_line(
        "markers",
        "level4: Level 4 full-day stories"
    )
    config.addinivalue_line(
        "markers",
        "slow: Tests that take a long time to run"
    )
