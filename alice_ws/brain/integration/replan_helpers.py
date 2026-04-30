"""重规划辅助函数

提供部分重执行、参数修改等功能
"""
import logging
from typing import List, Optional, Dict, Any

from brain.schemas.skill_dag import SkillDAG, SkillNode
from brain.interfaces.ros2_comm.schemas import RosTaskDispatch, RosSkillItem
from brain.config.skill_templates import get_skill_metadata

logger = logging.getLogger(__name__)


def get_skills_from_index(skill_dag: SkillDAG, start_index: int) -> List[SkillNode]:
    """从指定索引开始获取技能列表

    Args:
        skill_dag: 技能DAG
        start_index: 起始索引（0表示从第一个技能开始）

    Returns:
        从start_index开始的技能节点列表
    """
    if not skill_dag or not skill_dag.nodes:
        return []

    # 获取所有技能节点，按执行顺序排序
    all_skills = list(skill_dag.nodes.values())

    # 如果start_index超出范围，返回空列表
    if start_index >= len(all_skills):
        logger.warning(f"start_index {start_index} >= skill count {len(all_skills)}")
        return []

    # 返回从start_index开始的技能
    remaining_skills = all_skills[start_index:]
    logger.info(f"Extracted {len(remaining_skills)} skills from index {start_index}")

    return remaining_skills


def build_partial_dispatch(
    skills: List[SkillNode],
    task_id: str,
    vlm_summary: str = ""
) -> RosTaskDispatch:
    """构建部分技能的dispatch消息

    Args:
        skills: 要执行的技能列表
        task_id: 任务ID
        vlm_summary: VLM总结（可选）

    Returns:
        RosTaskDispatch对象
    """
    if not skills:
        raise ValueError("Skills list is empty")

    # 构建技能配置列表
    skill_items = []
    for skill_node in skills:
        metadata = get_skill_metadata(skill_node.skill_type)
        skill_id = metadata.skill_id if metadata else 0

        item = RosSkillItem(
            skill_id=skill_id,
            params=skill_node.params or {},
            dependencies=[]  # 部分重执行时不需要依赖关系
        )
        skill_items.append(item)

    dispatch = RosTaskDispatch(
        ID=task_id,
        skills=skill_items
    )

    logger.info(f"Built partial dispatch with {len(skill_items)} skills for task {task_id}")

    return dispatch


def apply_param_modifications(
    skill_node: SkillNode,
    modifications: Dict[str, Any]
) -> None:
    """应用参数修改到技能节点

    Args:
        skill_node: 要修改的技能节点
        modifications: 参数修改字典
    """
    if not modifications:
        return

    if skill_node.params is None:
        skill_node.params = {}

    for key, value in modifications.items():
        old_value = skill_node.params.get(key)
        skill_node.params[key] = value
        logger.info(f"Modified param '{key}': {old_value} → {value}")


def get_skill_index_by_name(skill_dag: SkillDAG, skill_name: str) -> Optional[int]:
    """根据技能名称获取其在DAG中的索引

    Args:
        skill_dag: 技能DAG
        skill_name: 技能名称

    Returns:
        技能索引，如果未找到返回None
    """
    if not skill_dag or not skill_dag.nodes:
        return None

    all_skills = list(skill_dag.nodes.values())

    for idx, skill in enumerate(all_skills):
        if skill.skill_name == skill_name:
            return idx

    logger.warning(f"Skill '{skill_name}' not found in DAG")
    return None


def build_ros_dispatch_from_index(
    skill_dag: SkillDAG,
    vlm_summary: str,
    task_id: str,
    start_index: int = 0
) -> RosTaskDispatch:
    """从指定索引开始构建ROS dispatch

    Args:
        skill_dag: 技能DAG
        vlm_summary: VLM总结
        task_id: 任务ID
        start_index: 起始索引（0表示从第一个技能开始）

    Returns:
        RosTaskDispatch对象
    """
    skills = get_skills_from_index(skill_dag, start_index)

    if not skills:
        raise ValueError(f"No skills found from index {start_index}")

    return build_partial_dispatch(skills, task_id, vlm_summary)
