"""ChitchatNode: direct LLM reply for chitchat intent."""
from __future__ import annotations

from pocketflow import Node

from brain.llm.ports import ChatMessage
from brain.conversation.persona import build_chitchat_prompt


class ChitchatNode(Node):
    """Handles chitchat intent with direct LLM reply."""

    def prep(self, shared):
        user_input = shared.get("conv_user_input", "")
        llm = shared.get("ports", {}).get("llm")
        conv_buffer = shared.get("conv_buffer")
        scenario = shared.get("conv_scenario", "home")
        return user_input, llm, conv_buffer, scenario

    def exec(self, inputs):
        user_input, llm, conv_buffer, scenario = inputs

        if llm is None:
            return "抱歉，我现在无法连接语言服务。"

        messages = [ChatMessage(role="system", content=build_chitchat_prompt(scenario))]
        if conv_buffer is not None:
            for m in conv_buffer.to_chat_messages():
                messages.append(ChatMessage(role=m["role"], content=m["content"]))
        messages.append(ChatMessage(role="user", content=user_input))

        result = llm.chat(messages, temperature=0.7)
        return result.content or "我不太确定如何回答这个问题。"

    def post(self, shared, prep_res, exec_res):
        shared["conv_response"] = exec_res
        print(f"  [ChitchatNode] >>> Generated reply")
        return "default"
