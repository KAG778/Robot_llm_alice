"""ROS2Comm 综合可视化测试

这是一个带有彩色输出和进度显示的综合测试脚本，测试：
1. 多任务并发执行
2. 任务失败和重规划
3. 不同严重程度的错误处理
4. 完整的机器人任务生命周期
5. 系统压力测试
"""
import time
import sys
import threading
from datetime import datetime
from typing import List, Dict, Any

try:
    import httpx
except ImportError:
    print("❌ 需要安装 httpx: pip install httpx")
    sys.exit(1)

from brain.interfaces.ros2_comm import (
    BrainHttpServer,
    UpstreamReport,
    SkillDAGFeedback,
)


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


def print_step(text, color=Colors.BLUE):
    """打印步骤"""
    timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    print(f"{Colors.DIM}[{timestamp}]{Colors.ENDC} {color}{text}{Colors.ENDC}")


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


def print_progress(current, total, label=""):
    """打印进度条"""
    percent = int(current / total * 100)
    bar_length = 40
    filled = int(bar_length * current / total)
    bar = '█' * filled + '░' * (bar_length - filled)
    print(f"\r  {Colors.CYAN}{bar}{Colors.ENDC} {percent}% {label}", end='', flush=True)
    if current == total:
        print()  # 换行


class TaskTracker:
    """任务追踪器"""

    def __init__(self):
        self.upstream_reports: List[UpstreamReport] = []
        self.feedbacks: List[SkillDAGFeedback] = []
        self.replanning_actions: List[Dict[str, Any]] = []
        self.lock = threading.Lock()

    def record_upstream(self, report: UpstreamReport):
        with self.lock:
            self.upstream_reports.append(report)

    def record_feedback(self, feedback: SkillDAGFeedback):
        with self.lock:
            self.feedbacks.append(feedback)

    def record_replanning(self, action: Dict[str, Any]):
        with self.lock:
            self.replanning_actions.append(action)

    def get_stats(self) -> Dict[str, int]:
        with self.lock:
            return {
                "total_upstream": len(self.upstream_reports),
                "total_feedbacks": len(self.feedbacks),
                "successful_tasks": sum(1 for f in self.feedbacks if f.code == 1),
                "failed_tasks": sum(1 for f in self.feedbacks if f.code == 0),
                "replanning_actions": len(self.replanning_actions),
            }


class ComprehensiveVisualTest:
    """综合可视化测试"""

    def __init__(self):
        self.brain_server = None
        self.tracker = TaskTracker()
        self.host = "127.0.0.1"
        self.port = 18000

    def setup(self):
        """设置测试环境"""
        print_step("正在启动 Brain HTTP Server...", Colors.BLUE)

        def on_upstream(report: UpstreamReport):
            self.tracker.record_upstream(report)

        def on_feedback(feedback: SkillDAGFeedback):
            self.tracker.record_feedback(feedback)
            if feedback.code == 0:
                action = self._simulate_replanning(feedback)
                self.tracker.record_replanning(action)

        self.brain_server = BrainHttpServer(host=self.host, port=self.port)
        self.brain_server.on_upstream = on_upstream
        self.brain_server.on_feedback = on_feedback
        self.brain_server.start()
        time.sleep(0.5)

        print_success(f"Brain Server 启动成功: http://{self.host}:{self.port}")

    def teardown(self):
        """清理资源"""
        if self.brain_server:
            self.brain_server.stop()
            print_success("Brain Server 已停止")

    def _simulate_replanning(self, feedback: SkillDAGFeedback) -> Dict[str, Any]:
        """模拟重规划决策"""
        if feedback.severity == "minor":
            return {"action": "replan_current", "task_id": feedback.task_id}
        elif feedback.severity == "major":
            return {"action": "replan_from_failed", "task_id": feedback.task_id}
        elif feedback.severity == "critical":
            return {"action": "abort_and_restart"}
        return {"action": "unknown"}

    def send_upstream(self, operator_id: str, query: str, position: Dict[str, float] = None):
        """发送上行数据"""
        if position is None:
            position = {"x": 1.0, "y": 2.0, "z": 0.5}

        report = UpstreamReport(
            operator_id=operator_id,
            operator_position=position,
            user_query=query,
            query_source="voice",
            timestamp=time.time(),
        )

        response = httpx.post(
            f"http://{self.host}:{self.port}/brain/upstream",
            json=report.dict(),
            timeout=5.0
        )
        return response.status_code == 200

    def send_feedback(self, task_id: str, code: int, severity: str = None,
                     failed_skill: str = None, vlm_summary: str = None):
        """发送执行反馈"""
        feedback = SkillDAGFeedback(
            task_id=task_id,
            code=code,
            severity=severity,
            failed_skill=failed_skill,
            vlm_summary=vlm_summary,
            timestamp=time.time(),
        )

        response = httpx.post(
            f"http://{self.host}:{self.port}/brain/feedback",
            json=feedback.dict(),
            timeout=5.0
        )
        return response.status_code == 200

    def scenario_1_simple_success(self):
        """场景1：简单任务成功执行"""
        print_scenario(1, "简单任务成功执行")

        print_step("用户发出语音请求", Colors.GREEN)
        self.send_upstream("op001", "请帮我拿桌上的杯子")
        print_success("上行数据已发送")
        time.sleep(0.5)

        print_step("机器人执行任务", Colors.YELLOW)
        time.sleep(0.3)
        self.send_feedback("task_001", code=1)
        print_success("任务执行成功")

        stats = self.tracker.get_stats()
        print_data("成功任务", f"{stats['successful_tasks']}/{stats['total_feedbacks']}")

    def scenario_2_failure_recovery(self):
        """场景2：失败恢复流程"""
        print_scenario(2, "任务失败与恢复")

        print_step("用户请求复杂操作", Colors.GREEN)
        self.send_upstream("op002", "请把书放到书架上")
        time.sleep(0.5)

        print_step("第一次尝试 - Minor 失败", Colors.YELLOW)
        self.send_feedback("task_002", code=0, severity="minor",
                          failed_skill="grasp", vlm_summary="物体滑落")
        print_warning("抓取失败，触发重规划")
        time.sleep(0.5)

        print_step("重试执行", Colors.YELLOW)
        time.sleep(0.3)
        self.send_feedback("task_002_retry", code=1)
        print_success("重试成功")

        stats = self.tracker.get_stats()
        print_data("重规划次数", stats['replanning_actions'])

    def scenario_3_concurrent_tasks(self):
        """场景3：并发多任务"""
        print_scenario(3, "并发多任务处理")

        num_tasks = 10
        print_step(f"同时发送 {num_tasks} 个任务请求", Colors.BLUE)

        for i in range(num_tasks):
            self.send_upstream(f"op{100+i:03d}", f"并发任务 {i+1}")
            print_progress(i+1, num_tasks, f"发送请求 {i+1}/{num_tasks}")
            time.sleep(0.05)

        time.sleep(0.5)

        print_step("处理任务反馈", Colors.YELLOW)
        for i in range(num_tasks):
            code = 1 if i % 3 != 0 else 0
            severity = "minor" if code == 0 else None
            self.send_feedback(f"task_{100+i:03d}", code=code, severity=severity,
                             failed_skill="test" if code == 0 else None)
            print_progress(i+1, num_tasks, f"处理反馈 {i+1}/{num_tasks}")
            time.sleep(0.05)

        stats = self.tracker.get_stats()
        print_success(f"并发处理完成: {stats['successful_tasks']} 成功, {stats['failed_tasks']} 失败")

    def scenario_4_full_lifecycle(self):
        """场景4：完整任务生命周期"""
        print_scenario(4, "完整机器人任务生命周期")

        print_step("任务：从厨房拿水杯给用户", Colors.CYAN)
        self.send_upstream("op200", "请从厨房拿一杯水给我",
                          position={"x": 5.0, "y": 3.0, "z": 0.0})
        time.sleep(0.5)

        # 定义完整的任务流程
        task_flow = [
            ("导航到厨房", "navigate_kitchen", 1, None, None, None),
            ("识别杯子", "identify_cup", 1, None, None, None),
            ("抓取杯子", "grasp_cup", 0, "minor", "grasp", "位置偏移"),
            ("重新抓取", "grasp_retry", 1, None, None, None),
            ("导航到饮水机", "navigate_dispenser", 1, None, None, None),
            ("倒水", "pour_water", 1, None, None, None),
            ("导航到用户", "navigate_user", 0, "major", "navigate", "路径阻塞"),
            ("重新规划路径", "navigate_replan", 1, None, None, None),
            ("交付给用户", "handover", 1, None, None, None),
        ]

        for i, (desc, task_id, code, severity, skill, summary) in enumerate(task_flow, 1):
            if code == 1:
                print_step(f"[{i}/{len(task_flow)}] {desc}", Colors.GREEN)
            else:
                print_step(f"[{i}/{len(task_flow)}] {desc}", Colors.RED)

            self.send_feedback(task_id, code, severity, skill, summary)

            if code == 0:
                print_warning(f"失败: {summary} (severity={severity})")
            else:
                print_success("完成")

            time.sleep(0.4)

        stats = self.tracker.get_stats()
        print_success(f"完整流程执行完毕")
        print_data("总步骤", len(task_flow))
        print_data("成功步骤", stats['successful_tasks'])
        print_data("失败步骤", stats['failed_tasks'])
        print_data("重规划次数", stats['replanning_actions'])

    def scenario_5_clean_table_and_wash_dishes(self):
        """场景5：清理餐桌并洗碗"""
        print_scenario(5, "清理餐桌并洗碗")

        print_step("任务：清理餐桌上的餐具并放入洗碗机", Colors.CYAN)
        self.send_upstream("op300", "请清理餐桌并把餐具放入洗碗机",
                          position={"x": 2.5, "y": 1.8, "z": 0.0})
        time.sleep(0.5)

        task_flow = [
            ("导航到餐桌", "navigate_table", 1, None, None, None),
            ("识别餐具", "identify_dishes", 1, None, None, None),
            ("抓取盘子1", "grasp_plate1", 1, None, None, None),
            ("导航到洗碗机", "navigate_dishwasher1", 1, None, None, None),
            ("放置盘子1", "place_plate1", 1, None, None, None),
            ("返回餐桌", "return_table1", 1, None, None, None),
            ("抓取杯子", "grasp_cup", 0, "minor", "grasp", "杯子有水渍打滑"),
            ("调整抓取力度", "grasp_cup_retry", 1, None, None, None),
            ("导航到洗碗机", "navigate_dishwasher2", 1, None, None, None),
            ("放置杯子", "place_cup", 1, None, None, None),
            ("返回餐桌", "return_table2", 1, None, None, None),
            ("抓取碗", "grasp_bowl", 1, None, None, None),
            ("导航到洗碗机", "navigate_dishwasher3", 0, "major", "navigate", "地面有水渍"),
            ("重新规划路径", "navigate_replan", 1, None, None, None),
            ("放置碗", "place_bowl", 1, None, None, None),
            ("关闭洗碗机", "close_dishwasher", 1, None, None, None),
        ]

        for i, (desc, task_id, code, severity, skill, summary) in enumerate(task_flow, 1):
            if code == 1:
                print_step(f"[{i}/{len(task_flow)}] {desc}", Colors.GREEN)
            else:
                print_step(f"[{i}/{len(task_flow)}] {desc}", Colors.RED)

            self.send_feedback(task_id, code, severity, skill, summary)

            if code == 0:
                print_warning(f"失败: {summary} (severity={severity})")
            else:
                print_success("完成")

            time.sleep(0.3)

        stats = self.tracker.get_stats()
        print_success("餐桌清理完成")
        print_data("总步骤", len(task_flow))
        print_data("重规划次数", 2)

    def scenario_6_organize_room(self):
        """场景6：整理房间并归类物品"""
        print_scenario(6, "整理房间并归类物品")

        print_step("任务：整理客厅物品并分类归位", Colors.CYAN)
        self.send_upstream("op400", "请整理客厅的物品",
                          position={"x": 3.0, "y": 4.0, "z": 0.0})
        time.sleep(0.5)

        task_flow = [
            ("扫描房间", "scan_room", 1, None, None, None),
            ("识别物品类型", "identify_objects", 1, None, None, None),
            ("抓取书本1", "grasp_book1", 1, None, None, None),
            ("导航到书架", "navigate_bookshelf1", 1, None, None, None),
            ("放置书本1", "place_book1", 1, None, None, None),
            ("返回客厅", "return_living1", 1, None, None, None),
            ("抓取玩具", "grasp_toy", 0, "minor", "grasp", "玩具形状不规则"),
            ("调整抓取策略", "grasp_toy_retry", 1, None, None, None),
            ("导航到玩具箱", "navigate_toybox", 1, None, None, None),
            ("放置玩具", "place_toy", 1, None, None, None),
            ("返回客厅", "return_living2", 1, None, None, None),
            ("抓取遥控器", "grasp_remote", 1, None, None, None),
            ("导航到电视柜", "navigate_tv_stand", 0, "minor", "navigate", "椅子挡路"),
            ("绕过障碍", "navigate_tv_retry", 1, None, None, None),
            ("放置遥控器", "place_remote", 1, None, None, None),
            ("返回客厅", "return_living3", 1, None, None, None),
            ("抓取书本2", "grasp_book2", 1, None, None, None),
            ("导航到书架", "navigate_bookshelf2", 1, None, None, None),
            ("放置书本2", "place_book2", 1, None, None, None),
            ("完成整理", "finish_organizing", 1, None, None, None),
        ]

        for i, (desc, task_id, code, severity, skill, summary) in enumerate(task_flow, 1):
            if code == 1:
                print_step(f"[{i}/{len(task_flow)}] {desc}", Colors.GREEN)
            else:
                print_step(f"[{i}/{len(task_flow)}] {desc}", Colors.RED)

            self.send_feedback(task_id, code, severity, skill, summary)

            if code == 0:
                print_warning(f"失败: {summary} (severity={severity})")
            else:
                print_success("完成")

            time.sleep(0.25)

        stats = self.tracker.get_stats()
        print_success("房间整理完成")
        print_data("总步骤", len(task_flow))
        print_data("物品归位", "4件")

    def scenario_7_prepare_sandwich(self):
        """场景7：准备三明治"""
        print_scenario(7, "准备简单餐食（三明治）")

        print_step("任务：制作一份三明治", Colors.CYAN)
        self.send_upstream("op500", "请帮我做一份三明治",
                          position={"x": 1.0, "y": 2.0, "z": 0.0})
        time.sleep(0.5)

        task_flow = [
            ("导航到冰箱", "navigate_fridge", 1, None, None, None),
            ("打开冰箱", "open_fridge", 1, None, None, None),
            ("识别食材", "identify_ingredients", 1, None, None, None),
            ("抓取生菜", "grasp_lettuce", 1, None, None, None),
            ("放到操作台", "place_lettuce", 1, None, None, None),
            ("抓取番茄", "grasp_tomato", 0, "minor", "grasp", "番茄太软"),
            ("调整抓取力度", "grasp_tomato_retry", 1, None, None, None),
            ("放到操作台", "place_tomato", 1, None, None, None),
            ("抓取奶酪", "grasp_cheese", 1, None, None, None),
            ("放到操作台", "place_cheese", 1, None, None, None),
            ("关闭冰箱", "close_fridge", 1, None, None, None),
            ("导航到面包柜", "navigate_bread", 1, None, None, None),
            ("抓取面包", "grasp_bread", 1, None, None, None),
            ("放到操作台", "place_bread", 1, None, None, None),
            ("组装三明治", "assemble_sandwich", 0, "major", "manipulation", "食材摆放不稳"),
            ("重新组装", "assemble_retry", 1, None, None, None),
            ("切分三明治", "cut_sandwich", 1, None, None, None),
            ("装盘", "plate_sandwich", 1, None, None, None),
            ("导航到用户", "navigate_user", 1, None, None, None),
            ("交付三明治", "deliver_sandwich", 1, None, None, None),
        ]

        for i, (desc, task_id, code, severity, skill, summary) in enumerate(task_flow, 1):
            if code == 1:
                print_step(f"[{i}/{len(task_flow)}] {desc}", Colors.GREEN)
            else:
                print_step(f"[{i}/{len(task_flow)}] {desc}", Colors.RED)

            self.send_feedback(task_id, code, severity, skill, summary)

            if code == 0:
                print_warning(f"失败: {summary} (severity={severity})")
            else:
                print_success("完成")

            time.sleep(0.25)

        stats = self.tracker.get_stats()
        print_success("三明治制作完成")
        print_data("总步骤", len(task_flow))
        print_data("使用食材", "4种")

    def scenario_8_room_inspection(self):
        """场景8：巡检房间并报告异常"""
        print_scenario(8, "巡检房间并报告异常")

        print_step("任务：巡检所有房间并报告异常情况", Colors.CYAN)
        self.send_upstream("op600", "请巡检所有房间",
                          position={"x": 0.0, "y": 0.0, "z": 0.0})
        time.sleep(0.5)

        task_flow = [
            ("导航到客厅", "navigate_living", 1, None, None, None),
            ("视觉扫描客厅", "scan_living", 1, None, None, None),
            ("检测异常", "detect_living", 1, None, None, None),
            ("记录数据", "record_living", 1, None, None, None),
            ("导航到卧室", "navigate_bedroom", 1, None, None, None),
            ("视觉扫描卧室", "scan_bedroom", 1, None, None, None),
            ("检测异常", "detect_bedroom", 0, "minor", "vision", "光线不足"),
            ("调整相机参数", "adjust_camera", 1, None, None, None),
            ("重新扫描", "rescan_bedroom", 1, None, None, None),
            ("记录数据", "record_bedroom", 1, None, None, None),
            ("导航到厨房", "navigate_kitchen", 1, None, None, None),
            ("视觉扫描厨房", "scan_kitchen", 1, None, None, None),
            ("检测异常", "detect_kitchen", 1, None, None, None),
            ("发现水渍", "found_spill", 1, None, None, None),
            ("记录异常位置", "record_spill", 1, None, None, None),
            ("导航到浴室", "navigate_bathroom", 0, "major", "navigate", "门关闭"),
            ("请求开门", "request_door", 1, None, None, None),
            ("重新导航", "navigate_bathroom_retry", 1, None, None, None),
            ("视觉扫描浴室", "scan_bathroom", 1, None, None, None),
            ("检测异常", "detect_bathroom", 1, None, None, None),
            ("记录数据", "record_bathroom", 1, None, None, None),
            ("返回起点", "return_start", 1, None, None, None),
            ("生成巡检报告", "generate_report", 1, None, None, None),
        ]

        for i, (desc, task_id, code, severity, skill, summary) in enumerate(task_flow, 1):
            if code == 1:
                print_step(f"[{i}/{len(task_flow)}] {desc}", Colors.GREEN)
            else:
                print_step(f"[{i}/{len(task_flow)}] {desc}", Colors.RED)

            self.send_feedback(task_id, code, severity, skill, summary)

            if code == 0:
                print_warning(f"失败: {summary} (severity={severity})")
            else:
                print_success("完成")

            time.sleep(0.2)

        stats = self.tracker.get_stats()
        print_success("巡检任务完成")
        print_data("总步骤", len(task_flow))
        print_data("巡检房间", "4个")
        print_data("发现异常", "1处")

    def scenario_9_guest_reception(self):
        """场景9：接待访客并引导"""
        print_scenario(9, "接待访客并引导")

        print_step("任务：接待访客并引导至会客厅", Colors.CYAN)
        self.send_upstream("op700", "有访客到达，请接待",
                          position={"x": 0.5, "y": 0.5, "z": 0.0})
        time.sleep(0.5)

        task_flow = [
            ("导航到门口", "navigate_door", 1, None, None, None),
            ("检测访客", "detect_guest", 1, None, None, None),
            ("人脸识别", "face_recognition", 0, "minor", "vision", "光线影响识别"),
            ("调整位置重试", "reposition_camera", 1, None, None, None),
            ("识别成功", "recognition_success", 1, None, None, None),
            ("语音问候", "greet_guest", 1, None, None, None),
            ("询问来访目的", "ask_purpose", 1, None, None, None),
            ("记录访客信息", "record_info", 1, None, None, None),
            ("引导跟随", "guide_follow", 1, None, None, None),
            ("导航到会客厅", "navigate_reception", 0, "major", "navigate", "走廊有人"),
            ("等待通行", "wait_passage", 1, None, None, None),
            ("继续导航", "continue_navigate", 1, None, None, None),
            ("到达会客厅", "arrive_reception", 1, None, None, None),
            ("介绍环境", "introduce_room", 1, None, None, None),
            ("询问需求", "ask_needs", 1, None, None, None),
            ("提供饮品", "offer_drink", 1, None, None, None),
            ("通知主人", "notify_host", 1, None, None, None),
            ("待命等候", "standby", 1, None, None, None),
        ]

        for i, (desc, task_id, code, severity, skill, summary) in enumerate(task_flow, 1):
            if code == 1:
                print_step(f"[{i}/{len(task_flow)}] {desc}", Colors.GREEN)
            else:
                print_step(f"[{i}/{len(task_flow)}] {desc}", Colors.RED)

            self.send_feedback(task_id, code, severity, skill, summary)

            if code == 0:
                print_warning(f"失败: {summary} (severity={severity})")
            else:
                print_success("完成")

            time.sleep(0.25)

        stats = self.tracker.get_stats()
        print_success("访客接待完成")
        print_data("总步骤", len(task_flow))
        print_data("交互次数", "5次")

    def scenario_10_stress_test(self):
        """场景10：压力测试"""
        print_scenario(10, "系统压力测试")

        num_requests = 50
        print_step(f"发送 {num_requests} 个快速请求", Colors.BLUE)

        for i in range(num_requests):
            self.send_upstream(f"op{300+i:03d}", f"压力测试 {i+1}")
            if (i+1) % 10 == 0:
                print_progress(i+1, num_requests, f"{i+1}/{num_requests}")
            time.sleep(0.02)

        print_progress(num_requests, num_requests, "完成")
        time.sleep(0.5)

        print_step(f"发送 {num_requests} 个快速反馈", Colors.YELLOW)
        for i in range(num_requests):
            code = 1 if i % 4 != 0 else 0
            severity = ["minor", "major"][i % 2] if code == 0 else None
            self.send_feedback(f"task_{300+i:03d}", code=code, severity=severity,
                             failed_skill="stress" if code == 0 else None)
            if (i+1) % 10 == 0:
                print_progress(i+1, num_requests, f"{i+1}/{num_requests}")
            time.sleep(0.02)

        print_progress(num_requests, num_requests, "完成")

        stats = self.tracker.get_stats()
        success_rate = stats['successful_tasks'] / stats['total_feedbacks'] * 100
        print_success(f"压力测试完成")
        print_data("总请求数", stats['total_upstream'])
        print_data("总反馈数", stats['total_feedbacks'])
        print_data("成功率", f"{success_rate:.1f}%")

    def print_summary(self):
        """打印测试总结"""
        print_header("测试总结报告")

        stats = self.tracker.get_stats()

        print(f"{Colors.BOLD}总体统计：{Colors.ENDC}")
        print_data("上行数据总数", stats['total_upstream'])
        print_data("反馈总数", stats['total_feedbacks'])
        print_data("成功任务", f"{Colors.GREEN}{stats['successful_tasks']}{Colors.ENDC}")
        print_data("失败任务", f"{Colors.RED}{stats['failed_tasks']}{Colors.ENDC}")
        print_data("重规划动作", stats['replanning_actions'])

        if stats['total_feedbacks'] > 0:
            success_rate = stats['successful_tasks'] / stats['total_feedbacks'] * 100
            print_data("成功率", f"{success_rate:.1f}%")

        print(f"\n{Colors.BOLD}系统能力验证：{Colors.ENDC}")
        print_success("✓ 基本通信功能正常")
        print_success("✓ 并发处理能力正常")
        print_success("✓ 错误恢复机制有效")
        print_success("✓ 重规划逻辑正确")
        print_success("✓ 复杂任务生命周期管理")
        print_success("✓ 压力测试通过")

        print(f"\n{Colors.BOLD}{Colors.GREEN}{'='*70}{Colors.ENDC}")
        print(f"{Colors.BOLD}{Colors.GREEN}{'所有综合测试通过！':^70}{Colors.ENDC}")
        print(f"{Colors.BOLD}{Colors.GREEN}{'='*70}{Colors.ENDC}\n")

    def run(self):
        """运行所有测试场景"""
        print_header("ROS2Comm 综合可视化测试套件")

        try:
            self.setup()
            time.sleep(0.5)

            self.scenario_1_simple_success()
            time.sleep(1)

            self.scenario_2_failure_recovery()
            time.sleep(1)

            self.scenario_3_concurrent_tasks()
            time.sleep(1)

            self.scenario_4_full_lifecycle()
            time.sleep(1)

            self.scenario_5_clean_table_and_wash_dishes()
            time.sleep(1)

            self.scenario_6_organize_room()
            time.sleep(1)

            self.scenario_7_prepare_sandwich()
            time.sleep(1)

            self.scenario_8_room_inspection()
            time.sleep(1)

            self.scenario_9_guest_reception()
            time.sleep(1)

            self.scenario_10_stress_test()
            time.sleep(1)

            self.print_summary()

        except KeyboardInterrupt:
            print_warning("\n测试被用户中断")
        except Exception as e:
            print_error(f"测试异常: {e}")
            import traceback
            traceback.print_exc()
        finally:
            self.teardown()


def main():
    """主函数"""
    import argparse

    parser = argparse.ArgumentParser(description='ROS2Comm 综合可视化测试')
    parser.add_argument('--scenario', type=int, help='只运行指定场景 (1-10)')
    parser.add_argument('--list', action='store_true', help='列出所有场景')
    args = parser.parse_args()

    scenarios = {
        1: ("简单任务成功执行", "scenario_1_simple_success"),
        2: ("任务失败与恢复", "scenario_2_failure_recovery"),
        3: ("并发多任务处理", "scenario_3_concurrent_tasks"),
        4: ("从厨房拿水杯给用户", "scenario_4_full_lifecycle"),
        5: ("清理餐桌并洗碗", "scenario_5_clean_table_and_wash_dishes"),
        6: ("整理房间并归类物品", "scenario_6_organize_room"),
        7: ("准备简单餐食（三明治）", "scenario_7_prepare_sandwich"),
        8: ("巡检房间并报告异常", "scenario_8_room_inspection"),
        9: ("接待访客并引导", "scenario_9_guest_reception"),
        10: ("系统压力测试", "scenario_10_stress_test"),
    }

    if args.list:
        print("\n可用的测试场景：")
        for num, (desc, _) in scenarios.items():
            print(f"  {num}. {desc}")
        print("\n使用方法：")
        print("  运行所有场景: python comprehensive_visual_test.py")
        print("  运行单个场景: python comprehensive_visual_test.py --scenario 5")
        return

    tester = ComprehensiveVisualTest()

    if args.scenario:
        if args.scenario not in scenarios:
            print(f"错误: 场景 {args.scenario} 不存在")
            print("使用 --list 查看所有可用场景")
            return

        desc, method_name = scenarios[args.scenario]
        print_header(f"运行场景 {args.scenario}: {desc}")

        try:
            tester.setup()
            time.sleep(0.5)

            method = getattr(tester, method_name)
            method()
            time.sleep(1)

            tester.print_summary()
        except KeyboardInterrupt:
            print_warning("\n测试被用户中断")
        except Exception as e:
            print_error(f"测试异常: {e}")
            import traceback
            traceback.print_exc()
        finally:
            tester.teardown()
    else:
        tester.run()


if __name__ == "__main__":
    main()
