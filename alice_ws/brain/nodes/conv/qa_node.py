"""QANode: ReAct tool calling loop for QA intent (MCP optional)."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from pocketflow import Node

from brain.llm.ports import ChatMessage, ChatResult, ToolCall
from brain.mcp.ports import ToolCallResult, ToolInfo


MAX_TOOL_ROUNDS = 5
TOOL_RESULT_MAX_CHARS = 3000
QA_SYSTEM_PROMPT = (
    "You are a helpful assistant for a home robot named Juliet, with access to external tools. "
    "When the user asks a question that requires real-time information, "
    "web content, or domain knowledge, ALWAYS use the available tools to get accurate information. "
    "Analyze the question, select relevant tools, call them, and synthesize a concise answer. "
    "If the question can be answered from your training data with high confidence, you may answer directly. "
    "STRICT OUTPUT FORMAT: plain text only, absolutely no Markdown (no **, no #, no -, no `), "
    "no URLs, no parenthetical notes. Answer in 1-2 sentences, under 40 Chinese characters or 30 English words. "
    "The output will be read aloud directly by a TTS system. "
    "Respond in the same language as the user's question (Chinese or English)."
)


class QANode(Node):
    """Handles QA intent with ReAct tool calling loop (falls back to LLM-only if no MCP)."""

    def prep(self, shared):
        user_input = shared.get("conv_user_input", "")
        llm = shared.get("ports", {}).get("llm")
        mcp_pool = shared.get("ports", {}).get("mcp")
        conv_buffer = shared.get("conv_buffer")
        return user_input, llm, mcp_pool, conv_buffer

    def exec(self, inputs):
        user_input, llm, mcp_pool, conv_buffer = inputs

        if llm is None:
            return "抱歉，我现在无法处理您的问题（无LLM后端）。"

        if mcp_pool is None or not mcp_pool.any_server_connected():
            print("  [QANode] No MCP tools available, using LLM-only response")
            return self._llm_only_answer(llm, user_input, conv_buffer)

        mcp_tools = mcp_pool.list_all_tools()
        if not mcp_tools:
            print("  [QANode] No tools discovered, using LLM-only response")
            return self._llm_only_answer(llm, user_input, conv_buffer)

        openai_tools = self._convert_mcp_tools(mcp_tools)
        messages = self._build_messages(llm, user_input, conv_buffer, openai_tools)

        for round_num in range(MAX_TOOL_ROUNDS):
            print(f"  [QANode] >>> Round {round_num + 1}/{MAX_TOOL_ROUNDS}: calling LLM with {len(openai_tools)} tools")
            result = llm.chat(messages, temperature=0.2, tools=openai_tools, tool_choice="auto")

            if not result.tool_calls:
                print(f"  [QANode] >>> LLM provided final answer (no tool calls)")
                return result.content or "我找不到您问题的答案。"

            for tc in result.tool_calls:
                print(f"  [QANode] >>> Tool call: {tc.name}({tc.arguments})")
                try:
                    args = json.loads(tc.arguments) if tc.arguments else {}
                except json.JSONDecodeError:
                    args = {}

                tool_result: ToolCallResult = mcp_pool.call_tool(tc.name, args)

                if tool_result.is_error:
                    print(f"  [QANode] >>> Tool error: {tool_result.content[:200]}")
                else:
                    result_preview = tool_result.content[:200].replace("\n", " ")
                    print(f"  [QANode] >>> Tool result: {result_preview}...")

                content = tool_result.content or ""
                if len(content) > TOOL_RESULT_MAX_CHARS:
                    content = content[:TOOL_RESULT_MAX_CHARS] + "\n... (truncated)"

                messages.append(ChatMessage(role="assistant", content=None, tool_calls=[tc]))
                messages.append(ChatMessage(role="tool", content=content, tool_call_id=tc.id))

        print(f"  [QANode] >>> Max rounds ({MAX_TOOL_ROUNDS}) reached, requesting final answer")
        result = llm.chat(messages, temperature=0.3, tools=None, tool_choice=None)
        return result.content or "我收集了一些信息但无法综合出完整答案。"

    def post(self, shared, prep_res, exec_res):
        shared["conv_response"] = exec_res
        print(f"  [QANode] >>> Response stored ({len(exec_res)} chars)")
        return "default"

    def _convert_mcp_tools(self, mcp_tools: List[ToolInfo]) -> List[Dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.input_schema,
                }
            }
            for t in mcp_tools
        ]

    def _build_messages(self, llm, user_input: str, conv_buffer, openai_tools) -> List[ChatMessage]:
        messages = [ChatMessage(role="system", content=QA_SYSTEM_PROMPT)]
        if conv_buffer is not None:
            recent = conv_buffer.to_chat_messages()[-6:]
            for m in recent:
                messages.append(ChatMessage(role=m["role"], content=m["content"]))
        messages.append(ChatMessage(role="user", content=user_input))
        return messages

    def _llm_only_answer(self, llm, user_input: str, conv_buffer) -> str:
        messages = [
            ChatMessage(role="system", content="You are a helpful assistant. Answer the user's question to the best of your ability. Respond in the same language as the user."),
            ChatMessage(role="user", content=user_input),
        ]
        result = llm.chat(messages, temperature=0.3)
        return result.content or "抱歉，我无法处理您的问题。"
