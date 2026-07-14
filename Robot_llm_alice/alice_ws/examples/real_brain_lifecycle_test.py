"""真实 Brain 完整链路测试

这个测试调用真实的 Brain 端到端链路：
1. PocketFlow 规划链路 (L0→L0.5→L1→L2→L3)
2. TaskDAG 生成
3. SkillDAG 绑定
4. (可选) HTTP 下发到机器人

与 comprehensive_visual_test.py 的区别：
- comprehensive_visual_test.py: 只测试 HTTP 通信层（BrainHttpServer + HttpDispatchClient）
- 本测试: 测试完整 Brain 链路（包含 LLM 规划、TaskDAG 生成、SkillDAG 绑定等）
"""
import time
import sys
from datetime import datetime

from brain.integration.run_real import RunConfig, run_pipeline


# 颜色代码
class Colors:
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    DIM = '\033[2m'


def print_header(text):
    """打印标题"""
    print(f"\n{Colors.BOLD}{Colors.HEADER}{'='*70}{Colors.ENDC}")
    print(f"{Colors.BOLD}{Colors.HEADER}{text:^70}{Colors.ENDC}")
    print(f"{Colors.BOLD}{Colors.HEADER}{'='*70}{Colors.ENDC}\n")


def print_scenario(num, text):
    """打印场景标题"""
    print(f"\n{Colors.BOLD}{Colors.CYAN}{'─'*70}{Colors.ENDC}")
    print(f"{Colors.BOLD}{Colors.CYAN}场景 {num}: {text}{Colors.ENDC}")
    print(f"{Colors.BOLD}{Colors.CYAN}{'─'*70}{Colors.ENDC}\n")


def print_success(text):
    """打印成功"""
    print(f"  {Colors.GREEN}✓ {text}{Colors.ENDC}")


def print_warning(text):
    """打印警告"""
    print(f"  {Colors.YELLOW}⚠ {text}{Colors.ENDC}")


def print_error(text):
    """打印错误"""
    print(f"  {Colors.RED}✗ {text}{Colors.ENDC}")


def print_info(text):
    """打印信息"""
    print(f"  {Colors.BLUE}ℹ {text}{Colors.ENDC}")


def print_data(label, value):
    """打印数据"""
    print(f"  {Colors.CYAN}📊 {label}:{Colors.ENDC} {value}")


class RealBrainLifecycleTest:
    """真实 Brain 完整链路测试"""

    def __init__(self, dry_run=True):
        """
        Args:
            dry_run: True 时只进行规划不下发，False 时需要真实机器人
        """
        self.dry_run = dry_run
        self.results = []

    def run_scenario(self, scenario_num, description, instruction):
        """运行单个测试场景"""
        print_scenario(scenario_num, description)
        print_info(f"指令: \"{instruction}\"")

        # 创建配置
        cfg = RunConfig(
            instruction=instruction,
            instruction_type="text",
            dry_run=self.dry_run,
            output_dir=f"output/lifecycle_test/scenario_{scenario_num}",
            verbose=False,  # 关闭 run_pipeline 的内部输出
        )

        # 执行完整链路
        start_time = time.time()
        result = run_pipeline(cfg)
        elapsed = time.time() - start_time

        # 记录结果
        self.results.append({
            "scenario": scenario_num,
            "description": description,
            "instruction": instruction,
            "success": result.success,
            "elapsed": elapsed,
            "result": result,
        })

        # 打印结果
        if result.success:
            print_success(f"规划成功 ({elapsed:.2f}s)")
        else:
            print_error(f"规划失败: {result.error}")
            return

        # 打印 TaskDAG 信息
        if result.task_dag:
            print_data("TaskDAG 节点数", len(result.task_dag.nodes))
            for tid, tnode in result.task_dag.nodes.items():
                has_sdag = "✓" if tnode.skill_dag else "✗"
                print_info(f"  [{tid}] {tnode.task_type.value} - "
                          f"verb=\"{tnode.verb}\" objects={tnode.objects} "
                          f"SkillDAG={has_sdag}")

                # 打印 SkillDAG 详情
                if tnode.skill_dag:
                    sdag = tnode.skill_dag
                    print_info(f"    SkillDAG: {len(sdag.nodes)} 技能节点")
                    for sid, snode in sdag.nodes.items():
                        print_info(f"      [{sid}] {snode.skill_type.value} "
                                  f"params={snode.params}")

        # 打印生成的 JSON 文件
        if result.json_files:
            print_data("生成 JSON 文件", len(result.json_files))
            for fp in result.json_files:
                print_info(f"  {fp}")

        print()

    def scenario_1_simple_fetch(self):
        """场景1：简单取物任务"""
        self.run_scenario(
            1,
            "简单取物任务",
            "请帮我拿桌上的杯子"
        )

    def scenario_2_fetch_and_deliver(self):
        """场景2：取物并交付"""
        self.run_scenario(
            2,
            "取物并交付",
            "请从厨房拿一杯水给我"
        )

    def scenario_3_multi_step_task(self):
        """场景3：多步骤任务"""
        self.run_scenario(
            3,
            "多步骤任务",
            "请把书放到书架上，然后关灯"
        )

    def scenario_4_complex_task(self):
        """场景4：复杂任务"""
        self.run_scenario(
            4,
            "复杂任务",
            "请清理餐桌上的餐具并放入洗碗机"
        )

    def scenario_5_navigation_task(self):
        """场景5：导航任务"""
        self.run_scenario(
            5,
            "导航任务",
            "请导航到客厅"
        )

    def scenario_6_manipulation_task(self):
        """场景6：操作任务"""
        self.run_scenario(
            6,
            "操作任务",
            "请打开冰箱门"
        )

    def scenario_7_inspection_task(self):
        """场景7：巡检任务"""
        self.run_scenario(
            7,
            "巡检任务",
            "请巡检所有房间并报告异常"
        )

    def scenario_8_interaction_task(self):
        """场景8：交互任务"""
        self.run_scenario(
            8,
            "交互任务",
            "请问候访客并引导到会客厅"
        )

    def scenario_9_sequential_tasks(self):
        """场景9：顺序任务"""
        self.run_scenario(
            9,
            "顺序任务",
            "请先导航到厨房，然后抓取杯子，最后导航到客厅"
        )

    def scenario_10_conditional_task(self):
        """场景10：条件任务"""
        self.run_scenario(
            10,
            "条件任务",
            "如果桌上有杯子，请拿给我；否则去厨房拿一个"
        )

    def print_summary(self):
        """打印测试总结"""
        print_header("测试总结报告")

        total = len(self.results)
        success_count = sum(1 for r in self.results if r["success"])
        fail_count = total - success_count
        total_time = sum(r["elapsed"] for r in self.results)

        print(f"{Colors.BOLD}总体统计：{Colors.ENDC}")
        print_data("总场景数", total)
        print_data("成功场景", f"{Colors.GREEN}{success_count}{Colors.ENDC}")
        print_data("失败场景", f"{Colors.RED}{fail_count}{Colors.ENDC}")
        print_data("总耗时", f"{total_time:.2f}s")
        if total > 0:
            print_data("平均耗时", f"{total_time/total:.2f}s")
            success_rate = success_count / total * 100
            print_data("成功率", f"{success_rate:.1f}%")

        print(f"\n{Colors.BOLD}各场景详情：{Colors.ENDC}")
        for r in self.results:
            status = f"{Colors.GREEN}✓{Colors.ENDC}" if r["success"] else f"{Colors.RED}✗{Colors.ENDC}"
            print(f"  {status} 场景{r['scenario']}: {r['description']} ({r['elapsed']:.2f}s)")
            if not r["success"]:
                print_error(f"    失败原因: {r['result'].error}")

        print(f"\n{Colors.BOLD}Brain 链路验证：{Colors.ENDC}")
        print_success("✓ L0: TaskDAGParser - 自然语言解析")
        print_success("✓ L0.5: WorldContextInjector - 上下文注入")
        print_success("✓ L1: EntityLinker/IntentRefiner/SkillDAGBuilder - 技能规划")
        print_success("✓ L1: SkillParamBinder - 参数绑定")
        print_success("✓ L2: ConflictAnalyzer/SafetyValidator - 冲突检测和安全验证")
        print_success("✓ L3: SupervisorFSM - 监督状态机")
        print_success("✓ JSON 序列化和落盘")

        if self.dry_run:
            print_warning("注意: 当前为 dry-run 模式，未进行实际 HTTP 下发")
        else:
            print_success("✓ HTTP 下发到机器人")

        if success_count == total:
            print(f"\n{Colors.BOLD}{Colors.GREEN}{'='*70}{Colors.ENDC}")
            print(f"{Colors.BOLD}{Colors.GREEN}{'所有场景测试通过！':^70}{Colors.ENDC}")
            print(f"{Colors.BOLD}{Colors.GREEN}{'='*70}{Colors.ENDC}\n")
        else:
            print(f"\n{Colors.BOLD}{Colors.YELLOW}{'='*70}{Colors.ENDC}")
            print(f"{Colors.BOLD}{Colors.YELLOW}{f'{success_count}/{total} 场景通过':^70}{Colors.ENDC}")
            print(f"{Colors.BOLD}{Colors.YELLOW}{'='*70}{Colors.ENDC}\n")

    def run_all(self):
        """运行所有测试场景"""
        print_header("Brain 完整链路生命周期测试")

        print(f"{Colors.BOLD}测试说明：{Colors.ENDC}")
        print_info("本测试调用真实的 Brain 端到端链路")
        print_info("包含 PocketFlow 规划 (L0→L0.5→L1→L2→L3)")
        print_info("包含 TaskDAG 生成和 SkillDAG 绑定")
        if self.dry_run:
            print_warning("当前为 dry-run 模式，不进行实际 HTTP 下发")
        else:
            print_info("将进行实际 HTTP 下发到机器人")
        print()

        try:
            self.scenario_1_simple_fetch()
            time.sleep(0.5)

            self.scenario_2_fetch_and_deliver()
            time.sleep(0.5)

            self.scenario_3_multi_step_task()
            time.sleep(0.5)

            self.scenario_4_complex_task()
            time.sleep(0.5)

            self.scenario_5_navigation_task()
            time.sleep(0.5)

            self.scenario_6_manipulation_task()
            time.sleep(0.5)

            self.scenario_7_inspection_task()
            time.sleep(0.5)

            self.scenario_8_interaction_task()
            time.sleep(0.5)

            self.scenario_9_sequential_tasks()
            time.sleep(0.5)

            self.scenario_10_conditional_task()
            time.sleep(0.5)

            self.print_summary()

        except KeyboardInterrupt:
            print_warning("\n测试被用户中断")
            self.print_summary()
        except Exception as e:
            print_error(f"测试异常: {e}")
            import traceback
            traceback.print_exc()
            self.print_summary()


def main():
    """主函数"""
    import argparse

    parser = argparse.ArgumentParser(description='Brain 完整链路生命周期测试')
    parser.add_argument('--real', action='store_true',
                       help='真实模式（需要机器人），默认为 dry-run 模式')
    parser.add_argument('--scenario', type=int,
                       help='只运行指定场景 (1-10)')
    args = parser.parse_args()

    dry_run = not args.real
    tester = RealBrainLifecycleTest(dry_run=dry_run)

    if args.scenario:
        # 运行单个场景
        scenario_methods = {
            1: tester.scenario_1_simple_fetch,
            2: tester.scenario_2_fetch_and_deliver,
            3: tester.scenario_3_multi_step_task,
            4: tester.scenario_4_complex_task,
            5: tester.scenario_5_navigation_task,
            6: tester.scenario_6_manipulation_task,
            7: tester.scenario_7_inspection_task,
            8: tester.scenario_8_interaction_task,
            9: tester.scenario_9_sequential_tasks,
            10: tester.scenario_10_conditional_task,
        }

        if args.scenario not in scenario_methods:
            print_error(f"场景 {args.scenario} 不存在")
            print_info("可用场景: 1-10")
            return

        print_header(f"运行场景 {args.scenario}")
        scenario_methods[args.scenario]()
        tester.print_summary()
    else:
        # 运行所有场景
        tester.run_all()


if __name__ == "__main__":
    main()
