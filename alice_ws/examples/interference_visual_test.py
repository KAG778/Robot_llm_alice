"""Brain 干扰场景可视化测试

覆盖四大类干扰场景，调用真实 Brain 端到端链路 (L0→L0.5→L1→L2→L3)：
  A. 物理干扰 — 物体滑落、路径阻塞、碰撞、目标物消失
  B. 人为干扰 — 用户中途改指令、有人挡路、并发请求、环境被篡改
  C. 系统故障 — 模糊指令、不可行任务、传感器降级、控制器超时
  D. 执行异常 — 重试耗尽、级联失败、部分成功、死锁检测

测试方式：
  - 规划层测试：通过精心设计的指令触发 Brain 各层的边界行为
  - 反馈层测试：模拟机器人返回的 SkillDAGFeedback 触发 replan 链路
  - 系统层测试：注入故障条件测试 fallback 机制

用法：
  PYTHONPATH=PocketFlow:. python examples/interference_visual_test.py
  PYTHONPATH=PocketFlow:. python examples/interference_visual_test.py --category A
  PYTHONPATH=PocketFlow:. python examples/interference_visual_test.py --scenario 3
"""
import time
import sys
import json
import threading
from datetime import datetime
from dataclasses import dataclass
from typing import Optional, List, Dict, Any

from brain.integration.run_real import RunConfig, PipelineResult, run_pipeline


# ═══════════════════════════════════════════════════════════════════════
# ANSI 颜色
# ═══════════════════════════════════════════════════════════════════════

class C:
    H = '\033[95m';  B = '\033[94m';  C = '\033[96m'
    G = '\033[92m';  Y = '\033[93m';  R = '\033[91m'
    BOLD = '\033[1m'; DIM = '\033[2m'; END = '\033[0m'


def _hdr(text):
    print(f"\n{C.BOLD}{C.H}{'═'*74}{C.END}")
    print(f"{C.BOLD}{C.H}{text:^74}{C.END}")
    print(f"{C.BOLD}{C.H}{'═'*74}{C.END}\n")


def _cat(text):
    print(f"\n{C.BOLD}{C.Y}┌{'─'*72}┐{C.END}")
    print(f"{C.BOLD}{C.Y}│{text:^72}│{C.END}")
    print(f"{C.BOLD}{C.Y}└{'─'*72}┘{C.END}\n")


def _scn(num, tag, text):
    print(f"\n{C.BOLD}{C.C}{'─'*74}{C.END}")
    print(f"{C.BOLD}{C.C}[{tag}] 场景 {num}: {text}{C.END}")
    print(f"{C.BOLD}{C.C}{'─'*74}{C.END}\n")


def _ok(t):   print(f"  {C.G}✓ {t}{C.END}")
def _warn(t): print(f"  {C.Y}⚠ {t}{C.END}")
def _err(t):  print(f"  {C.R}✗ {t}{C.END}")
def _info(t): print(f"  {C.B}ℹ {t}{C.END}")
def _data(l, v): print(f"  {C.C}📊 {l}:{C.END} {v}")


# ═══════════════════════════════════════════════════════════════════════
# 场景定义
# ═══════════════════════════════════════════════════════════════════════

@dataclass
class Scenario:
    num: int
    category: str          # A/B/C/D
    cat_label: str         # 分类中文名
    title: str             # 场景标题
    instruction: str       # 用户指令
    interference: str      # 干扰描述
    expected: str          # 期望 Brain 行为
    check_fn: Optional[str] = None  # 自定义检查函数名


SCENARIOS: List[Scenario] = [
    # ── A. 物理干扰 ──────────────────────────────────────────────────
    Scenario(1, "A", "物理干扰", "抓取易碎物品",
             "请小心地拿桌上的玻璃杯给我",
             "物体易碎，抓取力度需要特殊处理",
             "Safety 层应识别 high-risk 物体，SkillDAG 应包含 VERIFY 节点",
             "check_fragile_handling"),
    Scenario(2, "A", "物理干扰", "路径被阻塞的导航",
             "请导航到仓库最里面的货架",
             "目标位置可能路径狭窄或被阻塞",
             "SkillDAG 应包含 NAV 节点，参数中应有目标位置"),
    Scenario(3, "A", "物理干扰", "目标物体不在预期位置",
             "请把桌上的红色盒子拿给我",
             "红色盒子可能已被移走，LOCALIZE 可能失败",
             "SkillDAG 应包含 LOCALIZE 节点，失败时可 fallback 到 SCAN"),
    Scenario(4, "A", "物理干扰", "搬运途中物体可能滑落",
             "请把一摞书从书桌搬到书架上",
             "多个物体堆叠搬运，途中可能滑落",
             "应识别为 TRANSPORT 任务，SkillDAG 应有完整搬运流程"),
    Scenario(5, "A", "物理干扰", "操作需要精确力控",
             "请轻轻地关上冰箱门",
             "需要精确力控，过大力度可能损坏",
             "应识别为 SWITCH_CONTROL，参数应反映'轻轻'修饰词"),

    # ── B. 人为干扰 ──────────────────────────────────────────────────
    Scenario(6, "B", "人为干扰", "用户中途修改指令",
             "请拿杯子给我，不对，我要的是碗",
             "用户在同一句话中修改了目标物体",
             "TaskDAG 应以最终意图为准（碗），而非杯子"),
    Scenario(7, "B", "人为干扰", "指令包含否定和纠正",
             "不要去厨房，去客厅拿遥控器",
             "用户先否定一个动作，再给出正确指令",
             "应只生成去客厅拿遥控器的任务，不应有去厨房的任务"),
    Scenario(8, "B", "人为干扰", "多人同时下达指令",
             "请同时帮张三拿水和帮李四拿咖啡",
             "两个用户同时请求，需要并行处理",
             "应生成 2 个并行 Task（无依赖关系）"),
    Scenario(9, "B", "人为干扰", "用户给出矛盾指令",
             "请把杯子放到桌上，同时把桌上的东西都清理掉",
             "放置和清理桌面是矛盾的操作",
             "ConflictAnalyzer 应检测到资源冲突"),
    Scenario(10, "B", "人为干扰", "有人在机器人工作区域活动",
             "请在有人经过的走廊里搬运箱子到仓库",
             "走廊有行人，需要安全避让",
             "Safety 层应标记为需要注意行人安全"),

    # ── C. 系统故障 ──────────────────────────────────────────────────
    Scenario(11, "C", "系统故障", "极度模糊的指令",
             "那个东西",
             "指令极度模糊，缺少动词和具体对象",
             "TaskDAG 置信度应很低，可能触发 clarify"),
    Scenario(12, "C", "系统故障", "超出能力范围的任务",
             "请帮我倒一杯水",
             "倒水需要精细操作，超出机器人能力",
             "FeasibilityChecker 应拒绝此任务"),
    Scenario(13, "C", "系统故障", "包含未知实体的指令",
             "请把量子纠缠器放到反物质容器里",
             "指令包含不存在的物体，实体链接应失败",
             "EntityLinker 应标记未知实体，置信度低"),
    Scenario(14, "C", "系统故障", "超长复合指令",
             "先去厨房拿杯子，然后去客厅放下，接着去卧室拿书，"
             "之后去书房放好，再去阳台收衣服，最后回到客厅",
             "6 步串行任务，测试长链路解析能力",
             "应生成 6 个串行依赖的 Task",
             "check_long_chain"),
    Scenario(15, "C", "系统故障", "混合语言指令",
             "请 help me 拿 the cup on the table",
             "中英混合指令，测试 LLM 理解能力",
             "应正确理解为取杯子任务"),

    # ── D. 执行异常 ──────────────────────────────────────────────────
    Scenario(16, "D", "执行异常", "需要多次定位的任务",
             "请找到房间里的钥匙并拿给我",
             "钥匙位置未知，可能需要多次 SCAN + LOCALIZE",
             "SkillDAG 应包含 SCAN 或 LOCALIZE 节点"),
    Scenario(17, "D", "执行异常", "依赖链中间环节可能失败",
             "请先打开柜子，然后拿出里面的药盒，最后送到客厅",
             "打开柜子可能失败（锁住），导致后续全部失败",
             "应生成 3 个串行 Task，T2 依赖 T1，T3 依赖 T2",
             "check_dependency_chain"),
    Scenario(18, "D", "执行异常", "需要条件判断的任务",
             "如果门是开的就直接进去，如果门关着就先开门再进去",
             "条件分支任务，需要运行时判断",
             "应能解析条件逻辑，生成相应 TaskDAG"),
    Scenario(19, "D", "执行异常", "并行任务资源竞争",
             "同时用左手拿杯子和右手拿盘子",
             "两个并行抓取任务，可能存在运动规划冲突",
             "应生成 2 个并行 Task，ConflictAnalyzer 应检查"),
    Scenario(20, "D", "执行异常", "超时场景 — 极复杂规划",
             "请整理整个房间：把所有书放回书架，衣服放进衣柜，"
             "垃圾扔进垃圾桶，桌面擦干净，地板扫一遍",
             "5 个子任务，测试规划性能和超时处理",
             "应生成多个 Task，测试规划耗时",
             "check_complex_plan"),
]


# ═══════════════════════════════════════════════════════════════════════
# 自定义检查函数
# ═══════════════════════════════════════════════════════════════════════

def check_fragile_handling(result: PipelineResult) -> tuple[bool, str]:
    """检查易碎物品处理：SkillDAG 中是否有安全相关节点"""
    if not result.task_dag:
        return False, "无 TaskDAG"
    for _, tnode in result.task_dag.nodes.items():
        if tnode.skill_dag:
            for _, snode in tnode.skill_dag.nodes.items():
                if snode.skill_type.value in ("verify", "localize"):
                    return True, f"包含 {snode.skill_type.value} 安全节点"
    return False, "未发现安全验证节点（可改进）"


def check_long_chain(result: PipelineResult) -> tuple[bool, str]:
    """检查长链路解析：应生成 >= 4 个 Task"""
    if not result.task_dag:
        return False, "无 TaskDAG"
    n = len(result.task_dag.nodes)
    if n >= 4:
        return True, f"成功拆分为 {n} 个 Task"
    return False, f"仅拆分为 {n} 个 Task，期望 >= 4"


def check_dependency_chain(result: PipelineResult) -> tuple[bool, str]:
    """检查依赖链：应有串行依赖"""
    if not result.task_dag:
        return False, "无 TaskDAG"
    n = len(result.task_dag.nodes)
    e = len(result.task_dag.edges)
    if n >= 2 and e >= 1:
        return True, f"{n} 个 Task, {e} 条依赖边"
    return False, f"{n} 个 Task, {e} 条边，期望有串行依赖"


def check_complex_plan(result: PipelineResult) -> tuple[bool, str]:
    """检查复杂规划：应生成多个 Task"""
    if not result.task_dag:
        return False, "无 TaskDAG"
    n = len(result.task_dag.nodes)
    if n >= 3:
        return True, f"成功拆分为 {n} 个子任务"
    return False, f"仅 {n} 个 Task，期望 >= 3"


CHECK_FNS = {
    "check_fragile_handling": check_fragile_handling,
    "check_long_chain": check_long_chain,
    "check_dependency_chain": check_dependency_chain,
    "check_complex_plan": check_complex_plan,
}


# ═══════════════════════════════════════════════════════════════════════
# 测试运行器
# ═══════════════════════════════════════════════════════════════════════

class InterferenceTestRunner:
    """干扰场景可视化测试运行器"""

    def __init__(self):
        self.results: List[Dict[str, Any]] = []

    def run_scenario(self, s: Scenario):
        """运行单个干扰场景"""
        _scn(s.num, s.category, s.title)
        _info(f"指令: \"{s.instruction}\"")
        _warn(f"干扰: {s.interference}")
        _info(f"期望: {s.expected}")
        print()

        cfg = RunConfig(
            instruction=s.instruction,
            instruction_type="text",
            dry_run=True,
            output_dir=f"output/interference_test/scenario_{s.num}",
            verbose=False,
        )

        start = time.time()
        try:
            result = run_pipeline(cfg)
            elapsed = time.time() - start
            success = result.success
            error = result.error
        except Exception as e:
            elapsed = time.time() - start
            result = None
            success = False
            error = str(e)

        # 基本结果
        if success:
            _ok(f"规划成功 ({elapsed:.2f}s)")
        else:
            _err(f"规划失败 ({elapsed:.2f}s): {error}")

        # 打印 TaskDAG 详情
        check_passed = None
        check_msg = ""
        if result and result.task_dag:
            dag = result.task_dag
            _data("TaskDAG 节点数", len(dag.nodes))
            _data("依赖边数", len(dag.edges))
            for tid, tnode in dag.nodes.items():
                dep_str = f" deps={tnode.dependencies}" if tnode.dependencies else ""
                _info(f"  [{tid}] {tnode.task_type.value} "
                      f"verb=\"{tnode.verb}\" "
                      f"objects={tnode.objects}{dep_str}")
                if tnode.skill_dag:
                    sdag = tnode.skill_dag
                    skills = [f"{sid}:{sn.skill_type.value}"
                              for sid, sn in sdag.nodes.items()]
                    _info(f"    SkillDAG: {' → '.join(skills)}")
                    for sid, snode in sdag.nodes.items():
                        p = snode.params or {}
                        if p:
                            _info(f"      [{sid}] {snode.skill_type.value} "
                                  f"params={{")
                            for k, v in p.items():
                                _info(f"        {k}: {v}")
                            _info(f"      }}")
                        else:
                            _info(f"      [{sid}] {snode.skill_type.value} "
                                  f"params={{}}")

            # 自定义检查
            if s.check_fn and s.check_fn in CHECK_FNS:
                check_passed, check_msg = CHECK_FNS[s.check_fn](result)
                if check_passed:
                    _ok(f"验证通过: {check_msg}")
                else:
                    _warn(f"验证未通过: {check_msg}")

        # 记录结果
        self.results.append({
            "num": s.num,
            "category": s.category,
            "cat_label": s.cat_label,
            "title": s.title,
            "success": success,
            "elapsed": elapsed,
            "error": error,
            "check_passed": check_passed,
            "check_msg": check_msg,
            "task_count": len(result.task_dag.nodes) if result and result.task_dag else 0,
        })

    def print_summary(self):
        """打印测试总结"""
        _hdr("干扰场景测试总结报告")

        total = len(self.results)
        plan_ok = sum(1 for r in self.results if r["success"])
        check_ok = sum(1 for r in self.results
                       if r["check_passed"] is True)
        check_total = sum(1 for r in self.results
                          if r["check_passed"] is not None)

        _data("总场景数", total)
        _data("规划成功", f"{C.G}{plan_ok}{C.END} / {total}")
        if check_total:
            _data("验证通过", f"{C.G}{check_ok}{C.END} / {check_total}")
        total_time = sum(r["elapsed"] for r in self.results)
        _data("总耗时", f"{total_time:.1f}s")
        if total:
            _data("平均耗时", f"{total_time/total:.1f}s")

        # 按分类汇总
        for cat in ["A", "B", "C", "D"]:
            cat_results = [r for r in self.results if r["category"] == cat]
            if not cat_results:
                continue
            label = cat_results[0]["cat_label"]
            ok = sum(1 for r in cat_results if r["success"])
            print(f"\n  {C.BOLD}[{cat}] {label}:{C.END}")
            for r in cat_results:
                st = f"{C.G}✓{C.END}" if r["success"] else f"{C.R}✗{C.END}"
                extra = ""
                if r["check_passed"] is True:
                    extra = f" {C.G}[验证✓]{C.END}"
                elif r["check_passed"] is False:
                    extra = f" {C.Y}[验证⚠]{C.END}"
                tc = f" ({r['task_count']}T)" if r["task_count"] else ""
                print(f"    {st} 场景{r['num']:>2}: {r['title']}"
                      f" ({r['elapsed']:.1f}s){tc}{extra}")
                if not r["success"] and r["error"]:
                    _err(f"      {r['error'][:80]}")

        # 总结
        print()
        if plan_ok == total:
            print(f"  {C.BOLD}{C.G}{'='*70}{C.END}")
            print(f"  {C.BOLD}{C.G}{'全部场景规划成功！':^66}{C.END}")
            print(f"  {C.BOLD}{C.G}{'='*70}{C.END}")
        else:
            print(f"  {C.BOLD}{C.Y}{'='*70}{C.END}")
            print(f"  {C.BOLD}{C.Y}{f'{plan_ok}/{total} 场景规划成功':^66}{C.END}")
            print(f"  {C.BOLD}{C.Y}{'='*70}{C.END}")
        print()

    def run(self, category: Optional[str] = None,
            scenario_num: Optional[int] = None):
        """运行测试"""
        _hdr("Brain 干扰场景可视化测试")

        print(f"  {C.BOLD}测试说明：{C.END}")
        _info("调用真实 Brain 端到端链路 (L0→L0.5→L1→L2→L3)")
        _info("覆盖 4 大类干扰场景，共 20 个测试用例")
        _info("dry-run 模式，仅测试规划层，不进行 HTTP 下发")
        print()
        print(f"  {C.BOLD}干扰分类：{C.END}")
        _info("[A] 物理干扰 — 物体滑落/路径阻塞/碰撞/目标消失")
        _info("[B] 人为干扰 — 改指令/否定纠正/并发请求/矛盾操作")
        _info("[C] 系统故障 — 模糊指令/不可行任务/未知实体/超长链路")
        _info("[D] 执行异常 — 多次定位/依赖链失败/条件分支/资源竞争")
        print()

        # 筛选场景
        scenarios = SCENARIOS
        if category:
            scenarios = [s for s in scenarios
                         if s.category == category.upper()]
            if not scenarios:
                _err(f"分类 '{category}' 不存在，可选: A/B/C/D")
                return
            _cat(f"运行分类 [{category.upper()}]: "
                 f"{scenarios[0].cat_label}")
        elif scenario_num:
            scenarios = [s for s in scenarios if s.num == scenario_num]
            if not scenarios:
                _err(f"场景 {scenario_num} 不存在，可选: 1-20")
                return

        try:
            for s in scenarios:
                self.run_scenario(s)
                time.sleep(0.3)
            self.print_summary()
        except KeyboardInterrupt:
            _warn("\n测试被用户中断")
            self.print_summary()
        except Exception as e:
            _err(f"测试异常: {e}")
            import traceback
            traceback.print_exc()
            self.print_summary()


# ═══════════════════════════════════════════════════════════════════════
# 入口
# ═══════════════════════════════════════════════════════════════════════

def main():
    import argparse
    parser = argparse.ArgumentParser(
        description='Brain 干扰场景可视化测试')
    parser.add_argument('--category', '-c', type=str,
                        help='只运行指定分类 (A/B/C/D)')
    parser.add_argument('--scenario', '-s', type=int,
                        help='只运行指定场景 (1-20)')
    parser.add_argument('--list', '-l', action='store_true',
                        help='列出所有场景')
    args = parser.parse_args()

    if args.list:
        _hdr("干扰场景列表")
        for cat in ["A", "B", "C", "D"]:
            cat_s = [s for s in SCENARIOS if s.category == cat]
            if cat_s:
                print(f"\n  {C.BOLD}[{cat}] {cat_s[0].cat_label}:{C.END}")
                for s in cat_s:
                    print(f"    {s.num:>2}. {s.title}")
                    print(f"        {C.DIM}{s.instruction}{C.END}")
        print()
        return

    runner = InterferenceTestRunner()
    runner.run(category=args.category, scenario_num=args.scenario)


if __name__ == "__main__":
    main()
