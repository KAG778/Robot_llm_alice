# brain/nodes/l0/task_dag_parser.py
from __future__ import annotations
import json
from pocketflow import Node
from brain.schemas.instruction import Instruction
from brain.schemas.task_dag import TaskDAG, TaskNode, TaskType
from brain.llm.ports import ChatMessage, LlmPort


TASK_DAG_PARSE_SYSTEM_PROMPT = """你是一个机器人任务解析器。将用户的自然语言指令解析为 Task DAG。

Task 类型包括：
- DELIVERY: 商品交付 (把X拿给Y)
- TRANSPORT: 商品搬运 (把X从A搬到B)
- ARRANGE: 商品整理 (整理X)
- INVENTORY: 库存盘点 (检查/盘点X)
- MAINTENANCE: 清洁维护 (清理/维护X)
- GUIDE: 顾客引导 (带Y去X)
- PATROL: 安全巡检 (巡视X)
- STANDBY: 等待待命 (在X等待)
- SWITCH_CONTROL: 开关控制 (关灯/开灯/开关门)
- CHARGE: 回充电桩 (去充电/回充电桩)
- NOTIFY: 通知/告知 (告诉Y某事/通知Y)

【重要】任务拆分规则：
1. 每个独立的动作必须拆分为单独的 Task
2. 当指令包含"然后"、"接着"、"之后"、"再"等连接词时，必须拆分为多个 Task，并建立串行依赖关系
3. 每个 Task 只能包含一个主要动作（一个动词）

示例 1 - 复合指令拆分：
输入："请把书放到书架上，然后关灯"
输出：
{
  "tasks": [
    {
      "task_id": "T1",
      "task_type": "TRANSPORT",
      "verb": "放到",
      "objects": {"item": "书", "destination": "书架"},
      "dependencies": [],
      "raw_text": "把书放到书架上"
    },
    {
      "task_id": "T2",
      "task_type": "SWITCH_CONTROL",
      "verb": "关",
      "objects": {"device": "灯"},
      "dependencies": ["T1"],
      "raw_text": "关灯"
    }
  ],
  "confidence": 0.9
}

示例 2 - 三步复合指令：
输入："先去厨房拿水杯，然后装水，接着送给用户"
输出：
{
  "tasks": [
    {
      "task_id": "T1",
      "task_type": "TRANSPORT",
      "verb": "拿",
      "objects": {"item": "水杯", "location": "厨房"},
      "dependencies": [],
      "raw_text": "去厨房拿水杯"
    },
    {
      "task_id": "T2",
      "task_type": "MAINTENANCE",
      "verb": "装",
      "objects": {"item": "水", "container": "水杯"},
      "dependencies": ["T1"],
      "raw_text": "装水"
    },
    {
      "task_id": "T3",
      "task_type": "DELIVERY",
      "verb": "送给",
      "objects": {"item": "水杯", "recipient": "用户"},
      "dependencies": ["T2"],
      "raw_text": "送给用户"
    }
  ],
  "confidence": 0.9
}

依赖关系识别：
- "先...然后"、"之后"、"接着"、"再" → 拆分为多个 Task，建立串行依赖
- "同时"、"一边...一边" → 拆分为多个 Task，并行无依赖
- 如果 Task B 的输入依赖 Task A 的输出 → 串行依赖

输出 JSON 格式：
{
  "tasks": [
    {
      "task_id": "T1",
      "task_type": "DELIVERY",
      "verb": "拿给",
      "objects": {"item": "红色盒子", "recipient": "小明"},
      "dependencies": [],
      "raw_text": "帮我拿红色盒子给小明"
    }
  ],
  "confidence": 0.9
}

仅输出 JSON，不要输出其它文字。"""


class TaskDAGParserNode(Node):
    """L0: Task DAG 解析节点，调用 LLM 将指令解析为 Task DAG"""

    def prep(self, shared):
        instruction = shared.get("current_instruction")
        ports = shared.get("ports", {})
        # Use fast model for structured parsing if PARSE_MODEL env var is set
        try:
            from brain.llm.qwen_client import QwenChatClient
            llm = QwenChatClient.get_fast_client()
        except Exception:
            llm = ports.get("llm")
        return instruction, llm

    def exec(self, inputs):
        instruction, llm = inputs

        if not isinstance(instruction, Instruction):
            return None

        if not isinstance(llm, LlmPort):
            return self._fallback_parse(instruction.content)

        return self._llm_parse(llm, instruction.content)

    def _llm_parse(self, llm: LlmPort, content: str) -> TaskDAG:
        user_msg = f"用户指令：{content}"
        try:
            res = llm.chat([
                ChatMessage(role="system", content=TASK_DAG_PARSE_SYSTEM_PROMPT),
                ChatMessage(role="user", content=user_msg)
            ], temperature=0.2)

            data = json.loads(res.content.strip())
            return self._build_dag(content, data)
        except Exception as e:
            import traceback
            print(f"[TaskDAGParser] LLM 解析失败, 回退到 fallback: {e}")
            traceback.print_exc()
            return self._fallback_parse(content)

    def _build_dag(self, raw_input: str, data: dict) -> TaskDAG:
        """从 LLM 输出构建 TaskDAG"""
        nodes = {}
        edges = []

        for item in data.get("tasks", []):
            task_id = item["task_id"]
            task_type = TaskType(item["task_type"])

            node = TaskNode(
                task_id=task_id,
                task_type=task_type,
                verb=item.get("verb", ""),
                objects=item.get("objects", {}),
                dependencies=item.get("dependencies", []),
                raw_text=item.get("raw_text", ""),
                confidence=data.get("confidence", 0.5)
            )
            nodes[task_id] = node

            # 构建边
            for dep_id in node.dependencies:
                edges.append((dep_id, task_id))

        return TaskDAG(
            raw_input=raw_input,
            nodes=nodes,
            edges=edges,
            parse_confidence=data.get("confidence", 0.5)
        )

    def _fallback_parse(self, content: str) -> TaskDAG:
        """简单回退解析：生成单任务 DAG"""
        node = TaskNode(
            task_id="T1",
            task_type=TaskType.DELIVERY,
            verb="处理",
            objects={"raw": content},
            dependencies=[],
            raw_text=content,
            confidence=0.3
        )
        return TaskDAG(
            raw_input=content,
            nodes={"T1": node},
            edges=[],
            parse_confidence=0.3
        )

    def post(self, shared, prep_res, exec_res):
        shared["task_dag"] = exec_res
        return "default"
