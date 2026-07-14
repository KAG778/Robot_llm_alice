"""技能管理系统 - 支持技能队列、技能库、任务触发和重规划"""

from __future__ import annotations

import threading
import time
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
    """技能实例"""
    skill_id: str  # 唯一标识符 (例如: "skill_1", "skill_2")
    skill_type_id: int  # 技能类型ID (对应SKILL_DEFINITIONS中的ID)
    skill_name: str  # 技能名称
    params: dict[str, Any]  # 技能参数
    status: str = "pending"  # 状态: pending, running, completed, failed
    dependencies: list[str] = field(default_factory=list)  # 依赖的其他技能ID
    result: Any = None  # 执行结果
    error_message: str = ""  # 错误信息
    retry_count: int = 0  # 重试次数
    max_retries: int = 3  # 最大重试次数
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    execute_fn: Optional[Callable] = None  # 执行函数
    required_params: list[str] = field(default_factory=list)  # 必需参数列表


class SkillStatus(Enum):
    """技能状态枚举"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REPLANNING = "replanning"
    SUCCESS = "success"  # 用于execute_fn返回值
    FAILURE = "failure"  # 用于execute_fn返回值
    ERROR = "error"  # 用于execute_fn返回值


class SkillManager:
    """任务管理器 - 管理任务队列和执行"""

    def __init__(
        self,
        manager_id: str = "",
        logger: Optional[Any] = None
    ):
        """
        初始化SkillManager

        Args:
            manager_id: SkillManager实例的唯一ID
            logger: 日志记录器
        """
        self.manager_id = manager_id
        self.skills: dict[str, Skill] = {}  # 所有技能实例 (key: skill_id字符串)
        self.skill_queue: list[str] = []   # 技能队列(技能ID列表)
        self.current_skill_id: Optional[str] = None  # 当前正在执行的技能ID指针
        self.logger = logger
        self.executor_factory: Optional[Callable] = None  # 执行器工厂函数
        self._is_main_thread = threading.current_thread() is threading.main_thread()  # 缓存线程检查

        # 回调函数
        self.on_skill_completed: Optional[Callable[[Skill], None]] = None
        self.on_skill_failed: Optional[Callable[[Skill], None]] = None
        self.on_max_retries_exceeded: Optional[Callable[[Skill, Optional[str]], None]] = None

    def _initialize_skills_from_config(self, skills_config: list[dict[str, Any]]) -> None:
        """
        从配置列表初始化技能

        Args:
            skills_config: 技能配置列表，格式: [{"skill_id": 1, "params": {...}}, ...]
        """
        for idx, skill_config in enumerate(skills_config):
            skill_type_id = skill_config.get("skill_id")
            params = skill_config.get("params", {})

            if skill_type_id is None:
                self._log(f"Skill config at index {idx} missing 'skill_id'", level="error")
                continue

            # 获取技能定义
            skill_def = get_skill_definition(skill_type_id)
            if not skill_def:
                self._log(f"Unknown skill_id: {skill_type_id}", level="error")
                continue

            # 验证参数
            is_valid, error_msg = validate_skill_params(skill_type_id, params)
            if not is_valid:
                self._log(f"Invalid params for skill_id {skill_type_id}: {error_msg}", level="error")
                continue

            # 创建技能实例
            skill_instance_id = f"skill_{idx + 1}"  # 生成唯一的实例ID
            skill = Skill(
                skill_id=skill_instance_id,
                skill_type_id=skill_type_id,
                skill_name=skill_def.skill_name,
                params=params,
                required_params=skill_def.required_params
            )

            # 添加到技能字典和队列
            self.skills[skill_instance_id] = skill
            self.skill_queue.append(skill_instance_id)
            self._log(f"Initialized skill: {skill.skill_name} (ID: {skill_instance_id})")

    def set_task_sequence(self, skills_config: list[dict[str, Any]]) -> None:
        """
        设置完整任务序列（覆盖现有队列）

        Args:
            skills_config: 技能配置列表，格式: [{"skill_id": 1, "params": {...}}, ...]

        Example:
            manager.set_task_sequence([
                {"skill_id": 1, "params": {"target": [10, 20]}},
                {"skill_id": 2, "params": {"entity": "杯子"}}
            ])
        """
        # 清空现有队列和技能
        self.skills.clear()
        self.skill_queue.clear()
        self.current_skill_id = None

        self._log("Clearing existing task sequence")

        # 重新初始化技能序列
        self._initialize_skills_from_config(skills_config)

        self._log(f"Task sequence set: {len(self.skills)} skills loaded")

    def get_next_skill(self) -> Optional[Skill]:
        """获取下一个可执行的任务(检查依赖)"""
        for skill_id in self.skill_queue:
            skill = self.skills.get(skill_id)
            if skill and skill.status == "pending":
                # 额外检查：如果技能已达到最大重试次数，不再执行
                if skill.retry_count >= skill.max_retries:
                    self._log(
                        f"Skill {skill.skill_name} has reached max retries ({skill.retry_count}/{skill.max_retries}), "
                        f"marking as failed",
                        level="warning"
                    )
                    skill.status = "failed"
                    continue

                # 检查依赖是否都已完成
                if self._check_dependencies(skill):
                    return skill
        return None

    def _check_dependencies(self, skill: Skill) -> bool:
        """检查任务依赖（参数）是否满足"""
        for dep_id in skill.dependencies:
            dep_skill = self.skills.get(dep_id)
            if not dep_skill or dep_skill.status != "completed":
                return False
        return True

    def execute_next_skill(self) -> bool:
        """执行下一个任务"""
        skill = self.get_next_skill()
        if not skill:
            return False

        return self.execute_skill(skill)

    def execute_skill(self, skill: Skill) -> bool:
        """执行指定任务"""
        # 检查技能是否存在执行函数
        if not skill.execute_fn:
            self._log(f"Skill {skill.skill_name} doesn't have execute function", level="error")
            skill.status = "failed"
            skill.error_message = f"Skill '{skill.skill_name}' has no execute function"
            return False

        # 检查必需参数
        missing_params = [p for p in skill.required_params if p not in skill.params]
        if missing_params:
            skill.status = "failed"
            skill.error_message = f"Missing required parameters: {missing_params}"
            self._log(f"Skill {skill.skill_name} failed: {skill.error_message}", level="error")
            return False

        # 开始执行
        skill.status = "running"
        skill.started_at = time.time()
        self.current_skill_id = skill.skill_id  # 设置当前执行技能指针
        self._log(f"Executing skill: {skill.skill_name}")

        try:
            # 执行技能
            status, result = skill.execute_fn(**skill.params)

            if status == SkillStatus.SUCCESS:
                # 任务成功
                skill.status = "completed"
                skill.result = result
                skill.completed_at = time.time()
                self._log(f"Skill {skill.skill_name} completed successfully")

                # 触发完成回调
                if self.on_skill_completed:
                    self.on_skill_completed(skill)

            else:
                # 任务失败
                # 使用实际的错误消息，而不是通用的"Skill returned failure"
                error_msg = result if isinstance(result, str) and result else f"Skill returned {status.value}"
                self._handle_skill_failure(skill, error_msg)

        except Exception as e:
            # 执行异常
            self._handle_skill_failure(skill, str(e))

        finally:
            # 清理当前执行技能指针（仅当它仍然指向此技能时）
            if self.current_skill_id == skill.skill_id:
                self.current_skill_id = None

        return skill.status == "completed"

    def _handle_skill_failure(self, skill: Skill, error_msg: str, error_flag: Optional[str] = None) -> None:
        """
        处理任务失败

        Args:
            skill: 失败的技能
            error_msg: 错误消息
            error_flag: 错误标识（可选）
        """
        skill.error_message = error_msg
        skill.retry_count += 1

        self._log(f"Skill {skill.skill_name} failed: {error_msg} (attempt {skill.retry_count}/{skill.max_retries})")

        # 判断是否超过最大重试次数
        if skill.retry_count >= skill.max_retries:
            # 超过最大重试次数(3次),标记为失败
            skill.status = "failed"
            skill.completed_at = time.time()

            self._log(f"Skill {skill.skill_name} exceeded max retries ({skill.max_retries})", level="error")

            # 触发失败回调
            if self.on_skill_failed:
                self.on_skill_failed(skill)

            # 触发超过最大重试次数的回调(通知ROS2节点向8090发送重规划请求)
            if self.on_max_retries_exceeded:
                self.on_max_retries_exceeded(skill, error_flag)
            else:
                self._log("No on_max_retries_exceeded callback registered", level="warning")

        else:
            # 还有重试机会,立即应用重排策略
            self._log(f"Attempting to recover skill {skill.skill_name} with replan strategy")

            # 如果没有提供error_flag,尝试从error_message中提取
            if not error_flag and skill.error_message:
                error_flag = extract_error_flag(skill.error_message)

            # 获取重排策略
            strategy = None
            if error_flag:
                strategy = get_replan_strategy(skill.skill_type_id, error_flag)

            if strategy:
                self._log(f"Found replan strategy for error_flag '{error_flag}': {strategy.description}")
                # 应用重排策略
                skill.status = "replanning"
                self._apply_replan_strategy(skill, strategy)

                # 不在这里触发执行，由execute_skill方法的调用者处理
            else:
                # 如果没有找到策略,直接重试当前技能
                self._log(f"No replan strategy found for error_flag '{error_flag}', will retry directly")
                skill.status = "pending"
                skill.error_message = ""

                # 不在这里执行，由execute_skill方法的调用者处理

    def execute_all_skills(self) -> bool:
        """
        循环执行所有待执行的技能（避免递归调用）

        Returns:
            是否所有技能都成功完成
        """
        max_iterations = 100  # 防止无限循环的保护
        iteration = 0

        while iteration < max_iterations:
            iteration += 1
            next_skill = self.get_next_skill()
            if not next_skill:
                # 没有更多待执行的技能
                break

            self._log(f"Executing next skill: {next_skill.skill_name} (iteration {iteration})")
            success = self.execute_skill(next_skill)

            # 如果技能失败且状态不是 pending/replanning（即无法恢复），可能需要停止
            # 但根据当前逻辑，失败后会重试或应用策略，所以继续循环
            if not success and next_skill.status == "failed":
                self._log(f"Skill {next_skill.skill_name} failed permanently, stopping execution", level="warning")
                return False

        if iteration >= max_iterations:
            self._log(f"Execution stopped: reached max iterations ({max_iterations})", level="error")
            return False

        # 检查是否所有技能都已完成
        all_completed = all(
            skill.status == "completed"
            for skill in self.skills.values()
        )

        return all_completed

    def _apply_replan_strategy(self, failed_skill: Skill, strategy: ReplanStrategy) -> None:
        """
        应用重排策略

        Args:
            failed_skill: 失败的技能
            strategy: 重排策略
        """
        self._log(f"Applying replan strategy: {strategy.description}")

        # 找到失败技能在队列中的位置
        try:
            failed_skill_index = self.skill_queue.index(failed_skill.skill_id)
        except ValueError:
            self._log(f"Failed skill {failed_skill.skill_id} not found in queue", level="error")
            return

        # 执行每个重排动作
        for action in strategy.actions:
            self._execute_replan_action(failed_skill, action, failed_skill_index)

    def _execute_replan_action(
        self,
        failed_skill: Skill,
        action: ReplanAction,
        failed_skill_index: int
    ) -> None:
        """
        执行单个重排动作

        Args:
            failed_skill: 失败的技能
            action: 重排动作
            failed_skill_index: 失败技能在队列中的索引
        """
        if action.action_type == "insert_skill":
            self._action_insert_skill(action, failed_skill_index)

        elif action.action_type == "modify_param":
            self._action_modify_param(failed_skill, action)

        elif action.action_type == "cancel_skill":
            self._action_cancel_skill(action)

        elif action.action_type == "retry":
            self._action_retry(failed_skill, action)

        else:
            self._log(f"Unknown action type: {action.action_type}", level="warning")

    def _action_insert_skill(self, action: ReplanAction, reference_index: int) -> None:
        """
        插入新技能动作

        Args:
            action: 重排动作
            reference_index: 参考位置索引
        """
        if not action.target_skill_id:
            self._log("insert_skill action missing target_skill_id", level="error")
            return

        # 获取技能定义
        skill_def = get_skill_definition(action.target_skill_id)
        if not skill_def:
            self._log(f"Unknown skill_id: {action.target_skill_id}", level="error")
            return

        # 生成新的技能实例ID
        new_skill_id = f"replan_skill_{len(self.skills) + 1}"

        # 创建新技能实例
        new_skill = Skill(
            skill_id=new_skill_id,
            skill_type_id=action.target_skill_id,
            skill_name=skill_def.skill_name,
            params=action.params,
            required_params=skill_def.required_params
        )

        # 添加到技能字典
        self.skills[new_skill_id] = new_skill

        # 为新技能绑定执行函数
        if self.executor_factory:
            new_skill.execute_fn = self.executor_factory(new_skill.skill_name)
            self._log(f"Bound executor for inserted skill {new_skill.skill_name}")
        else:
            self._log("Warning: executor_factory not available, inserted skill may not execute", level="warning")

        # 根据插入位置插入到队列
        if action.insert_position == "before_current":
            insert_index = reference_index
        elif action.insert_position == "after_current":
            insert_index = reference_index + 1
        else:  # "end"
            insert_index = len(self.skill_queue)

        self.skill_queue.insert(insert_index, new_skill_id)
        self._log(f"Inserted skill {skill_def.skill_name} at position {insert_index}")

    def _action_modify_param(self, skill: Skill, action: ReplanAction) -> None:
        """
        修改技能参数动作

        Args:
            skill: 目标技能
            action: 重排动作
        """
        for key, value in action.params.items():
            # 支持嵌套参数修改 (例如: "vlm_config.confidence_threshold")
            if "." in key:
                keys = key.split(".")
                target = skill.params
                for k in keys[:-1]:
                    if k not in target:
                        target[k] = {}
                    target = target[k]
                target[keys[-1]] = value
                self._log(f"Modified nested param {key} = {value}")
            else:
                skill.params[key] = value
                self._log(f"Modified param {key} = {value}")

    def _action_cancel_skill(self, action: ReplanAction) -> None:
        """
        取消技能动作

        Args:
            action: 重排动作
        """
        skill_id = action.params.get("skill_id")
        if skill_id:
            self.cancel_skill(skill_id)
            self._log(f"Cancelled skill {skill_id}")

    def _action_retry(self, skill: Skill, action: ReplanAction) -> None:
        """
        重试技能动作

        Args:
            skill: 目标技能
            action: 重排动作
        """
        max_attempts = action.params.get("max_attempts", 1)
        delay = action.params.get("delay", 0)

        # 重置技能状态为pending以便重试
        skill.status = "pending"
        skill.error_message = ""
        # 关键：不重置retry_count！
        # retry_count应该累积，这样才能在策略重试多次后仍能达到max_retries

        # 如果提供了max_attempts，确保技能有足够的重试机会
        if max_attempts and skill.retry_count < skill.max_retries:
            remaining_retries = skill.max_retries - skill.retry_count
            if remaining_retries < max_attempts:
                # 扩展max_retries，但设置合理上限（最多10次）
                new_max_retries = min(skill.retry_count + max_attempts, 10)
                if new_max_retries > skill.max_retries:
                    self._log(f"Extending max_retries from {skill.max_retries} to {new_max_retries} for replan strategy")
                    skill.max_retries = new_max_retries

        # 延迟执行
        if delay > 0:
            time.sleep(delay)

        self._log(f"Skill {skill.skill_name} set to retry (max_attempts: {max_attempts}, current retry_count: {skill.retry_count}/{skill.max_retries})")

    def cancel_skill(self, skill_id: str) -> bool:
        """取消任务"""
        skill = self.skills.get(skill_id)
        if not skill:
            return False

        if skill.status in ["pending", "replanning"]:
            skill.status = "cancelled"
            self._log(f"Skill {skill.skill_name} cancelled")
            return True

        return False

    def _log(self, message: str, level: str = "info") -> None:
        """日志输出（线程安全）"""
        if self.logger and self._is_main_thread:
            # 在主线程中，安全使用ROS2 logger
            log_fn = getattr(self.logger, level, None)
            if log_fn:
                log_fn(message)
        else:
            # 没有logger或在子线程中，使用print
            prefix = f"[{self.manager_id}] " if self.manager_id else ""
            print(f"{prefix}[{level.upper()}] {message}")

    # ============= 新增：业务逻辑方法（供Node层调用）=============

    def process_task_message(self, task_id: str, skills_config: list[dict[str, Any]], executor_factory: Callable) -> bool:
        """
        处理任务消息（从HTTP/ROS2接收的消息）

        Args:
            task_id: 任务ID
            skills_config: 技能配置列表
            executor_factory: 执行器工厂函数，接收skill_name返回执行函数

        Returns:
            是否成功处理并启动任务
        """
        if not isinstance(skills_config, list) or not skills_config:
            self._log("Invalid or empty skills_config", level="error")
            return False

        # 保存executor_factory引用，用于后续动态插入技能时绑定
        self.executor_factory = executor_factory

        # 设置任务序列
        self.set_task_sequence(skills_config)
        self._log(f"Task {task_id} loaded with {len(self.skills)} skills")

        # 为每个技能绑定执行函数
        for skill_id, skill in self.skills.items():
            if not skill.execute_fn:
                skill.execute_fn = executor_factory(skill.skill_name)
                self._log(f"Bound executor for {skill.skill_name} (ID: {skill_id})")

        # 使用循环执行所有技能（避免递归）
        self._log("Starting task execution")
        return self.execute_all_skills()

    def build_skill_status_message(self, skill: Skill, status: str) -> dict[str, Any]:
        """
        构建技能状态消息

        Args:
            skill: 技能实例
            status: 状态 (completed/failed)

        Returns:
            状态消息字典
        """
        msg = {
            'skill_id': skill.skill_id,
            'skill_name': skill.skill_name,
            'status': status,
            'timestamp': time.time()
        }

        if status == 'failed' and skill.error_message:
            msg['error'] = skill.error_message

        return msg

    def build_skill_result_message(self, skill: Skill) -> dict[str, Any]:
        """
        构建技能结果消息

        Args:
            skill: 技能实例

        Returns:
            结果消息字典
        """
        msg = {
            'skill_id': skill.skill_id,
            'skill_name': skill.skill_name,
            'status': 'completed' if skill.status == 'completed' else 'failed'
        }

        if skill.status == 'completed':
            msg['result'] = skill.result
        else:
            msg['error'] = skill.error_message or 'Skill failed'

        return msg

    def build_replan_request(self, task_id: str, failed_skill: Skill, error_flag: Optional[str] = None) -> dict[str, Any]:
        """
        构建重规划请求数据

        Args:
            task_id: 任务ID
            failed_skill: 失败的技能
            error_flag: 错误标识

        Returns:
            重规划请求数据字典
        """
        return {
            'task_id': task_id,
            'failed_skill': {
                'skill_id': failed_skill.skill_id,
                'skill_type_id': failed_skill.skill_type_id,
                'skill_name': failed_skill.skill_name,
                'params': failed_skill.params,
                'retry_count': failed_skill.retry_count
            },
            'error_flag': error_flag,
            'error_message': failed_skill.error_message,
            'timestamp': time.time()
        }