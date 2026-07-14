# brain/interfaces/ros2_comm/skill_dispatch.py
"""SkillDAG → ROS 精简 JSON 序列化与落盘

将绑定完参数的 SkillDAG 转换为精简格式:
  {"ID": "001", "skills": [{"skill_id": 1, "params": {...}}, ...]}
按拓扑排序顺序排列 skills 数组，ROS 端按顺序执行。
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from brain.schemas.skill_dag import SkillDAG, SkillNode
from brain.schemas.task_dag import TaskDAG, TaskNode
from brain.config.skill_templates import get_skill_metadata
from brain.interfaces.ros2_comm.schemas import (
    RosSkillItem,
    RosTaskDispatch,
)
from brain.knowledge.query_impl import get_knowledge_query_service
from brain.knowledge.query_port import QueryDomain


def _topological_sort(skill_dag: SkillDAG) -> List[str]:
    """对 SkillDAG 做拓扑排序，返回执行顺序"""
    in_degree = {
        sid: len(node.dependencies)
        for sid, node in skill_dag.nodes.items()
    }
    order = []
    queue = sorted(sid for sid, d in in_degree.items() if d == 0)

    while queue:
        sid = queue.pop(0)
        order.append(sid)
        for other_id, other_node in skill_dag.nodes.items():
            if sid in other_node.dependencies:
                in_degree[other_id] -= 1
                if in_degree[other_id] == 0:
                    queue.append(other_id)
        queue.sort()

    return order


def _resolve_nav_target(target) -> any:
    """解析 Nav 技能的 target 参数

    如果 target 是位置名称（字符串），则查询知识库获取坐标。
    如果 target 已经是坐标列表，则直接返回。
    如果 target 是变量占位符（如 $person_workstation），保持原样（应该在更早阶段被解析）。

    Args:
        target: 位置名称（字符串）或坐标列表 [x, y] 或 [x, y, theta]

    Returns:
        坐标列表 [x, y] 或 [x, y, theta]，如果查询失败则返回原值
    """
    # 如果已经是列表格式，直接返回
    if isinstance(target, list):
        return target

    # 如果是字符串，尝试查询知识库
    if isinstance(target, str):
        # 如果是变量占位符（以 $ 开头），保持原样
        # 这些应该在 skill_param_binder 阶段被解析
        if target.startswith('$'):
            # 警告：变量占位符没有被解析
            import logging
            logger = logging.getLogger(__name__)
            logger.warning(f"Nav target contains unresolved variable: {target}")
            return target

        try:
            query_service = get_knowledge_query_service()
            result = query_service.query_exact(QueryDomain.LOCATION, target, "position")

            if result.success and result.value:
                # 返回坐标列表
                return result.value
        except Exception:
            pass

    # 查询失败或其他类型，返回原值
    return target


def build_ros_dispatch(
    skill_dag: SkillDAG,
    operator_id: str = "",
    task_id: str = "",
) -> RosTaskDispatch:
    """将绑定后的 SkillDAG 构建为 ROS 精简下发包

    Args:
        skill_dag: 已绑定参数的 SkillDAG
        operator_id: 操作员 ID
        task_id: TaskDAG 中的任务 ID，用于 feedback 回传

    Returns:
        RosTaskDispatch — {"ID": "...", "task_id": "...", "skills": [...]}
    """
    execution_order = _topological_sort(skill_dag)

    skills = []
    for sid in execution_order:
        node = skill_dag.nodes[sid]
        metadata = get_skill_metadata(node.skill_type)
        skill_id = metadata.skill_id if metadata else 0

        # 复制参数并进行转换
        params = dict(node.params)

        # 如果是 Nav 技能，转换 target 参数
        if node.skill_type == "Nav" and "target" in params:
            params["target"] = _resolve_nav_target(params["target"])

        skills.append(RosSkillItem(
            skill_id=skill_id,
            params=params,
        ))

    return RosTaskDispatch(ID=operator_id, task_id=task_id, skills=skills)


def dump_ros_dispatch(
    dispatch: RosTaskDispatch,
    output_dir: str,
    filename: Optional[str] = None,
) -> str:
    """将 RosTaskDispatch 序列化为 JSON 并写入文件

    Returns:
        写入的文件完整路径
    """
    os.makedirs(output_dir, exist_ok=True)

    if filename is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{dispatch.ID}_{ts}.json"

    filepath = os.path.join(output_dir, filename)
    data = dispatch.model_dump()

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    return filepath


def dispatch_from_task_dag(
    task_dag: TaskDAG,
    output_dir: str,
    operator_id: str = "",
) -> List[str]:
    """从整个 TaskDAG 生成所有任务的精简 JSON 文件

    Returns:
        所有生成的文件路径列表
    """
    filepaths = []
    for task_id, task_node in task_dag.nodes.items():
        if task_node.skill_dag is None:
            continue
        dispatch = build_ros_dispatch(task_node.skill_dag, operator_id)
        fp = dump_ros_dispatch(dispatch, output_dir)
        filepaths.append(fp)
    return filepaths
