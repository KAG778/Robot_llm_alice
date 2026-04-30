"""run_real.py — Brain 端到端运行入口

两阶段执行:
  阶段一: PocketFlow 规划链路 (L0→L0.5→L1→L2→L3), 产出 TaskDAG
  阶段二: HttpDispatchClient 顺序下发 SkillDAG 给机器人

公开接口:
  RunConfig       — 运行配置数据类
  PipelineResult  — 运行结果数据类
  run_pipeline()  — 核心入口, 接收 RunConfig 返回 PipelineResult

用法 (代码调用):
    from brain.integration.run_real import RunConfig, run_pipeline

    cfg = RunConfig(instruction="把杯子拿给张三，然后关灯")
    result = run_pipeline(cfg)

用法 (命令行):
    python -m brain.integration.run_real -i "把杯子拿给张三" --dry-run
    python -m brain.integration.run_real -i "把杯子拿给张三" -u http://192.168.1.100:8080

    # VPN 环境下自动绕过直连阿里云 (需要 sudo):
    sudo -E python -m brain.integration.run_real -i "把杯子拿给张三" --bypass-vpn --dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import time
import queue as _queue_mod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from brain.config.env import load_dotenv
from brain.flows.main_flow import create_main_flow
from brain.store.shared_store import SharedStore
from brain.schemas.instruction import Instruction, InstructionType
from brain.schemas.state import BrainState, BrainStatus
from brain.schemas.task_dag import TaskDAG
from brain.knowledge.rag_stub import create_default_stub_rags
from brain.observability.event_log import InMemoryEventLog
from brain.interfaces.ros2_comm import (
    BrainHttpServer,
    HttpDispatchClient,
    ExecutionResult,
    dispatch_from_task_dag,
    build_ros_dispatch,
    RosTaskDispatch,
)
from brain.integration.ros2_comm_port import Ros2CommControllerPort
from brain.nodes.l3.task_replanner import TaskReplannerNode
from brain.nodes.l3.llm_task_replanner import LLMTaskReplannerNode
from brain.llm.qwen_client import QwenChatClient
from brain.integration.replan_helpers import (
    get_skills_from_index,
    build_partial_dispatch,
    apply_param_modifications,
    get_skill_index_by_name,
)
from brain.schemas.replan_decision import ReplanDecision
from brain.conversation.buffer import ConversationBuffer


# ═══════════════════════════════════════════════════════════════════════════════
# 第零部分: VPN 绕过 — 阿里云 DashScope 直连
# ═══════════════════════════════════════════════════════════════════════════════

# 阿里云 DashScope API 的已知 IP 地址
# 当 VPN 活跃时, 所有流量走 VPN 隧道, 导致无法访问阿里云
# 通过添加 ip route 规则, 让这些 IP 走物理网关直连
_ALIYUN_IPS = [
    "8.152.159.24",
    "39.96.198.249",
    "8.140.217.18",
    "39.96.213.166",
]

# 运行时记录已添加的路由, 用于退出时清理
_added_routes: list[str] = []

# ── 全局对话缓冲区 (跨请求保持多轮上下文) ────────────────────────────
_CONV_BUFFER: Optional[ConversationBuffer] = None


_MCP_POOL = None


def _get_mcp_pool():
    global _MCP_POOL
    if _MCP_POOL is None:
        try:
            from brain.mcp.connection_pool import McpConnectionPool
            _MCP_POOL = McpConnectionPool()
            _MCP_POOL.start()
            print("  [mcp] Connection pool started")
        except Exception as e:
            print(f"  [mcp] Pool init failed (no tools available): {e}")
    return _MCP_POOL


def _get_conv_buffer() -> ConversationBuffer:
    global _CONV_BUFFER
    if _CONV_BUFFER is None:
        _CONV_BUFFER = ConversationBuffer()
    return _CONV_BUFFER


def _clean_for_tts(text: str) -> str:
    """Strip Markdown formatting from LLM output before sending to TTS."""
    import re
    # <think>...</think> blocks (qwen3 reasoning traces)
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    # Headings: ## Title → Title
    text = re.sub(r"^\s*#{1,6}\s*", "", text, flags=re.MULTILINE)
    # Bold/italic: **text** / *text* / __text__ / _text_
    text = re.sub(r"\*{1,2}([^*]+)\*{1,2}", r"\1", text)
    text = re.sub(r"_{1,2}([^_]+)_{1,2}", r"\1", text)
    # Inline code: `text`
    text = re.sub(r"`([^`]*)`", r"\1", text)
    # Code blocks: ```...```
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    # Links: [text](url) → text
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    # Bare URLs
    text = re.sub(r"https?://\S+", "", text)
    # List markers: - item / * item / 1. item → join as sentences
    text = re.sub(r"^\s*[-*]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\d+\.\s+", "", text, flags=re.MULTILINE)
    # Collapse whitespace and newlines into single spaces
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _send_to_talk_server(text: str) -> None:
    """Send text to talk_server via WebSocket (fire-and-forget)."""
    import asyncio
    import websockets

    talk_ws_url = os.getenv("TALK_WS_URL", "ws://127.0.0.1:9090")

    async def _send():
        try:
            async with websockets.connect(talk_ws_url) as ws:
                await ws.send(json.dumps({"text": text}, ensure_ascii=False))
        except Exception as e:
            print(f"  [conv] talk_server send failed: {e}")

    try:
        asyncio.run(_send())
    except RuntimeError:
        # asyncio loop already running (shouldn't happen in server context)
        pass


def _detect_physical_gateway() -> tuple[str, str] | None:
    """检测非 VPN 的物理网关和网卡接口

    通过 `ip route show` 查找不经过 tun 设备的默认路由。

    Returns:
        (gateway_ip, interface_name) 或 None (无法检测)
    """
    import subprocess
    try:
        out = subprocess.check_output(
            ["ip", "route", "show"], text=True, timeout=5
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        return None

    for line in out.splitlines():
        # 跳过 VPN 隧道路由 (tun0, tun1 等)
        if "tun" in line:
            continue
        if line.startswith("default"):
            parts = line.split()
            try:
                via_idx = parts.index("via")
                dev_idx = parts.index("dev")
                gateway = parts[via_idx + 1]
                iface = parts[dev_idx + 1]
                return gateway, iface
            except (ValueError, IndexError):
                continue
    return None


def _add_vpn_bypass_routes() -> bool:
    """添加阿里云 IP 的直连路由规则 (需要 root 权限)

    为 _ALIYUN_IPS 中的每个 IP 添加 /32 路由, 走物理网关而非 VPN 隧道。
    已存在的路由会跳过。

    Returns:
        True 表示至少添加了一条路由, False 表示无需添加或失败
    """
    import subprocess

    gw = _detect_physical_gateway()
    if gw is None:
        print(f"    {_C.Y}●{_C.END} 未检测到非 VPN 物理网关, 跳过路由配置")
        return False

    gateway, iface = gw
    print(f"    {_C.C}物理网关:{_C.END} {gateway}  接口: {iface}")

    added = False
    for ip in _ALIYUN_IPS:
        # 检查路由是否已存在
        try:
            existing = subprocess.check_output(
                ["ip", "route", "show", f"{ip}/32"], text=True, timeout=3
            ).strip()
            if existing:
                continue
        except subprocess.SubprocessError:
            pass

        # 添加路由
        try:
            subprocess.check_call(
                ["ip", "route", "add", f"{ip}/32", "via", gateway, "dev", iface],
                timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            _added_routes.append(ip)
            print(f"    {_C.G}+{_C.END} {ip}/32 → {gateway} ({iface})")
            added = True
        except subprocess.CalledProcessError:
            print(f"    {_C.R}✗{_C.END} {ip} 路由添加失败 (需要 sudo?)")
        except subprocess.SubprocessError:
            pass

    return added


def _remove_vpn_bypass_routes():
    """移除之前添加的阿里云直连路由规则"""
    import subprocess
    for ip in _added_routes:
        try:
            subprocess.check_call(
                ["ip", "route", "del", f"{ip}/32"],
                timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except subprocess.SubprocessError:
            pass
    _added_routes.clear()


def _test_dashscope_connectivity() -> bool:
    """测试阿里云 DashScope API 连通性

    Returns:
        True 表示连接正常
    """
    import urllib.request
    try:
        no_proxy = urllib.request.ProxyHandler({})
        opener = urllib.request.build_opener(no_proxy)
        opener.open("https://dashscope.aliyuncs.com", timeout=5)
        return True
    except Exception:
        return False


def setup_vpn_bypass(verbose: bool = True) -> bool:
    """设置 VPN 绕过 (公开接口, 供外部调用)

    检测 VPN 环境, 添加阿里云直连路由, 注册退出清理。

    Args:
        verbose: 是否打印过程信息

    Returns:
        True 表示设置成功或无需设置
    """
    import atexit

    if verbose:
        print(f"\n    {_C.C}VPN 绕过配置:{_C.END}")
        print(f"    {'─' * 55}")

    # 先测试连通性, 如果已经能连就不需要添加路由
    if _test_dashscope_connectivity():
        if verbose:
            print(f"    {_C.G}✓{_C.END} DashScope 已可达, 无需添加路由")
        return True

    if verbose:
        print(f"    {_C.Y}●{_C.END} DashScope 不可达, 尝试添加直连路由...")

    added = _add_vpn_bypass_routes()

    if added:
        # 注册退出时清理路由
        atexit.register(_remove_vpn_bypass_routes)

        # 再次测试
        if _test_dashscope_connectivity():
            if verbose:
                print(f"    {_C.G}✓{_C.END} 路由添加成功, DashScope 已可达")
            return True
        else:
            if verbose:
                print(f"    {_C.R}✗{_C.END} 路由已添加但 DashScope 仍不可达")
            return False
    else:
        if verbose:
            print(f"    {_C.R}✗{_C.END} 无法添加路由, LLM 调用可能超时")
            print(f"    {_C.DIM}提示: 使用 sudo 运行, 或通过 scripts/run_real.sh{_C.END}")
        return False


# ═══════════════════════════════════════════════════════════════════════════════
# 第一部分: 公开数据类 — 配置 & 结果
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class RunConfig:
    """端到端运行配置

    所有可配置项集中在此, 外部调用只需构造此对象即可。

    Attributes:
        instruction:    自然语言指令文本 (必填)
        instruction_type: 指令类型, "text" 或 "voice"
        robot_url:      机器人 HTTP 地址, None 时从环境变量 ROBOT_URL 读取
        dry_run:        True 时仅规划 + JSON 落盘, 不进行 HTTP 下发
        output_dir:     JSON 文件输出目录
        poll_interval:  HTTP 轮询间隔 (秒)
        poll_timeout:   单个任务最大等待时间 (秒), 0 表示无限等待
        session_id:     会话 ID, None 时自动生成
        verbose:        是否打印可视化输出
        on_feedback:    可选回调, 每次收到机器人反馈时调用
    """
    # ── 必填 ──
    instruction: str = ""

    # ── 指令元信息 ──
    instruction_type: str = "text"       # "text" | "voice"
    session_id: Optional[str] = None     # 会话 ID, None 自动生成

    # ── 下发配置 ──
    robot_url: Optional[str] = None      # 机器人 HTTP 地址
    dry_run: bool = False                # 仅规划, 不下发

    # ── 输出 ──
    output_dir: str = "output/integration"

    # ── 轮询 ──
    poll_interval: float = 2.0           # 轮询间隔 (秒)
    poll_timeout: float = 300.0          # 轮询超时 (秒)

    # ── 运行时选项 ──
    verbose: bool = True                 # 是否打印可视化
    bypass_vpn: bool = False             # 是否自动绕过 VPN 直连阿里云
    use_llm_replanner: bool = True       # 是否使用LLM进行智能重规划
    on_feedback: Optional[Callable] = None  # 反馈回调


@dataclass
class PipelineResult:
    """端到端运行结果

    Attributes:
        success:        整体是否成功
        task_dag:       规划产出的 TaskDAG (始终存在, 除非规划失败)
        json_files:     落盘的 JSON 文件路径列表
        exec_results:   HTTP 下发的执行结果列表 (dry_run 时为空)
        plan_elapsed:   规划阶段耗时 (秒)
        dispatch_elapsed: 下发阶段耗时 (秒), dry_run 时为 0
        total_elapsed:  总耗时 (秒)
        error:          错误信息, 成功时为 None
    """
    success: bool = False
    task_dag: Optional[TaskDAG] = None
    json_files: List[str] = field(default_factory=list)
    exec_results: List[ExecutionResult] = field(default_factory=list)
    plan_elapsed: float = 0.0
    dispatch_elapsed: float = 0.0
    total_elapsed: float = 0.0
    error: Optional[str] = None


# ═══════════════════════════════════════════════════════════════════════════════
# 第二部分: 内部可视化工具 (ANSI 终端彩色输出)
# ═══════════════════════════════════════════════════════════════════════════════

class _C:
    """ANSI 转义色, 用于终端彩色输出"""
    R = "\033[91m"    # 红色 — 错误
    G = "\033[92m"    # 绿色 — 成功
    Y = "\033[93m"    # 黄色 — 警告
    B = "\033[94m"    # 蓝色 — 标题/边框
    C = "\033[96m"    # 青色 — 键名/标签
    M = "\033[95m"    # 品红 — 备用
    BOLD = "\033[1m"  # 粗体
    DIM = "\033[2m"   # 暗淡
    END = "\033[0m"   # 重置


def _banner(title: str, width: int = 66):
    """打印大标题横幅"""
    print(f"\n{_C.B}{'═' * width}{_C.END}")
    print(f"{_C.BOLD}{_C.B}  {title}{_C.END}")
    print(f"{_C.B}{'═' * width}{_C.END}")


def _step(num: int, total: int, title: str, desc: str = ""):
    """打印步骤标题, 如 [2/5] PocketFlow 规划链路"""
    tag = f"{_C.BOLD}[{num}/{total}]{_C.END}"
    d = f"  {_C.DIM}{desc}{_C.END}" if desc else ""
    print(f"\n{tag} {_C.C}{title}{_C.END}{d}")
    print(f"{'─' * 60}")


def _kv(k: str, v: Any, indent: int = 4):
    """打印 key: value 对"""
    print(f"{' ' * indent}{_C.C}{k}{_C.END}: {v}")


def _ok(msg: str, indent: int = 4):
    """打印成功消息 (绿色 ✓)"""
    print(f"{' ' * indent}{_C.G}✓{_C.END} {msg}")


def _fail(msg: str, indent: int = 4):
    """打印失败消息 (红色 ✗)"""
    print(f"{' ' * indent}{_C.R}✗{_C.END} {msg}")


def _warn(msg: str, indent: int = 4):
    """打印警告消息 (黄色 ●)"""
    print(f"{' ' * indent}{_C.Y}●{_C.END} {msg}")


def _info(msg: str, indent: int = 4):
    """打印信息消息 (蓝色 ℹ)"""
    print(f"{' ' * indent}{_C.B}ℹ{_C.END} {msg}")


def _box(title: str, lines: List[str], color: str = _C.B):
    """打印带边框的信息盒子"""
    w = max(len(title) + 4, max((len(l) for l in lines), default=20) + 4, 56)
    print(f"\n  {color}┌{'─' * w}┐{_C.END}")
    print(f"  {color}│{_C.END} {_C.BOLD}{title}{_C.END}"
          f"{' ' * (w - len(title) - 1)}{color}│{_C.END}")
    print(f"  {color}├{'─' * w}┤{_C.END}")
    for line in lines:
        pad = w - len(line) - 1
        print(f"  {color}│{_C.END} {line}{' ' * max(pad, 0)}{color}│{_C.END}")
    print(f"  {color}└{'─' * w}┘{_C.END}")


def _progress(p: float, width: int = 25) -> str:
    """生成进度条字符串, 如 [████████░░░░] 70%"""
    filled = int(p * width)
    bar = "█" * filled + "░" * (width - filled)
    c = _C.G if p >= 1.0 else _C.Y if p >= 0.3 else _C.R
    return f"{c}[{bar}]{_C.END} {p:.0%}"


def _viz_pipeline():
    """打印完整链路架构图 (两阶段)"""
    print(f"""
  {_C.C}自然语言指令{_C.END}
      │
      ▼
  ┌─────────────────────────────────────────────────────────────┐
  │ {_C.B}阶段一: PocketFlow 规划链路{_C.END}                                  │
  │                                                             │
  │  L0   TaskDAGParser ──── LLM 解析指令为 TaskDAG              │
  │         ▼                                                   │
  │  L0.5 WorldContextInjector ──── RAG + 感知融合               │
  │         ▼                                                   │
  │  L1   EntityLinker → IntentRefiner → SkillDAGBuilder         │
  │         ▼                                                   │
  │  L1   SkillParamBinder ──── 占位符 → 实际参数                 │
  │         ▼                                                   │
  │  L2   ConflictAnalyzer + SafetyValidator                     │
  │         ▼                                                   │
  │  L3   SupervisorFSM → Executor → FeedbackHandler             │
  │                                                             │
  │  {_C.G}产出: TaskDAG (每个 TaskNode 带完整参数的 SkillDAG){_C.END}        │
  └──────────────────────────┬──────────────────────────────────┘
                             │
            ┌────────────────┴────────────────┐
            ▼                                 ▼
     ┌── dry-run ──┐              ┌── 正常模式 ──────────────────┐
     │ JSON 落盘    │              │ {_C.B}阶段二: HTTP 顺序下发{_C.END}       │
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


def _viz_task_dag(task_dag: TaskDAG):
    """可视化 TaskDAG 结构

    展示每个 TaskNode 的类型、动词、对象、置信度、是否已绑定 SkillDAG,
    以及节点间的依赖关系。
    """
    print(f"\n    {_C.BOLD}TaskDAG{_C.END}  "
          f"raw_input=\"{task_dag.raw_input}\"  "
          f"nodes={len(task_dag.nodes)}")
    print(f"    {'─' * 55}")

    for tid, tn in task_dag.nodes.items():
        deps = f" ← [{', '.join(tn.dependencies)}]" if tn.dependencies else ""
        has_sdag = "✓" if tn.skill_dag else "✗"
        print(f"    [{_C.Y}{tid}{_C.END}] "
              f"{tn.task_type.value:18s} "
              f"verb=\"{tn.verb}\"  "
              f"objects={tn.objects}  "
              f"conf={tn.confidence}  "
              f"SkillDAG={has_sdag}{deps}")

    # 打印依赖关系箭头
    dep_nodes = [(tid, tn.dependencies)
                 for tid, tn in task_dag.nodes.items() if tn.dependencies]
    if dep_nodes:
        print(f"\n    {_C.BOLD}依赖关系:{_C.END}")
        for tid, deps in dep_nodes:
            for d in deps:
                print(f"      {d} ──→ {tid}")


def _viz_skill_dag(skill_dag, title: str = ""):
    """可视化 SkillDAG 结构

    展示模板名、置信度、拓扑层级、每个 SkillNode 的类型和参数。
    """
    label = title or f"SkillDAG (task_id={skill_dag.task_id})"
    print(f"\n    {_C.BOLD}{label}{_C.END}")
    print(f"    {'─' * 55}")
    _kv("template", skill_dag.template_used)
    _kv("confidence", skill_dag.confidence)
    _kv("nodes", len(skill_dag.nodes))
    _kv("edges", len(skill_dag.edges))

    # 按拓扑层级分组展示
    levels = skill_dag._topological_levels()
    print(f"\n    {_C.C}拓扑层级:{_C.END}")
    for i, lvl in enumerate(levels):
        nodes_str = "  ".join(
            f"[{sid}] {_C.Y}{skill_dag.nodes[sid].skill_type.value}{_C.END}"
            for sid in lvl
        )
        print(f"      L{i}: {nodes_str}")

    # 每个节点的详细参数
    print(f"\n    {_C.C}节点详情:{_C.END}")
    for sid, node in skill_dag.nodes.items():
        ps = json.dumps(node.params, ensure_ascii=False) if node.params else "{}"
        dep_arrow = ""
        if node.dependencies:
            dep_arrow = f"  {_C.DIM}← [{', '.join(node.dependencies)}]{_C.END}"
        print(f"      {_C.G}[{sid}]{_C.END} "
              f"{node.skill_type.value:18s} "
              f"params={ps}{dep_arrow}")

    # 边列表
    if skill_dag.edges:
        edges_str = "  ".join(f"({f}→{t})" for f, t in skill_dag.edges)
        print(f"\n    {_C.C}edges:{_C.END} {edges_str}")


def _viz_dispatch(dispatch_data: dict, title: str = ""):
    """可视化 RosTaskDispatch JSON 内容 (精简格式)"""
    label = title or "RosTaskDispatch"
    print(f"\n    {_C.BOLD}{label}{_C.END}")
    print(f"    {'─' * 55}")
    _kv("ID", dispatch_data.get("ID"))

    skills = dispatch_data.get("skills", [])
    print(f"\n    {_C.C}skills ({len(skills)} step):{_C.END}")
    for i, s in enumerate(skills, 1):
        print(f"      [{i}] {_C.Y}skill_id={s['skill_id']}{_C.END}"
              f"  params={s.get('params', {})}")


def _viz_results(results: List[ExecutionResult]):
    """可视化所有任务的执行结果 (成功/失败/中断)"""
    print(f"\n    {_C.BOLD}执行结果:{_C.END}")
    print(f"    {'─' * 55}")
    for r in results:
        ok = r.feedback and r.feedback.code == 1
        if ok:
            icon, color, label = "✓", _C.G, "completed"
        elif r.aborted:
            icon, color, label = "✗", _C.R, "aborted"
        else:
            icon, color, label = "●", _C.Y, "failed"

        extra = ""
        if r.aborted:
            extra = f"  {_C.R}(aborted: {r.send_result.error}){_C.END}"
        elif r.feedback and r.feedback.vlm_summary:
            extra = f"  {_C.R}(error: {r.feedback.vlm_summary}){_C.END}"

        print(f"    {color}{icon}{_C.END} [{r.task_id}] "
              f"send={'OK' if r.send_result.success else 'FAIL'}  "
              f"status={label}{extra}")


def _viz_feedback(fb):
    """可视化单条实时反馈 (轮询回调时调用)"""
    if fb.code == 1:
        icon, color, label = "✓", _C.G, "completed"
    else:
        icon, color, label = "✗", _C.R, "failed"
    extra = f"  severity={fb.severity}" if fb.severity else ""
    extra += f"  skill={fb.failed_skill}" if fb.failed_skill else ""
    print(f"      {color}{icon}{_C.END} [{fb.task_id}] "
          f"{label:10s}{extra}")


def _viz_summary(results: List[ExecutionResult], elapsed: float):
    """打印最终执行汇总 (统计成功/失败/中断数量)"""
    total = len(results)
    ok_count = sum(1 for r in results
                   if r.feedback and r.feedback.code == 1)
    fail_count = sum(1 for r in results
                     if r.feedback and r.feedback.code == 0)
    abort_count = sum(1 for r in results if r.aborted)

    color = _C.G if ok_count == total else _C.R if fail_count > 0 else _C.Y

    _banner("执行汇总")
    _box("结果统计", [
        f"总任务数:     {total}",
        f"成功:         {ok_count}",
        f"失败:         {fail_count}",
        f"中断 (abort): {abort_count}",
        f"耗时:         {elapsed:.2f}s",
    ], color)

    if ok_count == total:
        print(f"\n  {_C.G}{_C.BOLD}✓ 全部任务执行成功{_C.END}")
    elif fail_count > 0 or abort_count > 0:
        print(f"\n  {_C.R}{_C.BOLD}✗ 存在失败或中断的任务{_C.END}")


# ═══════════════════════════════════════════════════════════════════════════════
# 第三部分: 内部辅助 — SharedStore 初始化
# ═══════════════════════════════════════════════════════════════════════════════

def _init_shared(cfg: RunConfig) -> dict:
    """根据 RunConfig 初始化 PocketFlow 所需的 shared store

    初始化内容:
      - ports.llm:        QwenChatClient (从环境变量读取 API Key)
      - ports.safety_rag: 安全规则 RAG (stub 实现)
      - ports.sop_rag:    SOP 流程 RAG (stub 实现)
      - ports.event_log:  可观测性事件日志
      - Global_State:     Brain 全局状态 (初始 IDLE)
      - current_instruction: 用户指令 (从 cfg 构造)

    Args:
        cfg: 运行配置

    Returns:
        初始化完成的 shared 字典
    """
    store = SharedStore()
    shared = store.get_dict()

    # ── 初始化 RAG (当前使用 stub 实现) ──
    rags = create_default_stub_rags()

    # ── 初始化 LLM 客户端 ──
    llm = None
    try:
        from brain.llm.qwen_client import QwenChatClient
        llm = QwenChatClient.from_env()
    except Exception:
        pass  # 无 API Key 时 llm 为 None, 后续走 fallback 解析

    # ── 组装 ports (各子系统的依赖注入点) ──
    shared["ports"] = {
        "controller": None,          # ROS2 控制器 (集成测试时为 None)
        "topic_bus": None,           # ROS2 话题总线 (集成测试时为 None)
        "safety_rag": rags["safety_rag"],  # 安全规则知识库
        "sop_rag": rags["sop_rag"],        # SOP 流程知识库
        "llm": llm,                        # LLM 客户端
        "mcp": _get_mcp_pool(),            # MCP 工具调用连接池 (全局单例)
    }

    # ── 可观测性事件日志 ──
    event_log = InMemoryEventLog(
        persist_path=os.getenv("OBS_PERSIST_PATH", "docs/obs-events.jsonl")
    )
    shared["ports"]["event_log"] = event_log

    # ── 全局状态 ──
    shared["Global_State"] = {
        "brain_state": BrainState(status=BrainStatus.IDLE)
    }

    # ── 用户指令 ──
    session_id = cfg.session_id or f"integration_{int(time.time())}"
    shared["current_instruction"] = Instruction(
        type=cfg.instruction_type,
        content=cfg.instruction,
        timestamp=time.time(),
        session_id=session_id,
    )

    # ── dispatch 输出目录 (InfeasibleTalkNode 等节点使用) ──
    shared["dispatch_output_dir"] = cfg.output_dir

    return shared


# ═══════════════════════════════════════════════════════════════════════════════
# 第四部分: 公开接口 — run_pipeline()
# ═══════════════════════════════════════════════════════════════════════════════

def run_pipeline(cfg: RunConfig) -> PipelineResult:
    """端到端运行: 规划 + 下发

    这是本模块的核心公开接口。接收 RunConfig, 返回 PipelineResult。

    执行流程:
      1. 加载环境变量, 初始化 shared store (LLM / RAG / EventLog)
      2. 运行 PocketFlow 规划链路 (L0→L0.5→L1→L2→L3), 产出 TaskDAG
      3. 将 TaskDAG 序列化为 JSON 文件落盘
      4. (非 dry_run) 通过 HttpDispatchClient 顺序下发给机器人
      5. 收集执行结果, 返回 PipelineResult

    Args:
        cfg: 运行配置 (指令、机器人地址、dry_run 等)

    Returns:
        PipelineResult 包含 TaskDAG、JSON 文件路径、执行结果等
    """
    load_dotenv()
    t_start = time.time()
    result = PipelineResult()
    v = cfg.verbose  # 是否打印可视化
    total_steps = 4 if cfg.dry_run else 5

    # ── VPN 绕过 (可选) ─────────────────────────────────────────────────
    if cfg.bypass_vpn:
        setup_vpn_bypass(verbose=v)

    # ── 总览 ──────────────────────────────────────────────────────────────
    if v:
        _banner("Brain 端到端完整链路")
        _viz_pipeline()
        robot_url_display = cfg.robot_url or os.getenv("ROBOT_URL", "http://127.0.0.1:9000")
        _box("运行配置", [
            f"指令:       \"{cfg.instruction}\"",
            f"指令类型:   {cfg.instruction_type}",
            f"模式:       {'dry-run (仅规划)' if cfg.dry_run else '完整 (规划 + HTTP 下发)'}",
            f"机器人:     {robot_url_display}",
            f"输出目录:   {cfg.output_dir}",
            f"轮询间隔:   {cfg.poll_interval}s",
            f"轮询超时:   {cfg.poll_timeout}s",
        ])

    # ── Step 1: 初始化 shared store ───────────────────────────────────────
    if v:
        _step(1, total_steps, "初始化 Shared Store",
              "LLM + RAG + EventLog + Instruction")

    shared = _init_shared(cfg)

    if v:
        # 展示各 port 的初始化状态
        ports = shared.get("ports", {})
        for name, val in ports.items():
            typ = type(val).__name__ if val else "None"
            status = _C.G + "✓" if val else _C.Y + "○"
            print(f"    {status}{_C.END} ports.{name}: {typ}")

        instr = shared["current_instruction"]
        _kv("instruction.content", f'"{instr.content}"')
        _kv("instruction.session_id", instr.session_id)

        llm = ports.get("llm")
        if llm:
            _ok(f"LLM 就绪: {llm._cfg.model}  no_proxy={llm._cfg.no_proxy}")
        else:
            _warn("LLM 未初始化 (DASHSCOPE_API_KEY 未设置?)")

    # ── 对话前置分类 (chitchat / qa → 直接回复; task → 进入规划链路) ──
    conv_buffer = _get_conv_buffer()
    shared["conv_buffer"] = conv_buffer
    shared["conv_user_input"] = cfg.instruction

    try:
        from brain.nodes.conv.classify_node import ClassifyNode
        from brain.nodes.conv.chitchat_node import ChitchatNode
        from brain.nodes.conv.qa_node import QANode

        classify_node = ClassifyNode()
        intent, confidence = classify_node.exec(classify_node.prep(shared))

        if intent in ("chitchat", "qa"):
            if v:
                print(f"\n  [conv] intent={intent} (conf={confidence:.2f}) → conversation mode")

            conv_buffer.add("user", cfg.instruction)

            node = ChitchatNode() if intent == "chitchat" else QANode()
            response_text = node.exec(node.prep(shared))

            conv_buffer.add("robot", response_text or "")

            if response_text:
                tts_text = _clean_for_tts(response_text)
                _send_to_talk_server(tts_text)
                if v:
                    print(f"  [conv] Response sent to talk_server: {tts_text[:80]}...")

            result.success = True
            result.total_elapsed = time.time() - t_start
            return result

        # task intent: add to buffer and fall through to planning pipeline
        conv_buffer.add("user", cfg.instruction)
        if v:
            print(f"\n  [conv] intent=task (conf={confidence:.2f}) → task pipeline")

    except Exception as e:
        if v:
            print(f"  [conv] Classification error: {e}, falling through to task pipeline")

    # ── Step 2: PocketFlow 规划 ───────────────────────────────────────────
    if v:
        _step(2, total_steps, "PocketFlow 规划链路",
              "L0 → L0.5 → L1 → L2 → L3")
        _warn("调用 LLM 解析指令中...")

    t_plan = time.time()
    flow = create_main_flow()
    flow.run(shared)
    result.plan_elapsed = time.time() - t_plan

    # 检查规划结果
    task_dag = shared.get("task_dag")
    if task_dag is None:
        result.error = "PocketFlow 未产出 TaskDAG, 请检查 LLM 连接和指令格式"
        result.total_elapsed = time.time() - t_start
        if v:
            _fail(result.error)
            _banner("执行终止")
        return result

    result.task_dag = task_dag

    if v:
        _ok(f"规划完成 ({result.plan_elapsed:.2f}s)")
        _viz_task_dag(task_dag)
        for tid, tnode in task_dag.nodes.items():
            if tnode.skill_dag:
                _viz_skill_dag(tnode.skill_dag,
                               f"{tid} ({tnode.task_type.value}) SkillDAG")
            else:
                _warn(f"[{tid}] 无 SkillDAG")

    # ── 能力之外：直接 WebSocket 下发给 talk_server，跳过后续所有步骤 ──
    reject_reason = shared.get("reject_reason")
    if reject_reason:
        reject_reason = _clean_for_tts(reject_reason)
        if v:
            _warn(f"任务不可行，直接下发语音: {reject_reason}")
        talk_ws_url = os.getenv("TALK_WS_URL", "ws://127.0.0.1:9090")
        t_dispatch = time.time()
        try:
            import asyncio as _asyncio
            import websockets as _websockets

            async def _send_talk(text: str):
                async with _websockets.connect(talk_ws_url) as ws:
                    await ws.send(json.dumps({"text": text}, ensure_ascii=False))

            _asyncio.run(_send_talk(reject_reason))
            result.dispatch_elapsed = time.time() - t_dispatch
            result.success = True
            if v:
                _ok(f"✓ 已下发拒绝语音到 talk_server ({result.dispatch_elapsed:.2f}s)")
        except Exception as e:
            result.dispatch_elapsed = time.time() - t_dispatch
            result.error = f"talk_server 连接失败: {e}"
            if v:
                _fail(f"✗ 下发拒绝语音失败: {e}")
        result.total_elapsed = time.time() - t_start
        return result

    # ── Step 3: JSON 落盘 ─────────────────────────────────────────────────
    if v:
        _step(3, total_steps, "JSON 落盘", f"output_dir={cfg.output_dir}")

    result.json_files = dispatch_from_task_dag(task_dag, cfg.output_dir, operator_id="")

    if v:
        _kv("生成文件", f"{len(result.json_files)} 个")
        for fp in result.json_files:
            _ok(fp)
            with open(fp) as f:
                data = json.load(f)
            _viz_dispatch(data, fp.split("/")[-1])

    # ── dry_run 提前返回 ──
    if cfg.dry_run:
        result.success = True
        result.total_elapsed = time.time() - t_start
        if v:
            _step(4, total_steps, "Dry-Run 完成", "跳过 HTTP 下发")
            _box("Dry-Run 结果", [
                f"TaskDAG:    {len(task_dag.nodes)} tasks",
                f"JSON 文件:  {len(result.json_files)} 个",
                f"耗时:       {result.total_elapsed:.2f}s",
            ], _C.G)
            print(f"\n  {_C.G}{_C.BOLD}✓ Dry-run 完成, JSON 已落盘{_C.END}")
        return result

    # ── Step 4: HTTP 顺序下发 ─────────────────────────────────────────────
    robot_url = cfg.robot_url or os.getenv("ROBOT_URL", "http://127.0.0.1:9000")

    if v:
        _step(4, total_steps, "HTTP 顺序下发", f"Server: {robot_url}")

    # 构建 HTTP 客户端
    feedbacks: List = []
    fb_queue: _queue_mod.Queue = _queue_mod.Queue()
    client = HttpDispatchClient(
        base_url=robot_url,
        dispatch_endpoint="/message",  # skill_manager监听的端点
        output_dir=cfg.output_dir,
    )

    # 注册反馈回调 (合并用户回调 + 可视化回调)
    def _on_feedback(fb):
        feedbacks.append(fb)
        if v:
            _viz_feedback(fb)
        if cfg.on_feedback:
            cfg.on_feedback(fb)
        fb_queue.put(fb)  # 通知主线程处理

    brain_server = BrainHttpServer(host="0.0.0.0", port=8000)
    brain_server.on_feedback = _on_feedback
    brain_server.start()  # 启动 brain_server，无论是否 infeasible

    if v:
        print(f"\n    {_C.C}Feedback 实时回调:{_C.END}")
        print(f"    {'─' * 55}")

    # 检查是否有 infeasible 情况（任务不可行）
    reject_reason = shared.get("reject_reason")
    port = None  # 初始化为 None，避免后续 UnboundLocalError

    if reject_reason:
        # 任务不可行，直接 WebSocket 下发文字给 talk_server，跳过 skill_manager
        if v:
            _warn(f"任务不可行，直接下发语音: {reject_reason}")

        talk_ws_url = os.getenv("TALK_WS_URL", "ws://127.0.0.1:9090")
        t_dispatch = time.time()
        try:
            import asyncio as _asyncio
            import websockets as _websockets

            async def _send_talk(text: str):
                async with _websockets.connect(talk_ws_url) as ws:
                    await ws.send(json.dumps({"text": text}))

            _asyncio.run(_send_talk(reject_reason))
            result.dispatch_elapsed = time.time() - t_dispatch
            if v:
                _ok(f"✓ 已直接下发拒绝语音到 talk_server ({result.dispatch_elapsed:.2f}s)")
            result.exec_results = [ExecutionResult(
                task_id="infeasible",
                send_result=SendResult(task_id="infeasible", success=True),
                feedback=None,
                aborted=False,
            )]
        except Exception as e:
            result.dispatch_elapsed = time.time() - t_dispatch
            if v:
                _fail(f"✗ 下发拒绝语音失败: {e}")
            result.error = f"talk_server 连接失败: {e}"
            result.exec_results = []
    else:
        # 正常流程：执行 TaskDAG 下发
        port = Ros2CommControllerPort(http_client=client, brain_server=brain_server, on_feedback=_on_feedback)
        t_dispatch = time.time()
        result.exec_results = port.dispatch_task_dag(task_dag)
        result.dispatch_elapsed = time.time() - t_dispatch

    # 等待所有 Task 的 feedback，并通过 TaskReplannerNode 路由处理
    # 创建重规划节点（支持LLM或规则）
    from brain.integration.llm_replan_integration import _create_replanner_node
    replanner_node = _create_replanner_node(use_llm=cfg.use_llm_replanner)

    expected = len(result.exec_results)
    completed = 0
    poll_timeout = cfg.poll_timeout if cfg.poll_timeout > 0 else None
    MAX_REPLAN = 3
    replan_count = 0

    while completed < expected:
        try:
            fb = fb_queue.get(timeout=poll_timeout)
        except _queue_mod.Empty:
            _warn(f"等待 feedback 超时 ({poll_timeout:.1f}s)")
            break

        action = replanner_node.exec({"feedback": fb, "task_dag": task_dag})
        decision = action.get("decision")  # 获取LLM决策（如果有）
        act = action.get("action", "unknown")

        if act == "next_task":
            if v:
                _ok(f"Task {fb.task_id} 执行成功")
            completed += 1

        elif act == "abort":
            # 新增：处理终止任务（通常是硬件故障）
            reason = decision.reason if decision else action.get("context", "")
            _fail(f"✗ Task {fb.task_id} 终止: {reason}")
            if decision:
                _info(f"  错误类型: {decision.error_category}")
            completed += 1

        elif act == "replan_from_failed":
            # 新增：从失败点继续执行
            replan_count += 1
            from brain.integration.llm_replan_integration import _handle_replan_from_failed
            should_continue, completed_inc = _handle_replan_from_failed(
                fb, decision, action, task_dag, client, replan_count, MAX_REPLAN,
                v, _ok, _fail, _info, _warn
            )
            completed += completed_inc

        elif act in ("replan_current", "replan_downstream"):
            replan_count += 1
            _warn(f"Task {fb.task_id} 失败 → {act} "
                  f"(第 {replan_count}/{MAX_REPLAN} 次重规划), "
                  f"context: {action.get('context', '')}")

            if decision:
                _info(f"  决策理由: {decision.reason}")

            # 调试日志
            if v:
                print(f"    [DEBUG] fb.task_id='{fb.task_id}', reject_reason='{reject_reason}'")

            if replan_count >= MAX_REPLAN:
                _fail(f"重规划次数上限已达，放弃任务 {fb.task_id}")
                completed += 1
            else:
                # 特殊处理：如果是 infeasible 情况，重新读取 JSON 并下发
                if reject_reason and (fb.task_id == "infeasible" or fb.task_id == ""):
                    if v:
                        _warn(f"Infeasible 任务重新下发（第 {replan_count}/{MAX_REPLAN} 次）")
                    # 重新读取 infeasible JSON 文件
                    import glob
                    pattern = os.path.join(cfg.output_dir, "_*.json")
                    json_files = sorted(glob.glob(pattern), key=os.path.getmtime, reverse=True)
                    if json_files:
                        infeasible_json = json_files[0]
                        with open(infeasible_json, 'r', encoding='utf-8') as f:
                            dispatch_data = json.load(f)
                        dispatch = RosTaskDispatch(**dispatch_data)
                        send_result = client.send("infeasible", dispatch)
                        if send_result.success:
                            if v:
                                _ok(f"✓ 已重新下发 infeasible talk skill")
                        else:
                            if v:
                                _fail(f"✗ 重新下发失败: {send_result.error}")
                            completed += 1
                    else:
                        if v:
                            _warn("未找到 infeasible JSON 文件")
                        completed += 1
                else:
                    # 正常流程：从失败点开始部分重执行
                    from brain.integration.replan_helpers import (
                        get_skill_index_by_name,
                        build_ros_dispatch_from_index,
                    )

                    task_ids = [fb.task_id]
                    if act == "replan_downstream":
                        # 追加所有依赖该 task 的后续节点
                        for tid, tnode in task_dag.nodes.items():
                            if fb.task_id in tnode.dependencies:
                                task_ids.append(tid)

                    for tid in task_ids:
                        tnode = task_dag.nodes.get(tid)
                        if tnode and tnode.skill_dag:
                            # 如果是失败的task，从失败点开始重执行
                            if tid == fb.task_id and fb.failed_skill:
                                start_index = get_skill_index_by_name(
                                    tnode.skill_dag,
                                    fb.failed_skill
                                )
                                if start_index is not None:
                                    try:
                                        dispatch = build_ros_dispatch_from_index(
                                            tnode.skill_dag,
                                            fb.vlm_summary or "",
                                            tid,
                                            start_index
                                        )
                                        send_result = client.send(tid, dispatch)
                                        if send_result.success:
                                            _ok(f"已重新下发 Task {tid} (从技能索引 {start_index} 开始)")
                                        else:
                                            _fail(f"重新下发 Task {tid} 失败: {send_result.error}")
                                            completed += 1
                                        continue
                                    except Exception as e:
                                        _warn(f"部分重执行失败: {e}，回退到全量重执行")

                            # 回退：全量重执行
                            dispatch = build_ros_dispatch(tnode.skill_dag, "", tid)
                            send_result = client.send(tid, dispatch)
                            if send_result.success:
                                _ok(f"已重新下发 Task {tid}")
                            else:
                                _fail(f"重新下发 Task {tid} 失败: {send_result.error}")
                                completed += 1

        elif act == "replan_all":
            _fail(f"Task {fb.task_id} critical 失败，废弃整个 TaskDAG: "
                  f"{action.get('reason', '')}")
            break

        else:
            _fail(f"未知 replan action: {act}")
            completed += 1

    if v:
        _ok(f"下发完成 ({result.dispatch_elapsed:.2f}s)  "
            f"feedback 回调 {len(feedbacks)} 次")

    # ── Step 5: 结果汇总 ──────────────────────────────────────────────────
    if v:
        _step(5, total_steps, "执行结果汇总")
        _viz_results(result.exec_results)

    # 判断整体成功/失败
    all_ok = all(
        r.feedback and r.feedback.code == 1
        for r in result.exec_results
    )
    result.success = all_ok
    result.total_elapsed = time.time() - t_start

    if v:
        _viz_summary(result.exec_results, result.total_elapsed)

    # 关闭资源
    if port is not None:
        port.close()
    if brain_server is not None:
        brain_server.stop()
    return result


# ═══════════════════════════════════════════════════════════════════════════════
# 第五部分: 兼容旧接口 — run_real()
# ═══════════════════════════════════════════════════════════════════════════════

def run_real(
    instruction: str,
    robot_url: Optional[str] = None,
    dry_run: bool = False,
    output_dir: str = "output/integration",
    poll_interval: float = 2.0,
    poll_timeout: float = 300.0,
) -> PipelineResult:
    """兼容旧接口, 内部转发到 run_pipeline()

    推荐使用 run_pipeline(RunConfig(...)) 代替。
    """
    cfg = RunConfig(
        instruction=instruction,
        robot_url=robot_url,
        dry_run=dry_run,
        output_dir=output_dir,
        poll_interval=poll_interval,
        poll_timeout=poll_timeout,
    )
    return run_pipeline(cfg)


# ═══════════════════════════════════════════════════════════════════════════════
# 第六部分: 交互式终端模式 (REPL)
# ═══════════════════════════════════════════════════════════════════════════════

def run_interactive(base_cfg: RunConfig):
    """交互式终端模式 — 循环等待用户输入指令

    启动后在终端提示用户输入自然语言指令, 每次输入后执行完整链路。
    输入 'quit' / 'exit' / 'q' 退出。

    Args:
        base_cfg: 基础配置 (robot_url, dry_run 等), instruction 字段会被用户输入覆盖
    """
    load_dotenv()

    # VPN 绕过 (交互模式启动时执行一次)
    if base_cfg.bypass_vpn:
        setup_vpn_bypass(verbose=base_cfg.verbose)

    _banner("Brain 交互式终端")
    print(f"  模式:   {'dry-run (仅规划)' if base_cfg.dry_run else '完整 (规划 + HTTP 下发)'}")
    if not base_cfg.dry_run:
        url = base_cfg.robot_url or os.getenv("ROBOT_URL", "http://127.0.0.1:9000")
        print(f"  机器人: {url}")
    print(f"  输入指令开始执行, 输入 quit 退出\n")

    round_num = 0
    while True:
        try:
            user_input = input(f"{_C.C}[指令]{_C.END} ").strip()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{_C.DIM}退出{_C.END}")
            break

        if not user_input:
            continue
        if user_input.lower() in ("quit", "exit", "q"):
            print(f"{_C.DIM}退出{_C.END}")
            break

        round_num += 1
        # 基于 base_cfg 构造本轮配置, 覆盖 instruction 和 session_id
        cfg = RunConfig(
            instruction=user_input,
            instruction_type=base_cfg.instruction_type,
            session_id=f"interactive_{int(time.time())}_{round_num}",
            robot_url=base_cfg.robot_url,
            dry_run=base_cfg.dry_run,
            output_dir=base_cfg.output_dir,
            poll_interval=base_cfg.poll_interval,
            poll_timeout=base_cfg.poll_timeout,
            verbose=base_cfg.verbose,
            on_feedback=base_cfg.on_feedback,
        )

        result = run_pipeline(cfg)

        # 简要结果提示
        if result.success:
            _ok(f"第 {round_num} 轮完成 ({result.total_elapsed:.2f}s)", indent=0)
        else:
            _fail(f"第 {round_num} 轮失败: {result.error or '执行异常'}", indent=0)
        print()


# ═══════════════════════════════════════════════════════════════════════════════
# 第七部分: HTTP API 服务模式
# ═══════════════════════════════════════════════════════════════════════════════

def run_server(base_cfg: RunConfig, host: str = "0.0.0.0", port: int = 8000):
    """HTTP API 服务模式 — 通过 HTTP 接口接收指令

    启动一个轻量 HTTP 服务, 外部通过 POST 请求发送指令:

      POST /api/run
      Content-Type: application/json
      {"instruction": "把杯子拿给张三", "dry_run": false}

      响应:
      {"success": true, "task_count": 2, "json_files": [...], ...}

    其他端点:
      GET  /api/health  — 健康检查
      POST /api/run     — 执行指令

    Args:
        base_cfg: 基础配置 (robot_url 等), instruction 由请求体提供
        host: 监听地址 (默认 0.0.0.0)
        port: 监听端口 (默认 8000)
    """
    from http.server import HTTPServer, BaseHTTPRequestHandler

    load_dotenv()

    # VPN 绕过 (服务模式启动时执行一次)
    if base_cfg.bypass_vpn:
        setup_vpn_bypass(verbose=base_cfg.verbose)

    outer_cfg = base_cfg  # 闭包引用

    class _Handler(BaseHTTPRequestHandler):
        """处理 /api/run 和 /api/health 请求"""

        def do_GET(self):
            """GET /api/health — 健康检查"""
            if self.path == "/api/health":
                self._json_response(200, {
                    "status": "ok",
                    "mode": "dry-run" if outer_cfg.dry_run else "full",
                    "robot_url": outer_cfg.robot_url or os.getenv("ROBOT_URL", "http://127.0.0.1:9000"),
                })
            else:
                self.send_error(404)

        def do_POST(self):
            """POST /api/run — 接收指令并执行完整链路

            请求体 JSON 字段:
              instruction (必填): 自然语言指令
              instruction_type:   "text" | "voice" (默认 "text")
              dry_run:            是否仅规划 (默认继承 base_cfg)
              session_id:         会话 ID (默认自动生成)
            """
            if self.path != "/api/run":
                self.send_error(404)
                return

            # 读取请求体
            length = int(self.headers.get("Content-Length", 0))
            if length == 0:
                self._json_response(400, {"error": "请求体为空"})
                return

            try:
                body = json.loads(self.rfile.read(length))
            except json.JSONDecodeError:
                self._json_response(400, {"error": "JSON 解析失败"})
                return

            instruction = body.get("instruction", "").strip()
            if not instruction:
                self._json_response(400, {"error": "instruction 字段为空"})
                return

            # 构造本次运行配置
            cfg = RunConfig(
                instruction=instruction,
                instruction_type=body.get("instruction_type", outer_cfg.instruction_type),
                session_id=body.get("session_id", f"api_{int(time.time())}"),
                robot_url=outer_cfg.robot_url,
                dry_run=body.get("dry_run", outer_cfg.dry_run),
                output_dir=outer_cfg.output_dir,
                poll_interval=outer_cfg.poll_interval,
                poll_timeout=outer_cfg.poll_timeout,
                verbose=outer_cfg.verbose,
                on_feedback=outer_cfg.on_feedback,
            )

            # 执行
            result = run_pipeline(cfg)

            # 构造响应
            resp = {
                "success": result.success,
                "error": result.error,
                "task_count": len(result.task_dag.nodes) if result.task_dag else 0,
                "json_files": result.json_files,
                "plan_elapsed": round(result.plan_elapsed, 3),
                "dispatch_elapsed": round(result.dispatch_elapsed, 3),
                "total_elapsed": round(result.total_elapsed, 3),
            }

            # 附加执行结果摘要
            if result.exec_results:
                resp["exec_summary"] = [
                    {
                        "task_id": r.task_id,
                        "send_ok": r.send_result.success,
                        "status": r.feedback.status if r.feedback else "N/A",
                        "aborted": r.aborted,
                    }
                    for r in result.exec_results
                ]

            self._json_response(200, resp)

        def _json_response(self, code: int, data: dict):
            """发送 JSON 响应"""
            payload = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            try:
                self.wfile.write(payload)
            except BrokenPipeError:
                pass

        def log_message(self, fmt, *args):
            """自定义日志格式"""
            print(f"  {_C.DIM}[API]{_C.END} {fmt % args}")

    server = HTTPServer((host, port), _Handler)

    _banner("Brain HTTP API 服务")
    print(f"  监听:   {host}:{port}")
    print(f"  模式:   {'dry-run' if base_cfg.dry_run else '完整'}")
    print()
    print(f"  {_C.C}POST{_C.END} http://{host}:{port}/api/run")
    print(f"       {_C.DIM}body: {{\"instruction\": \"把杯子拿给张三\"}}{_C.END}")
    print(f"  {_C.C}GET {_C.END} http://{host}:{port}/api/health")
    print()
    print(f"  Ctrl+C 停止服务\n")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print(f"\n{_C.DIM}服务已停止{_C.END}")
        server.shutdown()


# ═══════════════════════════════════════════════════════════════════════════════
# 第八部分: CLI 入口 (支持三种模式)
# ═══════════════════════════════════════════════════════════════════════════════

def _parse_args() -> tuple:
    """解析命令行参数, 返回 (模式, RunConfig, 额外参数)

    三种运行模式:
      1. 单次执行: -i "指令"           (默认, 执行一次后退出)
      2. 交互模式: --interactive       (REPL 循环等待输入)
      3. 服务模式: --serve             (启动 HTTP API 服务)
    """
    parser = argparse.ArgumentParser(
        description="Brain 端到端集成运行 (规划 + HTTP 下发)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
运行模式:
  单次执行:  python -m brain.integration.run_real -i "把杯子拿给张三"
  交互模式:  python -m brain.integration.run_real --interactive
  服务模式:  python -m brain.integration.run_real --serve --port 8000
        """,
    )

    # ── 模式选择 ──
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--interactive", action="store_true",
        help="交互式终端模式, 循环等待用户输入指令")
    mode_group.add_argument(
        "--serve", action="store_true",
        help="HTTP API 服务模式, 通过 POST /api/run 接收指令")

    # ── 指令 (单次模式必填, 其他模式可选) ──
    parser.add_argument(
        "--instruction", "-i", default=None,
        help="自然语言指令 (单次模式必填)")
    parser.add_argument(
        "--instruction-type", "-t", default="text",
        choices=["text", "voice"],
        help="指令类型: text 或 voice (默认 text)")

    # ── 下发配置 ──
    parser.add_argument(
        "--robot-url", "-u", default=None,
        help="机器人 HTTP 地址 (默认读取 ROBOT_URL 环境变量)")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="仅规划 + JSON 落盘, 不进行 HTTP 下发")

    # ── 输出 ──
    parser.add_argument(
        "--output-dir", default="output/integration",
        help="JSON 输出目录 (默认 output/integration)")

    # ── 轮询 ──
    parser.add_argument(
        "--poll-interval", type=float, default=2.0,
        help="HTTP 轮询间隔秒数 (默认 2.0)")
    parser.add_argument(
        "--poll-timeout", type=float, default=300.0,
        help="单个任务最大等待秒数 (默认 300.0)")

    # ── 会话 ──
    parser.add_argument(
        "--session-id", default=None,
        help="会话 ID (默认自动生成)")

    # ── 显示 ──
    parser.add_argument(
        "--quiet", "-q", action="store_true",
        help="静默模式, 不打印可视化输出")

    # ── 网络 ──
    parser.add_argument(
        "--bypass-vpn", action="store_true",
        help="自动添加阿里云直连路由绕过 VPN (需要 sudo)")

    # ── 服务模式专用 ──
    parser.add_argument(
        "--host", default="0.0.0.0",
        help="HTTP 服务监听地址 (默认 0.0.0.0)")
    parser.add_argument(
        "--port", type=int, default=8000,
        help="HTTP 服务监听端口 (默认 8000)")

    args = parser.parse_args()

    # 确定运行模式
    if args.interactive:
        mode = "interactive"
    elif args.serve:
        mode = "serve"
    else:
        mode = "once"
        if not args.instruction:
            parser.error("单次执行模式需要 -i/--instruction 参数")

    cfg = RunConfig(
        instruction=args.instruction or "",
        instruction_type=args.instruction_type,
        robot_url=args.robot_url,
        dry_run=args.dry_run,
        output_dir=args.output_dir,
        poll_interval=args.poll_interval,
        poll_timeout=args.poll_timeout,
        session_id=args.session_id,
        verbose=not args.quiet,
        bypass_vpn=args.bypass_vpn,
    )

    extra = {"host": args.host, "port": args.port}
    return mode, cfg, extra


if __name__ == "__main__":
    mode, config, extra = _parse_args()

    if mode == "interactive":
        # 交互式终端模式
        run_interactive(config)
    elif mode == "serve":
        # HTTP API 服务模式
        run_server(config, host=extra["host"], port=extra["port"])
    else:
        # 单次执行模式
        run_pipeline(config)
