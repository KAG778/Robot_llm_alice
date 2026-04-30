# brain/nodes/l1/feasibility_checker.py
"""L1 可行性检查节点

放在 IntentRefiner 之后，利用 TaskDAG + 意图 + 实体等信息，
综合判断任务是否在机器人能力范围内。

判断策略（两者结合）：
1. TaskType 白名单校验 — 已知 TaskType 才可行
2. LLM 语义判断 — 结合意图细节判断是否真正可执行
"""
from __future__ import annotations

import json
import time
from pocketflow import Node
from brain.schemas.task_dag import TaskDAG, TaskType
from brain.schemas.state import AuditEvent, EventType
from brain.llm.ports import ChatMessage, LlmPort
from brain.observability.emit import emit_audit_event
from brain.config.skill_templates import SKILL_TEMPLATES


# 有模板支持的 TaskType（机器人真正能执行的）
SUPPORTED_TASK_TYPES = set(SKILL_TEMPLATES.keys())

FEASIBILITY_CHECK_PROMPT = """你是一个机器人能力评估器。根据以下信息判断机器人是否能完成该任务。

## 机器人能力范围

机器人是一个无人商超场景的服务机器人，具备以下能力：
- 导航到预定义位置（基于 SLAM）
- 用视觉定位物体（基于 VLM）
- 抓取和放置物体（重量限制 5kg，需要合适的抓取策略）
- 语音交互（TTS 播报）
- 关灯（蚂蚁规划 + TCP）
- 回充电桩
- 扫描区域、等待、验证状态
- 通过工位定位人物（基于位置知识库，如"张三"对应"张三工位"）
- 交付物品给人（通过导航到人的工位，语音通知，然后将物品放置在旁边的方式完成）

机器人不能做的事情包括但不限于：倒水、做饭、写代码、回答知识问题、唱歌、跳舞、开空调、打电话、上网、拍照、清洗物品等。

## 关于人物识别和交付的说明
- 机器人可以识别预定义的人物（如"张三"、"李四"），通过位置知识库将人名映射到工位坐标
- 机器人不能直接将物品交到人手上，但可以通过以下流程完成交付：
  1. 导航到接收者的工位
  2. 语音通知接收者
  3. 将物品放置在工位旁边的平面上（如桌面）
- 这种方式可以完成"把X拿给Y"类型的交付任务

## 判断规则

1. 任务类型是否在机器人能力范围内
2. 任务涉及的具体动作是否可执行（如"倒水"虽然涉及杯子但机器人无法倒水）
3. 任务对象是否可操作（如液体、气体无法抓取）

输出严格 JSON：
{
  "feasible": true/false,
  "reject_reason": "拒绝原因（仅 feasible=false 时填写）"
}

仅输出 JSON，不要输出其它文字。"""


class FeasibilityCheckerNode(Node):
    """L1 可行性检查：TaskType 白名单 + LLM 语义判断"""

    def prep(self, shared):
        task_dag = shared.get("task_dag")
        intent = shared.get("current_intent")
        instruction = shared.get("current_instruction")
        ports = shared.get("ports", {})
        llm = ports.get("llm")
        return task_dag, intent, instruction, llm

    def exec(self, inputs):
        task_dag, intent, instruction, llm = inputs

        if not isinstance(task_dag, TaskDAG):
            return None

        # 第一层：TaskType 白名单校验
        for task_id, node in task_dag.nodes.items():
            if node.task_type not in SUPPORTED_TASK_TYPES:
                return f"不支持的任务类型: {node.task_type.value}"

        # 第二层：LLM 语义判断（始终执行）
        # 白名单只能拦截 TaskType 不对的情况，
        # 但 LLM 可能把"倒水"错误映射成 DELIVERY，白名单拦不住，
        # 所以需要 LLM 结合原始指令 + 意图细节做二次判断。
        if isinstance(llm, LlmPort):
            raw_input = task_dag.raw_input
            intent_info = ""
            if intent:
                intent_info = f"\n意图类型: {intent.intent_type}\n参数: {json.dumps(intent.slots, ensure_ascii=False)}"

            # 汇总 TaskDAG 中的任务信息
            tasks_info = ""
            for tid, node in task_dag.nodes.items():
                tasks_info += f"\n任务[{tid}]: 类型={node.task_type.value}, 动词={node.verb}, 对象={node.objects}"

            user_msg = f"用户指令：{raw_input}{intent_info}\n解析结果：{tasks_info}"
            try:
                res = llm.chat([
                    ChatMessage(role="system", content=FEASIBILITY_CHECK_PROMPT),
                    ChatMessage(role="user", content=user_msg),
                ], temperature=0.1)
                data = json.loads(res.content.strip())
                if not data.get("feasible", True):
                    return data.get("reject_reason", "该任务不在机器人能力范围内")
            except Exception as e:
                print(f"[FeasibilityChecker] LLM 判断异常，放行: {e}")

        # 通过检查
        return None

    def post(self, shared, prep_res, exec_res):
        if isinstance(exec_res, str):
            # 不可行，走拒绝链路
            shared["reject_reason"] = exec_res
            print(f"[FeasibilityChecker] 任务不可行: {exec_res}")

            audit_event = AuditEvent(
                event_type=EventType.DECISION,
                payload={"action": "infeasible", "reason": exec_res},
                timestamp=time.time(),
                session_id=(
                    shared.get("current_instruction").session_id
                    if shared.get("current_instruction")
                    else "unknown"
                ),
            )
            emit_audit_event(shared, audit_event)
            return "infeasible"

        return "default"
