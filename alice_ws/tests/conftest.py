"""共享测试 fixtures"""
import pytest
from pathlib import Path
from typing import Dict, Any

from brain.interfaces.ros2_sim.clock import SimClock
from brain.interfaces.ros2_sim.scheduler import SimScheduler
from brain.contracts.registry import ContractValidator
from brain.schemas.shared_state import SharedState, GlobalState, PhysicalSnapshot
from brain.schemas.state import BrainState, BrainStatus
from brain.schemas.instruction import Instruction


# ============ 基础设施 Fixtures ============

@pytest.fixture
def sim_clock():
    """模拟时钟"""
    return SimClock()


@pytest.fixture
def sim_scheduler(sim_clock):
    """模拟调度器"""
    return SimScheduler(sim_clock)


@pytest.fixture
def contract_validator():
    """契约验证器（非严格模式）"""
    return ContractValidator(strict=False)


@pytest.fixture
def strict_contract_validator():
    """严格契约验证器"""
    return ContractValidator(strict=True)


# ============ 状态 Fixtures ============

@pytest.fixture
def empty_shared() -> Dict[str, Any]:
    """空的 shared 字典"""
    return SharedState().model_dump()


@pytest.fixture
def idle_shared() -> Dict[str, Any]:
    """IDLE 状态的 shared"""
    state = SharedState(
        Global_State=GlobalState(
            brain_state=BrainState(status=BrainStatus.IDLE)
        )
    )
    return state.model_dump()


@pytest.fixture
def fetch_instruction_shared(idle_shared) -> Dict[str, Any]:
    """包含取物指令的 shared"""
    idle_shared["current_instruction"] = Instruction(
        type="text",
        content="拿那个蓝色盒子给我",
        timestamp=0.0,
        session_id="test_001",
    ).model_dump()
    return idle_shared


# ============ 工具函数 ============

def load_scenario_yaml(name: str) -> Dict[str, Any]:
    """加载 YAML 场景文件"""
    import yaml
    scenario_dir = Path(__file__).parent / "fixtures" / "scenarios"
    with open(scenario_dir / f"{name}.yaml", 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)
