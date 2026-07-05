from __future__ import annotations

from pydantic import BaseModel


class ScriptResult(BaseModel):
    ok: bool
    name: str
    detail: str = ""
    # 成功执行后对用户播报的话术（经 speak 回调 → TTS）。为空则不播报。
    speak_text: str = ""
