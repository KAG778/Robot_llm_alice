# brain/nodes/l3/skill_scheduler.py
"""Skill 调度器

在 L3 层负责调度 Skill 的执行顺序，管理 Task DAG 和 Skill DAG 的执行状态。
"""
import time
from typing import Any, Dict, List, Optional, Tuple
from pocketflow import Node

from brain.schemas.task_dag import TaskDAG, TaskNode, TaskStatus
from brain.schemas.skill_dag import SkillDAG, SkillNode, SkillStatus
from brain.schemas.state import BrainState, BrainStatus


class SkillSchedulerNode(Node):
    """Skill 调度器节点

    职责：
    1. 管理 Task DAG 的执行状态
    2. 调度每个 Task 内的 Skill DAG 执行
    3. 处理并行执行和依赖关系
    4. 不调用 LLM
    """

    def prep(self, shared):
        """准备输入数据"""
        task_dag = shared.get("task_dag")
        brain_state = shared.get("Global_State", {}).get("brain_state", BrainState())
        interrupt_flag = shared.get("Global_State", {}).get("interrupt_flag", False)
        return task_dag, brain_state, interrupt_flag

    def exec(self, inputs) -> Dict[str, Any]:
        """执行调度"""
        task_dag, brain_state, interrupt_flag = inputs

        if task_dag is None:
            return {"error": "task_dag 为空", "action": "error"}

        # 处理中断
        if interrupt_flag:
            return {
                "action": "pause",
                "brain_state": BrainState(
                    status=BrainStatus.PAUSED,
                    task_id=brain_state.task_id,
                    interrupt_flag=True,
                    timestamp=time.time(),
                ),
            }

        # 检查是否所有任务都完成
        if task_dag.is_completed():
            return {
                "action": "completed",
                "brain_state": BrainState(
                    status=BrainStatus.IDLE,
                    timestamp=time.time(),
                ),
            }

        # 获取可执行的 Task
        ready_tasks = task_dag.get_ready_tasks()
        if not ready_tasks:
            # 检查是否有正在运行的任务
            running_tasks = [
                tid for tid, node in task_dag.nodes.items()
                if node.status == TaskStatus.RUNNING
            ]
            if running_tasks:
                return {"action": "wait", "running_tasks": running_tasks}
            else:
                # 没有可执行的任务，也没有运行中的任务，可能是死锁
                return {"action": "deadlock", "error": "无可执行任务"}

        # 选择要执行的 Task 和 Skill
        scheduled = []
        for task_id in ready_tasks:
            task_node = task_dag.nodes[task_id]

            # 如果 Task 还没有开始执行，标记为 RUNNING
            if task_node.status != TaskStatus.RUNNING:
                task_dag.mark_running(task_id)

            # 获取该 Task 的可执行 Skill
            if task_node.skill_dag:
                ready_skills = task_node.skill_dag.get_ready_skills()
                for skill_id in ready_skills:
                    scheduled.append({
                        "task_id": task_id,
                        "skill_id": skill_id,
                        "skill_node": task_node.skill_dag.nodes[skill_id],
                    })

        if not scheduled:
            # 有 ready 的 Task 但没有 ready 的 Skill
            # 可能是 Skill DAG 还没构建或已完成
            for task_id in ready_tasks:
                task_node = task_dag.nodes[task_id]
                if task_node.skill_dag is None:
                    return {
                        "action": "need_skill_dag",
                        "task_id": task_id,
                    }
                elif task_node.skill_dag.is_completed():
                    # Skill DAG 完成，标记 Task 完成
                    task_dag.mark_completed(task_id)
                    return {"action": "task_completed", "task_id": task_id}

        return {
            "action": "execute",
            "scheduled": scheduled,
            "brain_state": BrainState(
                status=BrainStatus.EXECUTING,
                task_id=scheduled[0]["task_id"] if scheduled else None,
                current_node="L3_SkillScheduler",
                timestamp=time.time(),
            ),
        }

    def post(self, shared, prep_res, exec_res):
        """后处理"""
        if "error" in exec_res:
            shared["scheduler_error"] = exec_res["error"]
            return "error"

        action = exec_res.get("action")

        # 更新 brain_state
        if "brain_state" in exec_res:
            if "Global_State" not in shared:
                shared["Global_State"] = {}
            shared["Global_State"]["brain_state"] = exec_res["brain_state"]

        # 记录调度结果
        shared["scheduled_skills"] = exec_res.get("scheduled", [])

        # 根据 action 返回路由
        if action == "execute":
            return "execute"
        elif action == "completed":
            return "completed"
        elif action == "pause":
            return "pause"
        elif action == "wait":
            return "wait"
        elif action == "task_completed":
            return "task_completed"
        elif action == "need_skill_dag":
            return "need_skill_dag"
        elif action == "deadlock":
            return "error"

        return "default"
