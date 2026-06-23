from __future__ import annotations

from pydantic import BaseModel


class ScriptResult(BaseModel):
    ok: bool
    name: str
    detail: str = ""
