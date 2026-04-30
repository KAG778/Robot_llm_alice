"""技能管理系统 - 支持技能队列、技能库、任务触发和重规划"""

from __future__ import annotations

import threading
import time
import ast
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional

from .utils.rules import (
    get_skill_definition,
    validate_skill_params,
    get_replan_strategy,
    extract_error_flag,
    ReplanAction,
    ReplanStrategy
)


@dataclass
class Skill:
    """技能实例数据类"""
    skill_id: str
    skill_type_id: int
    skill_name: str
    params: dict[str, Any]
    status: str = "pending"
    dependencies: list[str] = field(default_factory=list)
    result: Any = None
    error_message: str = ""
    retry_count: int = 0
    max_retries: int = 3
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    execute_fn: Optional[Callable] = None
    required_params: list[str] = field(default_factory=list)
    # 新增：重试历史记录
    retry_history: list[dict[str, Any]] = field(default_factory=list)


class SkillStatus(Enum):
    """技能状态枚举"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REPLANNING = "replanning"
    SUCCESS = "success"
    FAILURE = "failure"
    ERROR = "error"


class SkillManager:
    """任务管理器 - 管理任务队列和执行"""

    def __init__(self, manager_id: str = "", logger: Optional[Any] = None):
        """初始化技能管理器

        Args:
            manager_id: 管理器唯一标识符
            logger: 日志记录器实例（可选）
        """
        self.manager_id = manager_id
        self.skills: dict[str, Skill] = {}  # 存储所有技能实例，键为技能ID
        self.skill_queue: list[str] = []  # 技能执行队列，存储技能ID的顺序                       n  n
        self.current_skill_id: Optional[str] = None  # 当前正在执行的技能ID
        self.logger = logger  # 日志记录器
        self.executor_factory: Optional[Callable] = None  # 技能执行器工厂函数
        self._is_main_thread = threading.current_thread() is threading.main_thread()  # 是否在主线程中
        self.task_failed: bool = False  # 任务是否已失败标志

        # 回调函数：技能完成时触发
        self.on_skill_completed: Optional[Callable[[Skill], None]] = None
        # 回调函数：技能失败时触发
        self.on_skill_failed: Optional[Callable[[Skill], None]] = None
        # 回调函数：超过最大重试次数时触发
        self.on_max_retries_exceeded: Optional[Callable[[Skill, Optional[str]], None]] = None
        # 回调函数：向8090发送任务失败消息
        self.on_task_failure: Optional[Callable[[str], None]] = None
        # 回调函数：所有任务完成时触发
        self.on_task_completed: Optional[Callable[[str], None]] = None

    def _initialize_skills_from_config(self, skills_config: list[dict[str, Any]]) -> None:
        """从配置列表初始化技能实例

        Args:
            skills_config: 技能配置列表，每个元素包含skill_id、params和dependencies
        """
        for idx, skill_config in enumerate(skills_config):
            skill_type_id = skill_config.get("skill_id")  # 技能类型ID
            params = skill_config.get("params", {})  # 技能参数
            dependencies = skill_config.get("dependencies", [])  # 依赖的技能ID列表

            # 检查必需的skill_id字段
            if skill_type_id is None:
                self._log(f"Skill config {idx} missing skill_id", "error")
                continue

            # 获取技能定义（从规则库）
            skill_def = get_skill_definition(skill_type_id)
            if not skill_def:
                self._log(f"Unknown skill_id: {skill_type_id}", "error")
                continue

            # 验证技能参数是否符合要求
            valid, err = validate_skill_params(skill_type_id, params)
            if not valid:
                self._log(f"Invalid params: {err}", "error")
                # 上层JSON配置参数缺失，直接上报 brain 并终止
                error_message = f"技能参数缺失: {err}"
                self.task_failed = True
                if self.on_task_failure:
                    self.on_task_failure({
                        "error_message": error_message,
                        "failed_skill": "initialization",
                        "skill_id": None,
                        "skill_type_id": skill_type_id,
                        "error_type": "invalid_params",
                        "retry_history": [],
                        "suggested_action": "replan_all",
                    })
                return  # 立即终止任务初始化

            # 创建技能实例
            sid = f"skill_{idx + 1}"
            skill = Skill(
                skill_id=sid,
                skill_type_id=skill_type_id,
                skill_name=skill_def.skill_name,
                params=params,
                required_params=skill_def.required_params,
                dependencies=dependencies
            )
            self.skills[sid] = skill  # 添加到技能字典
            self.skill_queue.append(sid)  # 添加到执行队列
            self._log(f"Initialized {skill.skill_name} ({sid})")

    def set_task_sequence(self, skills_config: list[dict[str, Any]]) -> None:
        """设置任务序列，清空现有技能并重新初始化

        Args:
            skills_config: 技能配置列表
        """
        self.skills.clear()  # 清空现有技能
        self.skill_queue.clear()  # 清空队列
        self.current_skill_id = None  # 重置当前技能
        self.task_failed = False  # 重置任务失败标志
        self._initialize_skills_from_config(skills_config)  # 从配置初始化新技能

    def get_next_skill(self) -> Optional[Skill]:
        """获取下一个可执行的技能

        Returns:
            下一个待执行的技能实例，如果没有则返回None

        规则：
            1. 状态必须为pending
            2. 未超过最大重试次数
            3. 所有依赖项已完成
        """
        for sid in self.skill_queue:
            skill = self.skills.get(sid)
            # 跳过不存在或非pending状态的技能
            if not skill or skill.status != "pending":
                continue
            # 检查是否超过最大重试次数
            if skill.retry_count >= skill.max_retries:
                skill.status = "failed"
                continue
            # 检查依赖项是否全部完成
            if self._check_dependencies(skill):
                return skill
        return None

    def _check_dependencies(self, skill: Skill) -> bool:
        """检查技能的所有依赖项是否已完成

        Args:
            skill: 要检查的技能实例

        Returns:
            True表示所有依赖已完成，False表示存在未完成的依赖
        """
        for dep_id in skill.dependencies:
            dep = self.skills.get(dep_id)
            if not dep or dep.status != "completed":
                return False
        return True

    def _parse_param_placeholders(self, skill: Skill) -> Optional[dict[str, Any]]:
        """解析参数中的占位符，将前一个技能的结果填充到当前参数中

        Args:
            skill: 要解析参数的技能实例

        Returns:
            解析后的参数字典，解析失败则返回None

        支持的占位符格式：
            $prev_result.field_name - 引用前一个完成技能的结果字段

        自动参数合并：
            如果当前技能的optional_params中的参数在当前params中不存在，
            但在前一个技能的结果中存在，则自动合并这些参数
        """
        parsed_params = skill.params.copy()

        # 获取前一个已完成的技能
        prev_skill = self._get_prev_completed_skill(skill)

        # 1. 处理占位符（$prev_result.xxx）
        for key, value in list(parsed_params.items()):
            # 只处理以"$prev_result."开头的字符串参数
            if not isinstance(value, str) or not value.startswith("$prev_result."):
                continue

            if not prev_skill:
                self._log(f"No previous completed skill for {skill.skill_name}", "error")
                return None

            # 解析占位符路径（如：prev_result.bbox.x）
            parts = value.lstrip("$").split(".")
            if len(parts) < 2 or parts[0] != "prev_result":
                self._log(f"Invalid placeholder: {value}", "error")
                return None

            # 从前一个技能的结果中提取字段值
            res = prev_skill.result
            for p in parts[1:]:
                if isinstance(res, dict) and p in res:
                    res = res[p]
                else:
                    self._log(f"Field {p} not found in result", "error")
                    return None

            # 根据参数键名自动转换类型
            if isinstance(res, str):
                try:
                    if "distance" in key:
                        res = float(res)
                    elif "bbox" in key:
                        res = ast.literal_eval(res)
                    elif "confidence" in key:
                        res = float(res)
                except:
                    pass
            parsed_params[key] = res
            self._log(f"Replaced placeholder {value} → {res}")

        # 2. 自动从前一个技能的结果中合并参数（针对Grasp等技能）
        if prev_skill and isinstance(prev_skill.result, dict):
            # 获取技能定义以查看optional_params
            from .utils.rules import get_skill_definition
            skill_def = get_skill_definition(skill.skill_type_id)

            if skill_def and hasattr(skill_def, 'optional_params'):
                # 遍历可选参数，如果当前参数中没有，但前一个结果中有，则自动合并
                for param_name in skill_def.optional_params:
                    if param_name not in parsed_params and param_name in prev_skill.result:
                        parsed_params[param_name] = prev_skill.result[param_name]
                        self._log(f"Auto-merged param '{param_name}' from previous skill result: {prev_skill.result[param_name]}")

        return parsed_params

    def _get_prev_completed_skill(self, current_skill: Skill) -> Optional[Skill]:
        """获取当前技能之前最近一个已完成的技能

        Args:
            current_skill: 当前技能实例

        Returns:
            前一个已完成的技能实例，没有则返回None
        """
        try:
            # 找到当前技能在队列中的位置
            idx = self.skill_queue.index(current_skill.skill_id)
            # 从当前位置向前遍历
            for i in range(idx-1, -1, -1):
                s = self.skills.get(self.skill_queue[i])
                if s and s.status == "completed":
                    return s
        except:
            pass
        return None

    def execute_next_skill(self) -> bool:
        """执行队列中下一个可执行的技能

        Returns:
            True表示执行成功，False表示无可执行技能或执行失败
        """
        skill = self.get_next_skill()
        return self.execute_skill(skill) if skill else False

    def execute_skill(self, skill: Skill) -> bool:
        """执行指定的技能

        Args:
            skill: 要执行的技能实例

        Returns:
            True表示执行成功，False表示执行失败

        执行流程：
            1. 检查执行函数是否存在
            2. 验证必需参数是否完整
            3. 解析参数占位符
            4. 执行技能并处理结果
            5. 触发相应的回调函数
        """
        # 检查是否有执行函数
        if not skill.execute_fn:
            self._handle_skill_failure(skill, "No execute function")
            return False

        # 检查必需参数是否都存在
        missing = [p for p in skill.required_params if p not in skill.params]
        if missing:
            self._handle_skill_failure(skill, f"Missing params: {missing}")
            return False

        # 解析参数占位符
        parsed = self._parse_param_placeholders(skill)
        if parsed is None:
            self._handle_skill_failure(skill, "Parse param failed")
            return False

        # 更新技能状态为运行中
        skill.status = "running"
        skill.started_at = time.time()
        self.current_skill_id = skill.skill_id

        try:
            # 调用技能执行函数
            status, result = skill.execute_fn(**parsed)
            if status == SkillStatus.SUCCESS:
                # 执行成功
                skill.status = "completed"
                skill.result = result
                skill.completed_at = time.time()
                if self.on_skill_completed:
                    self.on_skill_completed(skill)
            else:
                # 执行失败
                err = result if isinstance(result, str) else f"Status {status.value}"
                self._handle_skill_failure(skill, err)
        except Exception as e:
            # 捕获异常
            self._handle_skill_failure(skill, str(e))
        finally:
            # 清理当前技能ID
            if self.current_skill_id == skill.skill_id:
                self.current_skill_id = None
        return skill.status == "completed"

    def _handle_skill_failure(self, skill: Skill, error_msg: str):
        """处理技能执行失败的情况

        Args:
            skill: 失败的技能实例
            error_msg: 错误信息

        处理流程：
            1. 提取错误标识，查找匹配的策略
            2. 如果策略要求立即上报，直接上报 brain
            3. 记录重试历史
            4. 检查是否达到策略定义的最大重试次数
            5. 达到上限则上报 brain，否则应用重排策略继续重试
        """
        skill.error_message = error_msg
        self._log(f"Skill failed: {skill.skill_name} → {error_msg}", "warn")

        # 提取错误标识并查找策略
        from .utils.rules import extract_error_flag, get_replan_strategy
        error_flag = extract_error_flag(error_msg)
        strategy = get_replan_strategy(skill.skill_type_id, error_flag) if error_flag else None

        # 如果找到策略且要求立即上报
        if strategy and strategy.escalate_immediately:
            self._log(f"Strategy requires immediate escalation: {strategy.description}", "warn")
            self._send_task_failure_to_brain(skill, error_flag, strategy.suggested_action)
            skill.status = "failed"
            skill.completed_at = time.time()
            if self.on_skill_failed:
                self.on_skill_failed(skill)
            return

        # 增加重试计数
        skill.retry_count += 1
        self._log(f"Retry {skill.retry_count}")

        # 记录重试历史
        skill.retry_history.append({
            "attempt": skill.retry_count,
            "error_flag": error_flag,
            "error_message": error_msg,
            "timestamp": time.time(),
            "strategy": strategy.description if strategy else None
        })

        # 确定最大重试次数（策略定义 > Skill 默认）
        max_retries = strategy.max_local_retries if strategy else skill.max_retries

        # 如果达到最大重试次数
        if skill.retry_count >= max_retries:
            self._log(f"Max retries ({max_retries}) reached", "error")
            skill.status = "failed"
            skill.completed_at = time.time()

            # 上报 brain
            suggested_action = strategy.suggested_action if strategy else None
            self._send_task_failure_to_brain(skill, error_flag, suggested_action)

            if self.on_skill_failed:
                self.on_skill_failed(skill)
            return

        # 尝试应用重规划策略
        if strategy:
            self._apply_replan_strategy(skill, strategy)

        # 重置状态以便重试
        skill.status = "pending"
        skill.error_message = ""

    def execute_all_skills(self) -> bool:
        """执行队列中所有技能直到全部完成或失败

        Returns:
            True表示所有技能都成功完成，False表示存在失败或超时

        执行逻辑：
            1. 循环获取下一个可执行技能
            2. 如果没有可执行技能，检查是否全部完成
            3. 执行技能并处理结果
            4. 如果技能永久失败（超过重试次数），返回False
            5. 达到最大迭代次数视为超时
        """
        # 如果任务已失败，直接返回
        if self.task_failed:
            self._log("Task already failed, skipping execution", "error")
            return False

        max_iter = 200  # 最大迭代次数，防止无限循环
        iteration = 0
        all_done = False

        while iteration < max_iter:
            iteration += 1

            # 检查任务是否已失败
            if self.task_failed:
                self._log("Task failed during execution, stopping", "error")
                return False

            skill = self.get_next_skill()

            # 如果没有可执行的技能
            if not skill:
                # 检查是否所有技能都已完成
                all_done = all(s.status == "completed" for s in self.skills.values())
                if all_done:
                    self._log("✅ All skills completed!", "info")
                    # 触发任务完成回调
                    if self.on_task_completed:
                        self.on_task_completed("All skills completed successfully")
                    break
                time.sleep(0.5)  # 等待一段时间后继续检查
                continue

            # 执行技能
            self._log(f"▶️ Run: {skill.skill_name} ({skill.skill_id})", "info")
            ok = self.execute_skill(skill)

            # 如果技能永久失败（超过最大重试次数）
            if not ok and skill.status == "failed" and skill.retry_count >= skill.max_retries:
                self._log(f"❌ {skill.skill_name} failed permanently", "error")
                return False

            time.sleep(0.2)  # 短暂延迟，避免过于频繁的执行

        # 检查是否超时
        if iteration >= max_iter:
            self._log("❌ Max iterations reached", "error")
            return False
        return all_done

    def _apply_replan_strategy(self, failed_skill: Skill, strategy: ReplanStrategy):
        """应用重规划策略

        Args:
            failed_skill: 失败的技能实例
            strategy: 重规划策略对象，包含一系列重规划动作
        """
        try:
            # 获取失败技能在队列中的索引位置
            idx = self.skill_queue.index(failed_skill.skill_id)
        except:
            failed_skill.status = "failed"
            return
        # 依次执行重规划动作
        for a in strategy.actions:
            self._execute_replan_action(failed_skill, a, idx)

    def _execute_replan_action(self, failed_skill, action, idx):
        """执行单个重规划动作

        Args:
            failed_skill: 失败的技能实例
            action: 重规划动作对象
            idx: 失败技能在队列中的索引

        支持的动作类型：
            - insert_skill: 插入新技能
            - modify_param: 修改技能参数
            - cancel_skill: 取消技能
            - retry: 重试技能
        """
        if action.action_type == "insert_skill":
            self._action_insert_skill(action, idx)
        elif action.action_type == "modify_param":
            self._action_modify_param(failed_skill, action)
        elif action.action_type == "cancel_skill":
            self._action_cancel_skill(action)
        elif action.action_type == "retry":
            self._action_retry(failed_skill, action)

    def _action_insert_skill(self, action, ref_idx):
        """插入新技能到队列中

        Args:
            action: 插入动作对象，包含目标技能ID、参数和插入位置
            ref_idx: 参考索引位置（通常是失败技能的位置）
        """
        if not action.target_skill_id:
            return
        # 获取技能定义
        sdef = get_skill_definition(action.target_skill_id)
        if not sdef:
            return
        # 创建新技能实例
        new_id = f"replan_{len(self.skills)+1}"
        ns = Skill(
            skill_id=new_id,
            skill_type_id=action.target_skill_id,
            skill_name=sdef.skill_name,
            params=action.params,
            required_params=sdef.required_params
        )
        self.skills[new_id] = ns
        # 设置执行函数
        if self.executor_factory:
            ns.execute_fn = self.executor_factory(ns.skill_name)

        # 根据插入位置添加到队列
        if action.insert_position == "before_current":
            self.skill_queue.insert(ref_idx, new_id)
        elif action.insert_position == "after_current":
            self.skill_queue.insert(ref_idx+1, new_id)
        else:
            self.skill_queue.append(new_id)

    def _action_modify_param(self, skill, action):
        """修改技能参数

        Args:
            skill: 要修改的技能实例
            action: 修改动作对象，包含要修改的参数键值对

        支持嵌套参数修改（使用点号分隔，如"position.x"）
        """
        for k, v in action.params.items():
            if "." in k:
                # 处理嵌套参数（如：position.x）
                ks = k.split(".")
                cur = skill.params
                for p in ks[:-1]:
                    if p not in cur:
                        cur[p] = {}
                    cur = cur[p]
                cur[ks[-1]] = v
            else:
                # 处理顶层参数
                skill.params[k] = v

    def _action_cancel_skill(self, action):
        """取消指定的技能

        Args:
            action: 取消动作对象，参数中包含要取消的技能ID
        """
        sid = action.params.get("skill_id")
        if sid:
            self.cancel_skill(sid)

    def _action_retry(self, skill, action):
        """重试技能

        Args:
            skill: 要重试的技能实例
            action: 重试动作对象，参数中可包含延迟时间
        """
        delay = action.params.get("delay", 0)
        skill.status = "pending"
        skill.error_message = ""
        if delay > 0:
            time.sleep(delay)  # 延迟后再重试

    def cancel_skill(self, skill_id):
        """取消指定ID的技能

        Args:
            skill_id: 要取消的技能ID

        Returns:
            True表示取消成功，False表示技能不存在或无法取消

        注意：只能取消pending或replanning状态的技能
        """
        s = self.skills.get(skill_id)
        if not s:
            return False
        # 只能取消未执行或重规划中的技能
        if s.status in ["pending", "replanning"]:
            s.status = "cancelled"
            return True
        return False

    def _log(self, msg, level="info"):
        """记录日志信息

        Args:
            msg: 日志消息
            level: 日志级别，可选值：info, warn, error, debug
        """
        if self.logger:
            try:
                log = self.logger.get_child("sm")
                if level == "info":
                    log.info(msg)
                elif level == "warn":
                    log.warn(msg)
                elif level == "error":
                    log.error(msg)
                elif level == "debug":
                    log.debug(msg)
                else:
                    log.info(msg)
            except:
                # 如果日志记录失败，回退到标准输出
                print(f"[skill_manager] {msg}")
        else:
            # 如果没有日志记录器，使用标准输出
            print(f"[skill_manager] {msg}")

    def process_task_message(self, task_id: str, skills_config: list[dict], executor_factory):
        """处理任务消息，初始化并执行技能序列

        Args:
            task_id: 任务唯一标识符
            skills_config: 技能配置列表
            executor_factory: 执行器工厂函数，用于创建技能执行函数

        Returns:
            True表示所有技能执行成功，False表示失败或配置为空
        """
        if not skills_config:
            return False
        self.executor_factory = executor_factory
        self.set_task_sequence(skills_config)

        # 如果初始化过程中任务已失败，直接返回
        if self.task_failed:
            return False

        # 为每个技能设置执行函数
        for sid, s in self.skills.items():
            if not s.execute_fn:
                s.execute_fn = executor_factory(s.skill_name)
        return self.execute_all_skills()

    def build_skill_status_message(self, skill, status):
        """构建技能状态消息

        Args:
            skill: 技能实例
            status: 技能状态

        Returns:
            包含技能状态信息的字典
        """
        return {
            "skill_id": skill.skill_id,
            "skill_name": skill.skill_name,
            "status": status,
            "timestamp": time.time(),
            "error": skill.error_message if status == "failed" else None
        }

    def build_skill_result_message(self, skill):
        """构建技能结果消息

        Args:
            skill: 技能实例

        Returns:
            包含技能执行结果的字典
        """
        return {
            "skill_id": skill.skill_id,
            "skill_name": skill.skill_name,
            "status": "completed" if skill.status == "completed" else "failed",
            "result": skill.result if skill.status == "completed" else None,
            "error": skill.error_message if skill.status != "completed" else None
        }

    def build_replan_request(self, task_id, failed_skill, error_flag=None):
        """构建重规划请求消息

        Args:
            task_id: 任务ID
            failed_skill: 失败的技能实例
            error_flag: 错误标志（可选）

        Returns:
            包含重规划请求信息的字典
        """
        return {
            "task_id": task_id,
            "failed_skill": {
                "skill_id": failed_skill.skill_id,
                "skill_type_id": failed_skill.skill_type_id,
                "skill_name": failed_skill.skill_name,
                "params": failed_skill.params,
                "retry_count": failed_skill.retry_count
            },
            "error_flag": error_flag,
            "error_message": failed_skill.error_message,
            "timestamp": time.time()
        }

    def _send_task_failure_to_brain(self, failed_skill: Skill, error_flag: Optional[str], suggested_action: Optional[str]):
        """向上层 brain 发送任务失败消息

        Args:
            failed_skill: 失败的技能实例
            error_flag: 错误标识
            suggested_action: 建议的恢复动作（来自策略定义）
        """
        # 构建详细的错误消息
        error_message = (
            f"技能执行失败: {failed_skill.skill_name} (skill_id={failed_skill.skill_id}), "
            f"错误类型: {error_flag or 'unknown'}, "
            f"错误信息: {failed_skill.error_message}, "
            f"重试次数: {failed_skill.retry_count}"
        )

        self._log(f"Task failure: {error_message}", "error")

        # 设置任务失败标志
        self.task_failed = True

        # 通过回调函数发送失败消息到上层 brain
        if self.on_task_failure:
            # 传递完整的失败信息
            _action_to_severity = {
                "replan_current": "minor",
                "replan_downstream": "major",
                "replan_all": "critical",
            }
            severity = _action_to_severity.get(suggested_action, "minor")
            failure_info = {
                "error_message": error_message,
                "failed_skill": failed_skill.skill_name,
                "skill_id": failed_skill.skill_id,
                "skill_type_id": failed_skill.skill_type_id,
                "error_type": error_flag,
                "retry_history": failed_skill.retry_history,
                "suggested_action": suggested_action,
                "severity": severity,
            }
            self.on_task_failure(failure_info)
