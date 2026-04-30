"""ClassifyNode: LLM function calling intent classification."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from pocketflow import Node

from brain.llm.ports import ChatMessage, ChatResult


INTENT_CLASSIFICATION_TOOLS = [{
    "type": "function",
    "function": {
        "name": "classify_intent",
        "description": (
            "Classify user input into one of three intent types:\n"
            "- 'chitchat': Casual conversation, greetings, jokes, small talk.\n"
            "- 'qa': Questions seeking information, including search queries, "
            "knowledge questions, web fetch requests, or any request to look up "
            "or retrieve information (e.g., 'search for X', 'fetch URL', 'what is X', "
            "'帮我搜索', '帮我查一下', '帮我抓取').\n"
            "- 'task': Physical action commands for the robot to execute "
            "(e.g., 'go to kitchen', 'bring water', 'pick up object', "
            "'去厨房', '拿水', '把书放好'). "
            "IMPORTANT: requests to search/fetch/query information are 'qa', NOT 'task'. "
            "Only classify as 'task' when the user wants the robot to physically do something."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "intent_type": {
                    "type": "string",
                    "enum": ["chitchat", "qa", "task"],
                    "description": "The classified intent type"
                },
                "confidence": {
                    "type": "number",
                    "description": "Confidence score 0-1"
                }
            },
            "required": ["intent_type", "confidence"]
        }
    }
}]

_CLASSIFY_SYSTEM_PROMPT = (
    "You are an intent classifier for a humanoid robot. "
    "Classify each user message as 'chitchat', 'qa', or 'task'.\n"
    "Key rule: information-seeking requests (search, query, fetch, look up, "
    "搜索, 查询, 抓取, 获取) are ALWAYS 'qa', even if phrased as 'help me search/fetch'. "
    "Only 'task' when the user wants a PHYSICAL action by the robot."
)

INTENT_CLASSIFICATION_TOOL_CHOICE = {
    "type": "function",
    "function": {"name": "classify_intent"}
}


class ClassifyNode(Node):
    """Classifies user input intent using LLM function calling."""

    def prep(self, shared):
        user_input = shared.get("conv_user_input", "")
        llm = shared.get("ports", {}).get("llm")
        conv_buffer = shared.get("conv_buffer")
        return user_input, llm, conv_buffer

    def exec(self, inputs):
        user_input, llm, conv_buffer = inputs

        if llm is None:
            return "chitchat", 0.5

        messages = []
        if conv_buffer is not None:
            messages = conv_buffer.to_chat_messages()
        messages.append({"role": "user", "content": user_input})

        chat_messages = [ChatMessage(role="system", content=_CLASSIFY_SYSTEM_PROMPT)]
        for m in messages:
            chat_messages.append(ChatMessage(role=m["role"], content=m["content"]))

        result = llm.chat(
            chat_messages,
            temperature=0.1,
            tools=INTENT_CLASSIFICATION_TOOLS,
            tool_choice=INTENT_CLASSIFICATION_TOOL_CHOICE,
        )

        if result.tool_calls:
            for tc in result.tool_calls:
                if tc.name == "classify_intent":
                    try:
                        args = json.loads(tc.arguments)
                        intent_type = args.get("intent_type", "chitchat")
                        confidence = args.get("confidence", 0.5)
                        if intent_type not in ("chitchat", "qa", "task"):
                            intent_type = "chitchat"
                        return intent_type, confidence
                    except (json.JSONDecodeError, KeyError):
                        pass

        return "chitchat", 0.5

    def post(self, shared, prep_res, exec_res):
        intent_type, confidence = exec_res
        shared["conv_intent"] = intent_type
        shared["conv_confidence"] = confidence
        print(f"  [ClassifyNode] >>> Intent: {intent_type} (confidence: {confidence:.2f})")
        return intent_type
