#!/usr/bin/env python3
"""ros2_comm JSON 输出 — 多场景可视化测试

覆盖场景:
  1. DELIVERY  — 把杯子拿给张三
  2. TRANSPORT — 把文件夹搬到会议室
  3. SWITCH_CONTROL — 关灯
  4. NOTIFY   — 告诉张三开会了
  5. GUIDE    — 带李四去会议室
"""
import sys, os, json, shutil
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from brain.schemas.task_dag import TaskDAG, TaskNode, TaskType
from brain.nodes.l1.skill_dag_builder import SkillDAGBuilderNode
from brain.nodes.l1.skill_param_binder import SkillParamBinderNode
from brain.interfaces.ros2_comm import (
    build_ros_dispatch, dump_ros_dispatch,
)

OUTPUT_DIR = os.path.join(os.path.dirname(__file__),
                          "..", "brain", "interfaces",
                          "ros2_comm", "output")

# ── 场景定义 ──────────────────────────────────────────────

SCENARIOS = [
    {
        "name": "DELIVERY",
        "node": TaskNode(
            task_id="T1", task_type=TaskType.DELIVERY,
            verb="拿给",
            objects={"item": "杯子", "recipient": "张三"},
            raw_text="把杯子拿给张三", confidence=0.95,
        ),
    },
    {
        "name": "TRANSPORT",
        "node": TaskNode(
            task_id="T2", task_type=TaskType.TRANSPORT,
            verb="搬到",
            objects={"item": "文件夹", "destination": "会议室"},
            raw_text="把文件夹搬到会议室", confidence=0.9,
        ),
    },
    {
        "name": "SWITCH_CONTROL",
        "node": TaskNode(
            task_id="T3", task_type=TaskType.SWITCH_CONTROL,
            verb="关灯",
            objects={"switch": "办公室灯"},
            raw_text="关灯", confidence=0.95,
        ),
    },
    {
        "name": "NOTIFY",
        "node": TaskNode(
            task_id="T4", task_type=TaskType.NOTIFY,
            verb="通知",
            objects={"person": "张三", "message": "开会了"},
            raw_text="告诉张三开会了", confidence=0.9,
        ),
    },
    {
        "name": "GUIDE",
        "node": TaskNode(
            task_id="T5", task_type=TaskType.GUIDE,
            verb="带去",
            objects={"person": "李四", "destination": "会议室"},
            raw_text="带李四去会议室", confidence=0.9,
        ),
    },
]


# ── 流水线 ────────────────────────────────────────────────

def run_pipeline(task_node: TaskNode) -> dict:
    """单个场景: DAG构建 → 参数绑定 → JSON 序列化"""
    task_dag = TaskDAG(raw_input=task_node.raw_text)
    task_dag.nodes[task_node.task_id] = task_node

    builder = SkillDAGBuilderNode()
    shared = {"task_dag": task_dag, "aligned_task_dag": None}
    prep = builder.prep(shared)
    exc = builder.exec(prep)
    builder.post(shared, prep, exc)

    binder = SkillParamBinderNode()
    shared["Session_Context"] = {"current_entities": {}}
    prep = binder.prep(shared)
    exc = binder.exec(prep)
    binder.post(shared, prep, exc)

    skill_dag = task_node.skill_dag
    dispatch = build_ros_dispatch(skill_dag, operator_id="")
    filename = f"{task_node.task_id}_{task_node.task_type.value}.json"
    fp = dump_ros_dispatch(dispatch, OUTPUT_DIR, filename=filename)
    return {"filepath": fp, "dispatch": dispatch}


# ── 可视化打印 ────────────────────────────────────────────

def print_dispatch(name: str, dispatch):
    """可视化打印单个 RosTaskDispatch"""
    print(f"\n{'='*65}")
    print(f"  {name}: ID={dispatch.ID}")
    print(f"{'='*65}")

    for i, skill in enumerate(dispatch.skills, 1):
        print(f"  [{i}] skill_id={skill.skill_id}")

        if skill.params:
            for k, v in skill.params.items():
                v_str = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
                if len(v_str) > 70:
                    v_str = v_str[:67] + "..."
                print(f"        {k}: {v_str}")
        else:
            print(f"        (无参数)")
        print()


# ── 主入口 ────────────────────────────────────────────────

if __name__ == "__main__":
    # 清空旧输出
    if os.path.exists(OUTPUT_DIR):
        shutil.rmtree(OUTPUT_DIR)

    print("\n" + "▓" * 65)
    print("  ROS2 通信 JSON 输出 — 多场景可视化测试")
    print("  SkillDAG 构建 → 参数绑定 → JSON 落盘")
    print("▓" * 65)

    results = []
    for scenario in SCENARIOS:
        name = scenario["name"]
        node = scenario["node"]
        try:
            r = run_pipeline(node)
            results.append((name, r))
            print_dispatch(name, r["dispatch"])
            print(f"  >> 文件: {r['filepath']}")
        except Exception as e:
            import traceback
            print(f"\n  ✗ {name} 失败: {e}")
            traceback.print_exc()

    # 汇总
    print(f"\n{'='*65}")
    print(f"  汇总: {len(results)}/{len(SCENARIOS)} 个场景成功")
    print(f"  输出目录: {OUTPUT_DIR}")
    print(f"{'='*65}")
    for name, r in results:
        n_skills = len(r["dispatch"].skills)
        print(f"    {name:20s} → {n_skills} skills → {os.path.basename(r['filepath'])}")
    print()
