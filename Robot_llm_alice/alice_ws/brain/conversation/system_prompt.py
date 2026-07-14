"""向后兼容：系统提示词现由 persona 提供（home 场景）。"""
from brain.conversation.persona import build_chitchat_prompt

SYSTEM_PROMPT = build_chitchat_prompt("home")
