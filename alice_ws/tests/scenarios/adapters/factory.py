"""
Factory functions for creating test components.
"""

from typing import Optional, Dict, Any, TYPE_CHECKING

from .brain_adapter import BrainSystemAdapter
from .ports import SimulatedControllerPort, SimulatedTopicBus, SimulatedLlmPort

if TYPE_CHECKING:
    from ..world import SupermarketWorld
    from ..runtime.clock import SimulatedClock


def create_test_brain(
    world: "SupermarketWorld",
    clock: "SimulatedClock",
    llm_mode: str = "mock",
    config_overrides: Optional[Dict[str, Any]] = None,
) -> BrainSystemAdapter:
    """
    Create a Brain system adapter configured for testing.

    Args:
        world: The supermarket world model
        clock: The simulated clock
        llm_mode: LLM mode ("mock" | "real" | "hybrid")
        config_overrides: Optional configuration overrides

    Returns:
        Configured BrainSystemAdapter
    """
    adapter = BrainSystemAdapter(world, clock, llm_mode)

    # Apply any config overrides
    if config_overrides:
        # Add custom mock responses
        if "mock_responses" in config_overrides:
            for pattern, response in config_overrides["mock_responses"].items():
                adapter.llm_port.add_mock_response(pattern, response)

    return adapter


def create_controller_port(
    world: "SupermarketWorld",
    clock: "SimulatedClock",
) -> SimulatedControllerPort:
    """Create a standalone simulated controller port."""
    return SimulatedControllerPort(world, clock)


def create_topic_bus(
    world: "SupermarketWorld",
    clock: "SimulatedClock",
) -> SimulatedTopicBus:
    """Create a standalone simulated topic bus."""
    return SimulatedTopicBus(world, clock)


def create_llm_port(
    mode: str = "mock",
    mock_responses: Optional[Dict[str, str]] = None,
) -> SimulatedLlmPort:
    """Create a standalone simulated LLM port."""
    return SimulatedLlmPort(mode=mode, mock_responses=mock_responses)
