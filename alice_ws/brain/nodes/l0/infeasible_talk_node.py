# brain/nodes/l0/infeasible_talk_node.py
"""L0 不可行任务拒绝节点

当 TaskDAGParser 判定任务不可行时，构造一个只含 TALK skill 的
ROS dispatch JSON 并输出，完成语音拒绝闭环。
"""
from __future__ import annotations

import os
import time
from pocketflow import Node

from brain.interfaces.ros2_comm.schemas import RosSkillItem, RosTaskDispatch
from brain.interfaces.ros2_comm.skill_dispatch import dump_ros_dispatch
from brain.schemas.state import AuditEvent, EventType
from brain.observability.emit import emit_audit_event

# 固定拒绝模板 ID (对应 speech_templates.yaml)
INFEASIBLE_TEMPLATE_ID = "60"  # "抱歉，这个任务超出了我的能力范围，我暂时无法完成。"

# ROS dispatch 输出目录 (默认与 run_real.py 一致)
DEFAULT_OUTPUT_DIR = "output/integration"


class InfeasibleTalkNode(Node):
    """构造 TALK skill dispatch 并输出，用于语音拒绝不可行任务"""

    def prep(self, shared):
        reject_reason = shared.get("reject_reason", "")
        output_dir = shared.get("dispatch_output_dir", DEFAULT_OUTPUT_DIR)
        return reject_reason, output_dir

    def exec(self, inputs):
        reject_reason, output_dir = inputs

        # 构造只含一个 TALK skill 的 dispatch
        talk_skill = RosSkillItem(
            skill_id=4,  # TALK skill_id
            params={"dynamic_template": reject_reason},  # 使用动态模板，播报具体原因
        )
        dispatch = RosTaskDispatch(ID="", skills=[talk_skill])

        # 输出 JSON 文件
        filepath = dump_ros_dispatch(dispatch, output_dir)
        print(f"[InfeasibleTalk] 已下发拒绝语音: {filepath}")
        print(f"[InfeasibleTalk] 拒绝原因: {reject_reason}")

        return {"filepath": filepath, "reject_reason": reject_reason}

    def post(self, shared, prep_res, exec_res):
        if exec_res:
            audit_event = AuditEvent(
                event_type=EventType.DECISION,
                payload={
                    "action": "infeasible_talk",
                    "reject_reason": exec_res["reject_reason"],
                    "dispatch_file": exec_res["filepath"],
                },
                timestamp=time.time(),
                session_id=(
                    shared.get("current_instruction").session_id
                    if shared.get("current_instruction")
                    else "unknown"
                ),
                task_id="infeasible",
            )
            emit_audit_event(shared, audit_event)
        return "default"
