# tests/utils/integration_visual_helper.py
"""
Integration 模块可视化辅助工具
==============================
提供丰富的可视化输出, 让测试结果一目了然。

核心组件:
  - StepPrinter: 分步骤打印, 自动编号
  - BoxPrinter: 带边框的信息块
  - TablePrinter: 简易表格
  - ProgressBar: 进度条
  - 各种领域专用可视化函数
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple
from tests.utils.visual_test_helper import Colors


# ═══════════════════════════════════════════════════════════════════════════
# 基础打印工具
# ═══════════════════════════════════════════════════════════════════════════

class StepPrinter:
    """分步骤打印器, 自动编号 + 分隔线"""

    def __init__(self, total_steps: int = 0):
        self._step = 0
        self._total = total_steps

    def step(self, title: str, subtitle: str = ""):
        """打印步骤标题"""
        self._step += 1
        counter = f"[{self._step}/{self._total}]" if self._total else f"[{self._step}]"
        print(f"\n{'━' * 70}")
        print(f"  {Colors.BOLD}{counter} {title}{Colors.END}")
        if subtitle:
            print(f"  {Colors.GRAY}{subtitle}{Colors.END}")
        print(f"{'━' * 70}")

    def sub(self, label: str, value: Any = None):
        """打印子项 (缩进)"""
        if value is not None:
            print(f"    {Colors.CYAN}{label}{Colors.END}: {value}")
        else:
            print(f"    {label}")


def box(title: str, lines: List[str], color: str = Colors.BLUE):
    """打印带边框的信息块"""
    width = max(len(title) + 4, max((len(l) for l in lines), default=20) + 4, 50)
    print(f"\n  {color}┌{'─' * width}┐{Colors.END}")
    print(f"  {color}│{Colors.END} {Colors.BOLD}{title}{Colors.END}{' ' * (width - len(title) - 1)}{color}│{Colors.END}")
    print(f"  {color}├{'─' * width}┤{Colors.END}")
    for line in lines:
        padding = width - len(line) - 1
        print(f"  {color}│{Colors.END} {line}{' ' * max(padding, 0)}{color}│{Colors.END}")
    print(f"  {color}└{'─' * width}┘{Colors.END}")


def progress_bar(progress: float, width: int = 25) -> str:
    """生成进度条字符串"""
    filled = int(progress * width)
    bar = "█" * filled + "░" * (width - filled)
    color = Colors.GREEN if progress >= 1.0 else Colors.YELLOW if progress >= 0.3 else Colors.RED
    return f"{color}[{bar}]{Colors.END} {progress:.0%}"


def kv(label: str, value: Any, indent: int = 4):
    """打印 key: value 对"""
    prefix = " " * indent
    print(f"{prefix}{Colors.CYAN}{label}{Colors.END}: {value}")


def ok(msg: str, indent: int = 4):
    """打印成功项"""
    print(f"{' ' * indent}{Colors.GREEN}✓{Colors.END} {msg}")


def fail(msg: str, indent: int = 4):
    """打印失败项"""
    print(f"{' ' * indent}{Colors.RED}✗{Colors.END} {msg}")


def warn(msg: str, indent: int = 4):
    """打印警告项"""
    print(f"{' ' * indent}{Colors.YELLOW}●{Colors.END} {msg}")


def section(title: str):
    """打印小节标题"""
    print(f"\n  {Colors.BOLD}▸ {title}{Colors.END}")
    print(f"  {'─' * 50}")


# ═══════════════════════════════════════════════════════════════════════════
# 领域专用可视化
# ═══════════════════════════════════════════════════════════════════════════

def viz_pipeline_diagram():
    """打印完整的两阶段数据变换链路图"""
    print(f"""
  {Colors.CYAN}自然语言: "把杯子拿给张三，然后关灯"{Colors.END}
      │
      ▼
  ┌─────────────────────────────────────────────────────────────────┐
  │ {Colors.BLUE}阶段一: PocketFlow 规划链路{Colors.END}                                    │
  │                                                                 │
  │  L0   TaskDAGParser ──── LLM 解析指令为 TaskDAG                  │
  │         ▼                                                       │
  │  L0   ResourceConflictDetector ──── 资源冲突检测                  │
  │         ▼                                                       │
  │  L0.5 WorldContextInjector ──── RAG + 感知融合                   │
  │         ▼                                                       │
  │  L1   EntityLinker ──── 实体链接到世界模型                        │
  │         ▼                                                       │
  │  L1   IntentRefiner ──── 意图精炼                                │
  │         ▼                                                       │
  │  L1   SkillDAGBuilder ──── 模板匹配生成 SkillDAG                  │
  │         ▼                                                       │
  │  L1   SkillParamBinder ──── 占位符 → 实际参数                     │
  │         ▼                                                       │
  │  L2   ConflictAnalyzer + SafetyValidator ──── 冲突 + 安全验证     │
  │                                                                 │
  │  {Colors.GREEN}产出: TaskDAG (每个 TaskNode 带完整参数的 SkillDAG){Colors.END}          │
  └──────────────────────────┬──────────────────────────────────────┘
                             │
            ┌────────────────┴────────────────┐
            ▼                                 ▼
     ┌── dry-run ──┐              ┌── 正常模式 ──────────────────┐
     │ JSON 落盘    │              │ {Colors.BLUE}阶段二: HTTP 顺序下发{Colors.END}       │
     │ 流程结束     │              │                              │
     └─────────────┘              │ for T in TaskDAG.nodes:      │
                                  │   1. build_task_dispatch(T)  │
                                  │   2. POST /api/dispatch      │
                                  │   3. poll GET /api/status    │
                                  │   4. completed → next T      │
                                  │                              │
                                  │ 全部完成 → List[ExecResult]  │
                                  └──────────────────────────────┘
    """)


def viz_task_dag(task_dag, indent: int = 4):
    """可视化 TaskDAG 结构"""
    prefix = " " * indent
    print(f"{prefix}{Colors.BOLD}TaskDAG{Colors.END}  raw_input=\"{task_dag.raw_input}\"")
    print(f"{prefix}{'─' * 55}")
    for tid, tnode in task_dag.nodes.items():
        deps = f" ← [{', '.join(tnode.dependencies)}]" if tnode.dependencies else ""
        print(f"{prefix}  [{Colors.YELLOW}{tid}{Colors.END}] "
              f"{tnode.task_type.value:18s} "
              f"verb=\"{tnode.verb}\"  "
              f"objects={tnode.objects}  "
              f"conf={tnode.confidence}{deps}")

    # 依赖关系图
    dep_nodes = [(tid, tn.dependencies) for tid, tn in task_dag.nodes.items() if tn.dependencies]
    if dep_nodes:
        print(f"\n{prefix}{Colors.BOLD}依赖关系:{Colors.END}")
        for tid, deps in dep_nodes:
            for d in deps:
                print(f"{prefix}  {d} ──→ {tid}")


def viz_skill_dag(skill_dag, title: str = "", indent: int = 4):
    """可视化 SkillDAG 内部 DAG 结构: 拓扑层级 + 依赖关系 + 参数"""
    prefix = " " * indent
    label = title or f"SkillDAG (task_id={skill_dag.task_id})"
    print(f"\n{prefix}{Colors.BOLD}{label}{Colors.END}")
    print(f"{prefix}{'─' * 55}")
    kv("template", skill_dag.template_used, indent)
    kv("confidence", skill_dag.confidence, indent)
    kv("nodes", len(skill_dag.nodes), indent)
    kv("edges", len(skill_dag.edges), indent)

    # 拓扑层级
    levels = skill_dag._topological_levels()
    print(f"\n{prefix}{Colors.CYAN}拓扑层级:{Colors.END}")
    for lvl_idx, lvl_nodes in enumerate(levels):
        nodes_str = "  ".join(
            f"[{sid}] {Colors.YELLOW}{skill_dag.nodes[sid].skill_type.value}{Colors.END}"
            for sid in lvl_nodes
        )
        print(f"{prefix}  L{lvl_idx}: {nodes_str}")

    # 节点详情表
    print(f"\n{prefix}{Colors.CYAN}节点详情:{Colors.END}")
    for sid, node in skill_dag.nodes.items():
        params_str = json.dumps(node.params, ensure_ascii=False) if node.params else "{}"
        deps_arrow = ""
        if node.dependencies:
            deps_arrow = f"  {Colors.GRAY}← [{', '.join(node.dependencies)}]{Colors.END}"
        print(f"{prefix}  {Colors.GREEN}[{sid}]{Colors.END} "
              f"{node.skill_type.value:18s} "
              f"params={params_str}{deps_arrow}")

    # 边列表
    if skill_dag.edges:
        edges_str = "  ".join(f"({f}→{t})" for f, t in skill_dag.edges)
        print(f"\n{prefix}{Colors.CYAN}edges:{Colors.END} {edges_str}")


def viz_task_dispatch(dispatch_data: dict, title: str = "", indent: int = 4):
    """可视化 RosTaskDispatch JSON 详细内容 (精简格式)"""
    prefix = " " * indent
    label = title or "RosTaskDispatch"
    print(f"\n{prefix}{Colors.BOLD}{label}{Colors.END}")
    print(f"{prefix}{'─' * 55}")
    kv("ID", dispatch_data.get("ID"), indent)

    skills = dispatch_data.get("skills", [])
    print(f"\n{prefix}{Colors.CYAN}skills ({len(skills)} step):{Colors.END}")
    for i, s in enumerate(skills, 1):
        print(f"{prefix}  [{i}] {Colors.YELLOW}skill_id={s['skill_id']}{Colors.END}"
              f"  params={s.get('params', {})}")


def viz_execution_results(results, indent: int = 4):
    """可视化 ExecutionResult 列表"""
    prefix = " " * indent
    print(f"\n{prefix}{Colors.BOLD}执行结果:{Colors.END}")
    print(f"{prefix}{'─' * 55}")
    for r in results:
        status = r.feedback.status if r.feedback else "N/A"
        if status == "completed":
            icon, color = "✓", Colors.GREEN
        elif r.aborted:
            icon, color = "✗", Colors.RED
        else:
            icon, color = "●", Colors.YELLOW

        extra = ""
        if r.aborted:
            extra = f"  {Colors.RED}(aborted: {r.send.error}){Colors.END}"
        elif r.feedback and r.feedback.error:
            extra = f"  {Colors.RED}(error: {r.feedback.error}){Colors.END}"

        print(f"{prefix}  {color}{icon}{Colors.END} [{r.task_id}] "
              f"send={'OK' if r.send.success else 'FAIL'}  "
              f"status={status}{extra}")


def viz_feedback_timeline(feedbacks, indent: int = 4):
    """可视化 Feedback 回调时间线"""
    prefix = " " * indent
    print(f"\n{prefix}{Colors.BOLD}Feedback 时间线 ({len(feedbacks)} 条):{Colors.END}")
    print(f"{prefix}{'─' * 55}")
    for i, fb in enumerate(feedbacks):
        if fb.status == "completed":
            icon, color = "✓", Colors.GREEN
        elif fb.status == "running":
            icon, color = "●", Colors.YELLOW
        else:
            icon, color = "✗", Colors.RED
        step_info = f"  step={fb.current_step}" if fb.current_step else ""
        bar = progress_bar(fb.progress, width=15)
        print(f"{prefix}  {i+1:2d}. {color}{icon}{Colors.END} [{fb.task_id}] "
              f"{fb.status:10s} {bar}{step_info}")


def viz_server_dispatches(dispatches: list, indent: int = 4):
    """可视化 Server 收到的 Dispatch 序列"""
    prefix = " " * indent
    print(f"\n{prefix}{Colors.BOLD}Server 收到的 Dispatch ({len(dispatches)} 个):{Colors.END}")
    print(f"{prefix}{'─' * 55}")
    for i, d in enumerate(dispatches):
        print(f"{prefix}  #{i+1}  task_id={d['task_id']}  "
              f"task_type={d.get('task_type')}  "
              f"skills={len(d.get('skills', []))}步  "
              f"order={' → '.join(d.get('execution_order', []))}")


def viz_poll_step(poll_count: int, task_id: str, status: str, progress: float,
                  step: str = "", indent: int = 4):
    """可视化单次 Poll 结果"""
    prefix = " " * indent
    if status == "completed":
        icon, color = "✓", Colors.GREEN
    elif status == "running":
        icon, color = "●", Colors.YELLOW
    else:
        icon, color = "✗", Colors.RED
    bar = progress_bar(progress, width=20)
    step_str = f"  step={step}" if step else ""
    print(f"{prefix}  Poll #{poll_count}: {color}{icon} {status}{Colors.END}"
          f"  {bar}{step_str}")


def viz_http_request(method: str, url: str, headers: dict = None,
                     body: Any = None, indent: int = 4):
    """可视化 HTTP 请求详情"""
    prefix = " " * indent
    print(f"\n{prefix}{Colors.BOLD}{Colors.BLUE}→ {method} {url}{Colors.END}")
    if headers:
        print(f"{prefix}  {Colors.CYAN}Headers:{Colors.END}")
        for k, v in headers.items():
            print(f"{prefix}    {k}: {v}")
    if body is not None:
        body_str = json.dumps(body, ensure_ascii=False, indent=2) if isinstance(body, dict) else str(body)
        print(f"{prefix}  {Colors.CYAN}Body:{Colors.END}")
        for line in body_str.split("\n"):
            print(f"{prefix}    {line}")


def viz_http_response(status_code: int, body: Any = None, indent: int = 4):
    """可视化 HTTP 响应详情"""
    prefix = " " * indent
    color = Colors.GREEN if 200 <= status_code < 300 else Colors.RED
    print(f"{prefix}{Colors.BOLD}{color}← HTTP {status_code}{Colors.END}")
    if body is not None:
        body_str = json.dumps(body, ensure_ascii=False, indent=2) if isinstance(body, dict) else str(body)
        print(f"{prefix}  {Colors.CYAN}Body:{Colors.END}")
        for line in body_str.split("\n"):
            print(f"{prefix}    {line}")
