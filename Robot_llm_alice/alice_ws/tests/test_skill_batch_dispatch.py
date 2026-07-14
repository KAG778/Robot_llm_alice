#!/usr/bin/env python3
"""测试批量 Skill 下发到 ROS 层

模拟真实场景：
1. 从任务模板生成完整的 SkillDAG
2. 绑定实际参数
3. 批量转换成 ROS 通信格式
4. 验证下发数据结构
"""
import json
from typing import Any, Dict, List

from brain.config.skill_templates import (
    SKILL_METADATA,
    SKILL_TEMPLATES,
    SkillTemplateLibrary,
)
from brain.schemas.skill_dag import SkillDAG, SkillNode, SkillType
from brain.schemas.task_dag import TaskType


def build_skill_dag_from_template(
    task_type: TaskType,
    task_id: str,
    bound_params: Dict[str, Any],
) -> SkillDAG:
    """从模板构建 SkillDAG 并绑定参数

    Args:
        task_type: 任务类型
        task_id: 任务 ID
        bound_params: 参数绑定字典 (占位符 -> 实际值)
    """
    library = SkillTemplateLibrary()
    template = library.get_best_template(task_type)

    if not template:
        raise ValueError(f"No template found for {task_type}")

    dag = SkillDAG(
        task_id=task_id,
        template_used=template.name,
        confidence=template.confidence,
    )

    # 构建节点
    for idx, step in enumerate(template.skills):
        skill_id = f"S{idx + 1}"

        # 绑定参数：将 $placeholder 替换为实际值
        resolved_params = {}
        for param_name, param_value in step.params.items():
            if isinstance(param_value, str) and param_value.startswith("$"):
                placeholder = param_value[1:]  # 去掉 $
                if placeholder in bound_params:
                    resolved_params[param_name] = bound_params[placeholder]
                else:
                    resolved_params[param_name] = param_value  # 保留占位符
            else:
                resolved_params[param_name] = param_value

        # 解析依赖
        dependencies = []
        for dep_str in template.dependencies:
            if "→" in dep_str:
                from_id, to_id = dep_str.split("→")
                if to_id.strip() == skill_id:
                    dependencies.append(from_id.strip())

        node = SkillNode(
            skill_id=skill_id,
            skill_type=step.skill_type,
            params=resolved_params,
            dependencies=dependencies,
        )
        dag.nodes[skill_id] = node

    # 构建边
    dag.edges = library.parse_dependencies(template.dependencies)

    return dag


def skill_dag_to_ros_batch(dag: SkillDAG) -> List[Dict[str, Any]]:
    """将 SkillDAG 转换为 ROS 批量下发格式

    Returns:
        [
            {"skill_id": 1, "node_id": "S1", "params": {...}, "dependencies": [...]},
            {"skill_id": 2, "node_id": "S2", "params": {...}, "dependencies": [...]},
            ...
        ]
    """
    ros_commands = []

    # 按拓扑顺序排列
    levels = dag._topological_levels()

    for level in levels:
        for node_id in level:
            node = dag.nodes[node_id]
            metadata = SKILL_METADATA.get(node.skill_type)

            if metadata:
                ros_cmd = {
                    "skill_id": metadata.skill_id,  # ROS 层识别的技能序号
                    "node_id": node_id,             # DAG 中的节点 ID
                    "skill_name": metadata.name,    # 技能名称 (调试用)
                    "params": node.params,          # 绑定后的参数
                    "dependencies": node.dependencies,
                }
                ros_commands.append(ros_cmd)

    return ros_commands


def print_ros_batch(ros_commands: List[Dict[str, Any]], title: str = ""):
    """格式化打印 ROS 批量命令"""
    print(f"\n{'=' * 60}")
    print(f"ROS 批量下发: {title}")
    print(f"{'=' * 60}")
    print(f"共 {len(ros_commands)} 个 Skills\n")

    for cmd in ros_commands:
        deps = f" <- {cmd['dependencies']}" if cmd['dependencies'] else ""
        print(f"[{cmd['node_id']}] skill_id={cmd['skill_id']} ({cmd['skill_name']}){deps}")
        if cmd['params']:
            print(f"     params: {json.dumps(cmd['params'], ensure_ascii=False)}")

    print(f"\n--- JSON 格式 (发送给 ROS) ---")
    print(json.dumps(ros_commands, ensure_ascii=False, indent=2))


def main():
    print("=" * 60)
    print("Skill 批量下发测试")
    print("=" * 60)

    # ========================================
    # 测试 1: DELIVERY 任务 (把红色杯子拿给张三)
    # ========================================
    print("\n\n【测试 1】DELIVERY: 把红色杯子拿给张三")

    delivery_params = {
        "item_area": [5.2, 3.1],           # 物品所在区域坐标
        "item": "红色杯子",                 # 要抓取的物品 (语义参数)
        "item_height": 0.12,               # RAG 查询的物体高度 (米)
        "vlm_config": {                    # VLM 配置
            "prompt_template": "locate_for_grasp",
            "confidence_threshold": 0.85,
            "max_attempts": 3,
        },
        "item_policy": "cup_grasp_v1",     # 抓取策略
        "recipient_workstation": [10.5, 8.2],  # 接收者工位坐标
    }

    delivery_dag = build_skill_dag_from_template(
        TaskType.DELIVERY,
        task_id="T001",
        bound_params=delivery_params,
    )

    print("\n--- SkillDAG 结构 ---")
    print(delivery_dag.to_ascii())

    ros_batch = skill_dag_to_ros_batch(delivery_dag)
    print_ros_batch(ros_batch, "DELIVERY 任务")

    # ========================================
    # 测试 2: TRANSPORT 任务 (把文件从A搬到B)
    # ========================================
    print("\n\n【测试 2】TRANSPORT: 把文件从办公桌搬到会议室")

    transport_params = {
        "item_area": [2.0, 4.5],
        "item": "蓝色文件夹",
        "item_height": 0.03,               # 文件夹高度
        "vlm_config": {
            "prompt_template": "locate_for_grasp",
            "confidence_threshold": 0.8,
            "max_attempts": 3,
        },
        "item_policy": "folder_grasp_v1",
        "destination": [15.0, 12.0],
    }

    transport_dag = build_skill_dag_from_template(
        TaskType.TRANSPORT,
        task_id="T002",
        bound_params=transport_params,
    )

    print("\n--- SkillDAG 结构 ---")
    print(transport_dag.to_ascii())

    ros_batch = skill_dag_to_ros_batch(transport_dag)
    print_ros_batch(ros_batch, "TRANSPORT 任务")

    # ========================================
    # 测试 3: GUIDE 任务 (带访客去会议室)
    # ========================================
    print("\n\n【测试 3】GUIDE: 带访客去会议室")

    guide_params = {
        "person_workstation": [1.0, 1.0],  # 访客当前位置
        "destination": [20.0, 15.0],       # 会议室位置
    }

    guide_dag = build_skill_dag_from_template(
        TaskType.GUIDE,
        task_id="T003",
        bound_params=guide_params,
    )

    print("\n--- SkillDAG 结构 ---")
    print(guide_dag.to_ascii())

    ros_batch = skill_dag_to_ros_batch(guide_dag)
    print_ros_batch(ros_batch, "GUIDE 任务")

    # ========================================
    # 测试 4: 验证 DAG 结构
    # ========================================
    print("\n\n【测试 4】DAG 结构验证")
    for dag, name in [
        (delivery_dag, "DELIVERY"),
        (transport_dag, "TRANSPORT"),
        (guide_dag, "GUIDE"),
    ]:
        is_valid, errors = dag.validate_structure()
        status = "✓ 合法" if is_valid else f"✗ 错误: {errors}"
        print(f"  {name}: {status}")


if __name__ == "__main__":
    main()

