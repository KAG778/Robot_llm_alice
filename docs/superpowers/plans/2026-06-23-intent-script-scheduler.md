# 意图抽取→排序→映射固定脚本 上层调度重构 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 `alice_ws` 上层从 L0–L4 多层动作拆分，重构为「意图抽取 → 优先级排序 → 映射固定脚本」的轻量调度，并提供 `auto_patrol` 与 `auto_fetch_deliver` 两个占位脚本。

**Architecture:** 新增 `brain/scheduler/` 包：`intent_extractor`（LLM 抽取有序意图，关键词 fallback）→ `intent_ranker`（优先级表 + 稳定排序）→ `dispatcher`（逐意图查 `scripts/registry` 调脚本，处理全可执行/全不可执行/混合二次沟通三分支）。`run_real.py` 的 task 分支改调 `run_task_pipeline`，三分类与对话分支保留，删除废弃的 L0–L4 节点与规划 flow。

**Tech Stack:** Python 3、pydantic v2、PyYAML、pytest；现有 `brain.llm.ports.LlmPort` 抽象。

> 所有命令均在 `alice_ws/` 目录下执行（pytest rootdir 在此，`brain.*` 直接可导入）。
> 设计依据：`docs/superpowers/specs/2026-06-23-intent-script-scheduler-design.md`

---

## File Structure

新增（均在 `alice_ws/brain/scheduler/`）：
- `__init__.py` — 包导出
- `intent_schema.py` — `ScriptIntentType` / `ScriptIntent` / `IntentPlan` / `PipelineResult`
- `intent_extractor.py` — `extract_intents(instruction, llm) -> IntentPlan`
- `intent_ranker.py` — `rank(plan, priority) -> IntentPlan` + 加载优先级配置
- `scripts/__init__.py`
- `scripts/result.py` — `ScriptResult`
- `scripts/auto_patrol.py` — `auto_patrol(ctx) -> ScriptResult`
- `scripts/auto_fetch_deliver.py` — `auto_fetch_deliver(object_name, ctx) -> ScriptResult`
- `scripts/registry.py` — `ScriptSpec` + `SCRIPT_REGISTRY`
- `dispatcher.py` — `run_task_pipeline(...)` + pending 续接

新增配置：
- `alice_ws/brain/config/intents/script_priority.yaml`

新增测试（`alice_ws/tests/scheduler/`）：
- `__init__.py`、`test_intent_extractor.py`、`test_intent_ranker.py`、`test_scripts.py`、`test_dispatcher.py`

修改：
- `alice_ws/brain/integration/run_real.py`（task 分支替换）
- `alice_ws/brain/app/run_sim.py`（改为驱动新 pipeline 的最小演示）

删除：
- `alice_ws/brain/nodes/l0/`、`l1/`、`l2/`、`l3/`、`l4/`（整目录）
- `alice_ws/brain/flows/main_flow.py`、`safety_flow.py`、`replan_flow.py`、`clarification_flow.py`
- 失效测试：`tests/test_l1_nodes.py`、`tests/test_intent_parser.py`（及其它仅依赖被删节点的测试，Task 7 grep 确认）

---

## Task 1: scheduler 包骨架 + 数据模型

**Files:**
- Create: `brain/scheduler/__init__.py`
- Create: `brain/scheduler/intent_schema.py`
- Create: `tests/scheduler/__init__.py`
- Test: `tests/scheduler/test_intent_schema.py`

- [ ] **Step 1: 写失败测试**

`tests/scheduler/__init__.py` 写入空内容。

`tests/scheduler/test_intent_schema.py`:

```python
from brain.scheduler.intent_schema import (
    ScriptIntentType, ScriptIntent, IntentPlan, PipelineResult,
)


def test_script_intent_defaults():
    si = ScriptIntent(seq=0, type=ScriptIntentType.PATROL, raw="去巡检")
    assert si.args == {}
    assert si.type == ScriptIntentType.PATROL


def test_fetch_intent_carries_object():
    si = ScriptIntent(
        seq=1, type=ScriptIntentType.FETCH_DELIVER,
        args={"object": "水杯"}, raw="把水杯拿来",
    )
    assert si.args["object"] == "水杯"


def test_intent_plan_and_result():
    plan = IntentPlan(raw_input="去巡检", intents=[
        ScriptIntent(seq=0, type=ScriptIntentType.PATROL, raw="去巡检"),
    ])
    assert len(plan.intents) == 1
    res = PipelineResult(status="executed", message="ok")
    assert res.executed == [] and res.unsupported == []
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/scheduler/test_intent_schema.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'brain.scheduler'`

- [ ] **Step 3: 实现**

`brain/scheduler/__init__.py`:

```python
"""上层调度：意图抽取 → 排序 → 映射固定脚本。"""
```

`brain/scheduler/intent_schema.py`:

```python
from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List

from pydantic import BaseModel, Field


class ScriptIntentType(str, Enum):
    """可映射到固定脚本的意图类型。"""
    PATROL = "patrol"               # 自动巡检
    FETCH_DELIVER = "fetch_deliver"  # 自动抓物递送
    UNSUPPORTED = "unsupported"      # 无对应脚本（兜底）


class ScriptIntent(BaseModel):
    """单个意图。"""
    seq: int                                   # 用户语序中的位置
    type: ScriptIntentType
    args: Dict[str, Any] = Field(default_factory=dict)
    raw: str = ""                              # 原文片段，用于二次沟通话术


class IntentPlan(BaseModel):
    """有序意图列表。"""
    raw_input: str
    intents: List[ScriptIntent] = Field(default_factory=list)


class PipelineResult(BaseModel):
    """一次调度的结果。

    status:
      - "executed"               全部可执行，已按序执行
      - "unsupported_all"        全部不可执行
      - "awaiting_confirmation"  混合，已发起二次沟通，等待用户确认
      - "cancelled"              用户取消
      - "empty"                  无可识别意图
    """
    status: str
    message: str = ""
    executed: List[Dict[str, Any]] = Field(default_factory=list)
    unsupported: List[ScriptIntent] = Field(default_factory=list)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/scheduler/test_intent_schema.py -v`
Expected: PASS（3 passed）

- [ ] **Step 5: 提交**

```bash
git add brain/scheduler/__init__.py brain/scheduler/intent_schema.py tests/scheduler/__init__.py tests/scheduler/test_intent_schema.py
git commit -m "feat(scheduler): add intent/result schemas"
```

---

## Task 2: 意图抽取器（fallback 优先 TDD）

**Files:**
- Create: `brain/scheduler/intent_extractor.py`
- Test: `tests/scheduler/test_intent_extractor.py`

说明：先实现并测试**无 LLM 的关键词 fallback**（确定性、可单测）；LLM 路径在 Step 3 一并实现，但测试只覆盖 fallback（LLM 路径在 Task 8 冒烟验证）。

- [ ] **Step 1: 写失败测试**

`tests/scheduler/test_intent_extractor.py`:

```python
from brain.scheduler.intent_extractor import extract_intents
from brain.scheduler.intent_schema import ScriptIntentType


def test_fallback_patrol():
    plan = extract_intents("去前台那边巡检一下", llm=None)
    assert [i.type for i in plan.intents] == [ScriptIntentType.PATROL]


def test_fallback_fetch_with_object():
    plan = extract_intents("帮我把水杯拿过来", llm=None)
    assert plan.intents[0].type == ScriptIntentType.FETCH_DELIVER
    assert plan.intents[0].args.get("object") == "水杯"


def test_fallback_unsupported():
    plan = extract_intents("把灯打开", llm=None)
    assert plan.intents[0].type == ScriptIntentType.UNSUPPORTED


def test_fallback_mixed_order_preserved():
    plan = extract_intents("先去巡检，然后把螺丝刀拿来", llm=None)
    types = [i.type for i in plan.intents]
    assert types == [ScriptIntentType.PATROL, ScriptIntentType.FETCH_DELIVER]
    assert plan.intents[0].seq == 0 and plan.intents[1].seq == 1
    assert plan.intents[1].args.get("object") == "螺丝刀"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/scheduler/test_intent_extractor.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'brain.scheduler.intent_extractor'`

- [ ] **Step 3: 实现**

`brain/scheduler/intent_extractor.py`:

```python
from __future__ import annotations

import json
import re
from typing import List, Optional

from brain.llm.ports import ChatMessage, LlmPort
from brain.scheduler.intent_schema import (
    IntentPlan, ScriptIntent, ScriptIntentType,
)

# 关键词
_PATROL_KW = ["巡检", "巡逻", "查岗", "巡视", "排查"]
_FETCH_KW = ["拿", "取", "递", "抓", "拿来", "拿过来", "送来", "给我"]
# 子句切分符
_SPLIT_RE = re.compile(r"[，,。.；;]|然后|接着|之后|再|先")
# 物体名抽取：动词后到结尾的名词片段（fallback 粗略）
_FETCH_OBJ_RE = re.compile(r"(?:把|帮我把|帮我)?\s*([一-龥A-Za-z0-9]+?)\s*"
                           r"(?:拿来|拿过来|拿走|拿|取来|取|递过来|递|抓|送来|给我)")

LLM_SYSTEM_PROMPT = (
    "你是机器人上层调度的意图抽取器。把用户指令拆解为【有序意图列表】"
    "（注意：是意图，不是底层动作）。每个意图只能归为以下三类之一：\n"
    "- patrol: 自动巡检/巡逻/查岗类。\n"
    "- fetch_deliver: 抓取某物体并递送回来；必须给出 object（物体名称）。\n"
    "- unsupported: 其余一切无法归入上两类的动作（如导航、开关门、放置、清洁等）。\n"
    '仅输出 JSON：{"intents":[{"type":"patrol|fetch_deliver|unsupported",'
    '"object":"<仅 fetch_deliver 需要>","raw":"<原文片段>"}]}。'
    "保持用户语序，不要输出其它文字。"
)


def extract_intents(instruction: str, llm: Optional[LlmPort]) -> IntentPlan:
    """把指令解析为有序意图列表。优先 LLM，失败/无 LLM 回退关键词。"""
    instruction = (instruction or "").strip()
    if not instruction:
        return IntentPlan(raw_input=instruction, intents=[])

    if isinstance(llm, LlmPort):
        plan = _llm_extract(instruction, llm)
        if plan is not None:
            return plan

    return _fallback_extract(instruction)


def _llm_extract(instruction: str, llm: LlmPort) -> Optional[IntentPlan]:
    try:
        res = llm.chat(
            [
                ChatMessage(role="system", content=LLM_SYSTEM_PROMPT),
                ChatMessage(role="user", content=f"指令：{instruction}"),
            ],
            temperature=0.1,
        )
        data = json.loads((res.content or "").strip())
        intents: List[ScriptIntent] = []
        for seq, item in enumerate(data.get("intents", [])):
            try:
                itype = ScriptIntentType(item.get("type", "unsupported"))
            except ValueError:
                itype = ScriptIntentType.UNSUPPORTED
            args = {}
            if itype == ScriptIntentType.FETCH_DELIVER and item.get("object"):
                args["object"] = str(item["object"]).strip()
            intents.append(ScriptIntent(
                seq=seq, type=itype, args=args, raw=str(item.get("raw", "")),
            ))
        return IntentPlan(raw_input=instruction, intents=intents)
    except Exception:
        return None


def _fallback_extract(instruction: str) -> IntentPlan:
    clauses = [c.strip() for c in _SPLIT_RE.split(instruction) if c and c.strip()]
    if not clauses:
        clauses = [instruction]

    intents: List[ScriptIntent] = []
    for clause in clauses:
        itype = ScriptIntentType.UNSUPPORTED
        args = {}
        if any(kw in clause for kw in _PATROL_KW):
            itype = ScriptIntentType.PATROL
        elif any(kw in clause for kw in _FETCH_KW):
            itype = ScriptIntentType.FETCH_DELIVER
            m = _FETCH_OBJ_RE.search(clause)
            if m and m.group(1):
                args["object"] = m.group(1)
        intents.append(ScriptIntent(
            seq=len(intents), type=itype, args=args, raw=clause,
        ))
    return IntentPlan(raw_input=instruction, intents=intents)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/scheduler/test_intent_extractor.py -v`
Expected: PASS（4 passed）

> 若 `test_fallback_fetch_with_object` 因正则抽取到的物体名不等于「水杯」而失败，
> 调整 `_FETCH_OBJ_RE` 使其优先匹配紧邻动词的名词；以测试断言为准修正正则后重跑。

- [ ] **Step 5: 提交**

```bash
git add brain/scheduler/intent_extractor.py tests/scheduler/test_intent_extractor.py
git commit -m "feat(scheduler): add intent extractor with keyword fallback"
```

---

## Task 3: 优先级配置 + 稳定排序

**Files:**
- Create: `brain/config/intents/script_priority.yaml`
- Create: `brain/scheduler/intent_ranker.py`
- Test: `tests/scheduler/test_intent_ranker.py`

- [ ] **Step 1: 写失败测试**

`tests/scheduler/test_intent_ranker.py`:

```python
from brain.scheduler.intent_ranker import rank, load_priority
from brain.scheduler.intent_schema import (
    IntentPlan, ScriptIntent, ScriptIntentType,
)


def _plan(*types):
    return IntentPlan(
        raw_input="x",
        intents=[ScriptIntent(seq=i, type=t, raw="") for i, t in enumerate(types)],
    )


def test_same_priority_stable():
    plan = _plan(ScriptIntentType.FETCH_DELIVER, ScriptIntentType.PATROL)
    pr = {"patrol": 10, "fetch_deliver": 10, "unsupported": 99}
    out = rank(plan, pr)
    # 同级保持用户语序
    assert [i.type for i in out.intents] == [
        ScriptIntentType.FETCH_DELIVER, ScriptIntentType.PATROL,
    ]


def test_cross_priority_sorted():
    plan = _plan(ScriptIntentType.FETCH_DELIVER, ScriptIntentType.PATROL)
    pr = {"patrol": 5, "fetch_deliver": 10, "unsupported": 99}
    out = rank(plan, pr)
    assert [i.type for i in out.intents][0] == ScriptIntentType.PATROL


def test_load_priority_has_keys():
    pr = load_priority()
    assert "patrol" in pr and "fetch_deliver" in pr
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/scheduler/test_intent_ranker.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'brain.scheduler.intent_ranker'`

- [ ] **Step 3: 实现**

`brain/config/intents/script_priority.yaml`:

```yaml
# 意图 → 脚本优先级（数值越小越先执行；同级保持用户语序）
script_priority:
  patrol: 10
  fetch_deliver: 10
  unsupported: 99
```

`brain/scheduler/intent_ranker.py`:

```python
from __future__ import annotations

import os
from typing import Dict

import yaml

from brain.scheduler.intent_schema import IntentPlan

_DEFAULT_PRIORITY = {"patrol": 10, "fetch_deliver": 10, "unsupported": 99}
_CONFIG_PATH = os.path.join(
    os.path.dirname(__file__), "..", "config", "intents", "script_priority.yaml",
)


def load_priority() -> Dict[str, int]:
    """加载优先级配置，缺失时回退默认值。"""
    try:
        with open(os.path.abspath(_CONFIG_PATH), "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        pr = dict(_DEFAULT_PRIORITY)
        pr.update({k: int(v) for k, v in (data.get("script_priority") or {}).items()})
        return pr
    except Exception:
        return dict(_DEFAULT_PRIORITY)


def rank(plan: IntentPlan, priority: Dict[str, int]) -> IntentPlan:
    """按优先级稳定排序（Python sorted 稳定，同级保持原 seq 顺序）。"""
    ordered = sorted(
        plan.intents,
        key=lambda i: priority.get(i.type.value, 99),
    )
    return IntentPlan(raw_input=plan.raw_input, intents=ordered)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/scheduler/test_intent_ranker.py -v`
Expected: PASS（3 passed）

- [ ] **Step 5: 提交**

```bash
git add brain/config/intents/script_priority.yaml brain/scheduler/intent_ranker.py tests/scheduler/test_intent_ranker.py
git commit -m "feat(scheduler): add priority config and stable ranker"
```

---

## Task 4: 固定脚本 + 注册表

**Files:**
- Create: `brain/scheduler/scripts/__init__.py`
- Create: `brain/scheduler/scripts/result.py`
- Create: `brain/scheduler/scripts/auto_patrol.py`
- Create: `brain/scheduler/scripts/auto_fetch_deliver.py`
- Create: `brain/scheduler/scripts/registry.py`
- Test: `tests/scheduler/test_scripts.py`

- [ ] **Step 1: 写失败测试**

`tests/scheduler/test_scripts.py`:

```python
from brain.scheduler.scripts.auto_patrol import auto_patrol
from brain.scheduler.scripts.auto_fetch_deliver import auto_fetch_deliver
from brain.scheduler.scripts.registry import SCRIPT_REGISTRY
from brain.scheduler.intent_schema import ScriptIntentType


def test_auto_patrol_ok():
    r = auto_patrol(ctx={})
    assert r.ok is True and r.name == "auto_patrol"


def test_fetch_deliver_ok():
    r = auto_fetch_deliver("水杯", ctx={})
    assert r.ok is True
    assert "水杯" in r.detail


def test_fetch_deliver_missing_object():
    r = auto_fetch_deliver("", ctx={})
    assert r.ok is False


def test_registry_specs():
    assert SCRIPT_REGISTRY[ScriptIntentType.PATROL].required_args == []
    assert SCRIPT_REGISTRY[ScriptIntentType.FETCH_DELIVER].required_args == ["object"]
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/scheduler/test_scripts.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'brain.scheduler.scripts'`

- [ ] **Step 3: 实现**

`brain/scheduler/scripts/__init__.py`:

```python
"""固定脚本：每个脚本完成一整类任务（占位实现，预留真实下发）。"""
```

`brain/scheduler/scripts/result.py`:

```python
from __future__ import annotations

from pydantic import BaseModel


class ScriptResult(BaseModel):
    ok: bool
    name: str
    detail: str = ""
```

`brain/scheduler/scripts/auto_patrol.py`:

```python
from __future__ import annotations

from typing import Any, Dict, Optional

from brain.scheduler.scripts.result import ScriptResult


def auto_patrol(ctx: Optional[Dict[str, Any]] = None) -> ScriptResult:
    """自动巡检（占位实现）。"""
    detail = "自动巡检 启动：按预设巡检路线巡逻一圈并返回。"
    print(f"🚓 [脚本] {detail}")
    # TODO: 真实下发——通过 ros2_comm 调用 kevin_ws 巡检入口
    return ScriptResult(ok=True, name="auto_patrol", detail=detail)
```

`brain/scheduler/scripts/auto_fetch_deliver.py`:

```python
from __future__ import annotations

from typing import Any, Dict, Optional

from brain.scheduler.scripts.result import ScriptResult


def auto_fetch_deliver(
    object_name: str, ctx: Optional[Dict[str, Any]] = None,
) -> ScriptResult:
    """自动抓取指定物体并递送回来（占位实现）。"""
    object_name = (object_name or "").strip()
    if not object_name:
        return ScriptResult(
            ok=False, name="auto_fetch_deliver", detail="缺少要抓取的物体名称。",
        )
    detail = f"自动抓取『{object_name}』并递送回来。"
    print(f"🦾 [脚本] {detail}")
    # TODO: 真实下发——通过 ros2_comm 调用 kevin_ws 抓取递送入口，传入 object_name
    return ScriptResult(ok=True, name="auto_fetch_deliver", detail=detail)
```

`brain/scheduler/scripts/registry.py`:

```python
from __future__ import annotations

from typing import Any, Callable, Dict, List

from pydantic import BaseModel, ConfigDict

from brain.scheduler.intent_schema import ScriptIntentType
from brain.scheduler.scripts.auto_patrol import auto_patrol
from brain.scheduler.scripts.auto_fetch_deliver import auto_fetch_deliver


class ScriptSpec(BaseModel):
    """脚本规格：可调用对象 + 所需参数名。"""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    fn: Callable[..., Any]
    required_args: List[str] = []


SCRIPT_REGISTRY: Dict[ScriptIntentType, ScriptSpec] = {
    ScriptIntentType.PATROL: ScriptSpec(fn=auto_patrol, required_args=[]),
    ScriptIntentType.FETCH_DELIVER: ScriptSpec(
        fn=auto_fetch_deliver, required_args=["object"],
    ),
}
```

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/scheduler/test_scripts.py -v`
Expected: PASS（4 passed）

- [ ] **Step 5: 提交**

```bash
git add brain/scheduler/scripts/ tests/scheduler/test_scripts.py
git commit -m "feat(scheduler): add fixed scripts (patrol, fetch_deliver) and registry"
```

---

## Task 5: 调度器（三分支 + 二次沟通续接）

**Files:**
- Create: `brain/scheduler/dispatcher.py`
- Test: `tests/scheduler/test_dispatcher.py`

设计要点：
- `run_task_pipeline(instruction, llm, *, speak, session_id="default")` 为唯一入口。
- `speak(text)` 为语音回调（解耦 IO，便于单测）；默认 `print`。
- pending 计划存于模块级 `_PENDING[session_id]`（跨调用持久，便于二次沟通续接）。
- 调用时若该 session 有 pending，则把本次 instruction 当作确认/取消处理。

- [ ] **Step 1: 写失败测试**

`tests/scheduler/test_dispatcher.py`:

```python
import pytest

from brain.scheduler import dispatcher
from brain.scheduler.dispatcher import run_task_pipeline


@pytest.fixture(autouse=True)
def _clear_pending():
    dispatcher._PENDING.clear()
    yield
    dispatcher._PENDING.clear()


def _spy():
    said = []
    return said, (lambda t: said.append(t))


def test_all_supported_executes(monkeypatch):
    said, speak = _spy()
    r = run_task_pipeline("先巡检，然后把水杯拿来", llm=None, speak=speak,
                          session_id="s1")
    assert r.status == "executed"
    names = [e["name"] for e in r.executed]
    assert names == ["auto_patrol", "auto_fetch_deliver"]


def test_all_unsupported_speaks(monkeypatch):
    said, speak = _spy()
    r = run_task_pipeline("把灯打开", llm=None, speak=speak, session_id="s2")
    assert r.status == "unsupported_all"
    assert said and "无法" in said[0]
    assert r.executed == []


def test_mixed_awaits_confirmation(monkeypatch):
    said, speak = _spy()
    r = run_task_pipeline("先巡检，再把灯打开", llm=None, speak=speak,
                          session_id="s3")
    assert r.status == "awaiting_confirmation"
    assert said  # 已发起二次沟通
    assert "s3" in dispatcher._PENDING


def test_confirm_executes_pending(monkeypatch):
    said, speak = _spy()
    run_task_pipeline("先巡检，再把灯打开", llm=None, speak=speak, session_id="s4")
    r2 = run_task_pipeline("可以", llm=None, speak=speak, session_id="s4")
    assert r2.status == "executed"
    assert [e["name"] for e in r2.executed] == ["auto_patrol"]
    assert "s4" not in dispatcher._PENDING


def test_deny_cancels_pending(monkeypatch):
    said, speak = _spy()
    run_task_pipeline("先巡检，再把灯打开", llm=None, speak=speak, session_id="s5")
    r2 = run_task_pipeline("算了不用了", llm=None, speak=speak, session_id="s5")
    assert r2.status == "cancelled"
    assert "s5" not in dispatcher._PENDING


def test_empty_input():
    said, speak = _spy()
    r = run_task_pipeline("", llm=None, speak=speak, session_id="s6")
    assert r.status == "empty"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/scheduler/test_dispatcher.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'brain.scheduler.dispatcher'`

- [ ] **Step 3: 实现**

`brain/scheduler/dispatcher.py`:

```python
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from brain.llm.ports import LlmPort
from brain.scheduler.intent_extractor import extract_intents
from brain.scheduler.intent_ranker import load_priority, rank
from brain.scheduler.intent_schema import (
    IntentPlan, PipelineResult, ScriptIntent, ScriptIntentType,
)
from brain.scheduler.scripts.registry import SCRIPT_REGISTRY

Speak = Callable[[str], None]

# 跨调用持久的待确认计划：session_id -> [可执行意图]
_PENDING: Dict[str, List[ScriptIntent]] = {}

_CONFIRM_KW = ["可以", "好", "好的", "行", "是", "对", "确认", "执行", "yes", "ok", "嗯"]
_DENY_KW = ["不", "否", "取消", "算了", "不用", "别", "no"]


def run_task_pipeline(
    instruction: str,
    llm: Optional[LlmPort],
    *,
    speak: Optional[Speak] = None,
    session_id: str = "default",
    ctx: Optional[Dict[str, Any]] = None,
) -> PipelineResult:
    """上层调度入口：意图抽取 → 排序 → 映射固定脚本。"""
    speak = speak or (lambda t: print(f"[TTS] {t}"))
    ctx = ctx or {}
    instruction = (instruction or "").strip()

    # 1) 有待确认计划 → 把本次输入当作确认/取消
    if session_id in _PENDING:
        return _resolve_pending(instruction, speak, session_id, ctx)

    if not instruction:
        return PipelineResult(status="empty", message="空指令")

    # 2) 抽取 + 排序
    plan = rank(extract_intents(instruction, llm), load_priority())

    supported = [i for i in plan.intents if i.type in SCRIPT_REGISTRY]
    unsupported = [i for i in plan.intents
                   if i.type == ScriptIntentType.UNSUPPORTED]

    if not supported and not unsupported:
        return PipelineResult(status="empty", message="未识别到任何意图")

    # 3) 三分支
    if supported and not unsupported:
        return _execute(supported, speak, ctx)

    if unsupported and not supported:
        msg = "抱歉，这些动作我暂时无法完成：" + _join(unsupported)
        speak(msg)
        return PipelineResult(status="unsupported_all", message=msg,
                              unsupported=unsupported)

    # 混合 → 二次沟通
    _PENDING[session_id] = supported
    msg = (
        "我可以为你做：" + _join(supported) +
        "；但这些暂时做不了：" + _join(unsupported) +
        "。需要我先完成可执行的部分吗？"
    )
    speak(msg)
    return PipelineResult(status="awaiting_confirmation", message=msg,
                          unsupported=unsupported)


def _resolve_pending(
    instruction: str, speak: Speak, session_id: str, ctx: Dict[str, Any],
) -> PipelineResult:
    pending = _PENDING.pop(session_id, [])
    text = instruction
    if any(kw in text for kw in _DENY_KW):
        msg = "好的，已取消。"
        speak(msg)
        return PipelineResult(status="cancelled", message=msg)
    if any(kw in text for kw in _CONFIRM_KW):
        return _execute(pending, speak, ctx)
    # 既非确认也非取消：放弃 pending，按新指令处理
    return run_task_pipeline(instruction, llm=None, speak=speak,
                             session_id=session_id, ctx=ctx)


def _execute(
    intents: List[ScriptIntent], speak: Speak, ctx: Dict[str, Any],
) -> PipelineResult:
    executed: List[Dict[str, Any]] = []
    for intent in intents:
        spec = SCRIPT_REGISTRY[intent.type]
        kwargs = {a: intent.args.get(a, "") for a in spec.required_args}
        result = spec.fn(*kwargs.values(), ctx=ctx) if kwargs else spec.fn(ctx=ctx)
        executed.append(result.model_dump())
        if not result.ok:
            speak(f"执行「{result.name}」失败：{result.detail}")
    return PipelineResult(status="executed", message="已执行", executed=executed)


def _join(intents: List[ScriptIntent]) -> str:
    return "、".join(i.raw or i.type.value for i in intents)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/scheduler/test_dispatcher.py -v`
Expected: PASS（6 passed）

- [ ] **Step 5: 运行整包 scheduler 测试**

Run: `python -m pytest tests/scheduler/ -v`
Expected: PASS（全部）

- [ ] **Step 6: 提交**

```bash
git add brain/scheduler/dispatcher.py tests/scheduler/test_dispatcher.py
git commit -m "feat(scheduler): add dispatcher with 3 branches and clarification"
```

---

## Task 6: 接入 run_real.py（替换 task 分支）

**Files:**
- Modify: `brain/integration/run_real.py`

注意：先精确定位待替换区间，再改。task 分支从「Step 2 PocketFlow 规划」一直到该函数把
SkillDAG 通过 HTTP/WS 下发的整段，全部替换为调用 `run_task_pipeline`。chitchat/qa 分支、
`_send_to_talk_server`、classify 保留不动。

- [ ] **Step 1: 定位边界**

Run: `grep -n "create_main_flow\|run_task_pipeline\|Step 2\|_send_to_talk_server\|reject_reason\|return result" brain/integration/run_real.py | head -40`
记录：`create_main_flow()` 调用行、其后到函数 `return result` 之间属于 task 规划+下发的区间。

- [ ] **Step 2: 在文件顶部 import 处新增**

在 `from brain.flows.main_flow import create_main_flow` 一行（约 line 36）替换为：

```python
from brain.scheduler.dispatcher import run_task_pipeline
```

- [ ] **Step 3: 替换 task 分支主体**

把「task intent 落入规划链路」之后、原 `create_main_flow()` + `flow.run()` +
后续 task_dag 检查 + SkillDAG HTTP/WS 下发的整段，替换为：

```python
    # ── task: 意图抽取 → 排序 → 映射固定脚本 ──
    t_plan = time.time()
    session_id = shared["current_instruction"].session_id
    pipe_result = run_task_pipeline(
        cfg.instruction,
        shared.get("ports", {}).get("llm"),
        speak=_send_to_talk_server,
        session_id=session_id,
        ctx={"shared": shared},
    )
    result.plan_elapsed = time.time() - t_plan

    if v:
        print(f"  [scheduler] status={pipe_result.status}")
        for e in pipe_result.executed:
            print(f"    ✓ {e['name']}: {e.get('detail', '')}")
        if pipe_result.unsupported:
            print(f"    ✗ 不支持: "
                  f"{[i.raw or i.type.value for i in pipe_result.unsupported]}")

    result.success = pipe_result.status in ("executed", "awaiting_confirmation")
    result.total_elapsed = time.time() - t_start
    return result
```

> 若 `result` 没有可承载脚本结果的字段，仅设置 `result.success`/`result.total_elapsed`
> 即可；不要新增/改动 `RunResult` 的既有字段语义。若编译期发现引用了已删除的
> `task_dag`/`_viz_*`/SkillDAG 下发辅助函数，一并删除这些 task 专属调用。

- [ ] **Step 4: 语法与导入自检**

Run: `python -c "import ast; ast.parse(open('brain/integration/run_real.py').read()); print('ok')"`
Expected: `ok`

Run: `python -c "import brain.integration.run_real" 2>&1 | tail -5`
Expected: 无 ImportError（如报错指向已删模块，记录待 Task 7 处理；若指向 scheduler 则修正）

- [ ] **Step 5: 提交**

```bash
git add brain/integration/run_real.py
git commit -m "refactor(integration): route task branch through scheduler pipeline"
```

---

## Task 7: 删除废弃 L0–L4 节点/flow，清理悬挂引用

**Files:**
- Delete: `brain/nodes/l0/`, `brain/nodes/l1/`, `brain/nodes/l2/`, `brain/nodes/l3/`, `brain/nodes/l4/`
- Delete: `brain/flows/main_flow.py`, `brain/flows/safety_flow.py`, `brain/flows/replan_flow.py`, `brain/flows/clarification_flow.py`
- Modify: `brain/app/run_sim.py`
- Delete/Modify: 失效测试

- [ ] **Step 1: 删除节点与 flow**

```bash
git rm -r brain/nodes/l0 brain/nodes/l1 brain/nodes/l2 brain/nodes/l3 brain/nodes/l4
git rm brain/flows/main_flow.py brain/flows/safety_flow.py brain/flows/replan_flow.py brain/flows/clarification_flow.py
```

- [ ] **Step 2: 全局 grep 悬挂引用**

Run:
```bash
grep -rn "nodes.l0\|nodes.l1\|nodes.l2\|nodes.l3\|nodes.l4\|main_flow\|safety_flow\|replan_flow\|clarification_flow" --include=*.py brain/ tests/ examples/
```
Expected: 仅剩 `brain/flows/monitor_flow.py`（若它 import 被删 flow 则一并处理）、`run_sim.py`、失效测试。逐一处理下面步骤。

- [ ] **Step 3: 重写 run_sim.py 为最小演示**

将 `brain/app/run_sim.py` 整体替换为：

```python
"""最小演示：直接驱动上层调度 pipeline。"""
import os

from brain.config.env import load_dotenv
from brain.scheduler.dispatcher import run_task_pipeline


def run_basic_scenario():
    load_dotenv()
    llm = None
    try:
        from brain.llm.qwen_client import QwenChatClient
        llm = QwenChatClient.from_env()
    except Exception:
        llm = None

    instruction = os.getenv("SCENARIO_INSTRUCTION", "先去巡检，然后把水杯拿过来")
    print(f"指令: {instruction}")
    result = run_task_pipeline(
        instruction, llm,
        speak=lambda t: print(f"[TTS] {t}"),
        session_id="scenario_001",
    )
    print(f"\n=== 调度结果: {result.status} ===")
    for e in result.executed:
        print(f"  ✓ {e['name']}: {e.get('detail', '')}")
    if result.unsupported:
        print(f"  ✗ 不支持: {[i.raw or i.type.value for i in result.unsupported]}")


if __name__ == "__main__":
    run_basic_scenario()
```

- [ ] **Step 4: 处理失效测试**

```bash
git rm tests/test_l1_nodes.py tests/test_intent_parser.py
```
对 Step 2 grep 中其余仍引用被删模块的测试文件（如 `test_l0_l1_flow_visual.py`、
`test_dag_visual.py` 等）逐个判断：若整文件仅测被删功能 → `git rm`；若部分相关 →
删除相关用例。删除后该 grep 不应再有命中（monitor_flow 除外，见 Step 5）。

- [ ] **Step 5: 处理 monitor_flow（若存在悬挂 import）**

Run: `grep -n "import" brain/flows/monitor_flow.py | grep -E "l0|l1|l2|l3|l4|main_flow|safety_flow|replan_flow|clarification_flow"`
- 若有命中：该 flow 依赖被删节点 → `git rm brain/flows/monitor_flow.py`，并再次执行 Step 2 grep 确认无新悬挂。
- 若无命中：保留不动。

- [ ] **Step 6: 全量导入冒烟**

Run:
```bash
python -c "import brain.integration.run_real; import brain.app.run_sim; import brain.scheduler.dispatcher; print('imports ok')"
```
Expected: `imports ok`

- [ ] **Step 7: 跑全量测试**

Run: `python -m pytest -q 2>&1 | tail -25`
Expected: 无 collection error；scheduler 全绿。其余既有测试若因删除而失败，应已在 Step 4 处理；如仍有失败且确由本次删除引起，按 Step 4 原则清理后重跑。

- [ ] **Step 8: 提交**

```bash
git add -A
git commit -m "refactor: remove L0-L4 nodes/flows, slim run_sim, prune dead tests"
```

---

## Task 8: 端到端冒烟验证

**Files:** 无（仅运行）

- [ ] **Step 1: run_sim 占位脚本路径（无 LLM 也可）**

Run: `SCENARIO_INSTRUCTION="先去巡检，然后把水杯拿过来" python -m brain.app.run_sim 2>&1 | tail -20`
Expected: 打印「🚓 自动巡检」「🦾 自动抓取『水杯』」，状态 `executed`。

- [ ] **Step 2: 全不支持路径**

Run: `SCENARIO_INSTRUCTION="把灯打开" python -m brain.app.run_sim 2>&1 | tail -10`
Expected: `[TTS] 抱歉，这些动作我暂时无法完成：…`，状态 `unsupported_all`。

- [ ] **Step 3: 混合二次沟通路径**

Run: `SCENARIO_INSTRUCTION="先巡检，再把灯打开" python -m brain.app.run_sim 2>&1 | tail -10`
Expected: `[TTS] 我可以为你做：…；但这些暂时做不了：…。需要我先完成可执行的部分吗？`，状态 `awaiting_confirmation`。

- [ ] **Step 4: 最终全量测试**

Run: `python -m pytest tests/scheduler/ -v && python -m pytest -q 2>&1 | tail -15`
Expected: scheduler 全绿；整体无 collection error。

- [ ] **Step 5: 提交（如有冒烟期间的微调）**

```bash
git add -A && git commit -m "test: end-to-end smoke for scheduler pipeline" || echo "nothing to commit"
```

---

## Self-Review 记录

- **Spec 覆盖**：意图抽取(Task2)/排序(Task3)/映射脚本(Task4)/三分支+二次沟通(Task5)/
  保留三分类仅替换 task 分支(Task6)/删除 L0–L4(Task7)/占位脚本+预留钩子(Task4)/
  优先级表+稳定排序(Task3) — 均有对应任务。
- **占位符**：无 TBD/TODO 式空步骤（脚本内 `# TODO: 真实下发` 为设计要求的预留钩子，非计划缺口）。
- **类型一致性**：`ScriptIntentType`/`ScriptIntent.args["object"]`/`ScriptSpec.required_args`/
  `ScriptResult(ok,name,detail)`/`PipelineResult(status,executed,unsupported,message)`/
  `run_task_pipeline(instruction, llm, *, speak, session_id, ctx)`/`_PENDING` 跨任务一致。
