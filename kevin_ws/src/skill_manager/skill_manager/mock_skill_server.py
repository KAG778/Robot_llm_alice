#!/usr/bin/env python3
"""Mock技能服务器 - 用于测试skill_manager

模拟下层技能执行，支持配置失败场景。
通过顶部 FAILURE_CONFIG 控制各技能的失败行为。
"""

import rclpy
from rclpy.action import ActionServer
from rclpy.node import Node
from task_interfaces.action import ExecuteSkill
import time
import json
from typing import Dict, Tuple, Optional


# ══════════════════════════════════════════════════════
# 失败场景配置 — 按需修改此处
# ══════════════════════════════════════════════════════
#
# 格式:
#   "SkillName": {
#       "fail_times": N,        # 前 N 次失败，之后成功 (0 = 永远成功)
#       "severity": "minor",    # 失败级别: minor / major / critical
#       "error_msg": "...",     # 错误信息
#       "error_type": "...",    # 错误类型标识
#   }
#
# 示例场景:
#   全部成功:     FAILURE_CONFIG = {}
#   Nav minor 失败一次后恢复:  {"Nav": {"fail_times": 1, "severity": "minor", ...}}
#   Localize critical 直接废弃: {"Localize": {"fail_times": 1, "severity": "critical", ...}}

FAILURE_CONFIG: Dict[str, dict] = {
    # "Nav": {
    #     "fail_times": 1,
    #     "severity": "minor",
    #     "error_msg": "Server not available",
    #     "error_type": "connection_failed",
    # },
    # "Localize": {
    #     "fail_times": 1,
    #     "severity": "critical",
    #     "error_msg": "VLM detection failed: No camera images available",
    #     "error_type": "camera_offline",
    # },
}
# ══════════════════════════════════════════════════════


class MockSkillServer(Node):
    """模拟技能服务器，用于测试skill_manager"""

    def __init__(self):
        super().__init__('mock_skill_server')

        self.skill_behaviors = {
            'Nav': self._mock_move_to_point,
            'Localize': self._mock_detect_object,
            'Grasp': self._mock_grasp_object,
            'Talk': self._mock_talk,
            'ReleaseObjectSkill': self._mock_release_object,
        }

        # 各技能的执行次数计数（用于 fail_times 判断）
        self._attempt_counts: Dict[str, int] = {}

        # 为每个技能注册独立的 ActionServer，topic: /skill/{SkillName}/execute
        self._action_servers = {}
        for skill_name in self.skill_behaviors:
            topic = f'/skill/{skill_name}/execute'
            self._action_servers[skill_name] = ActionServer(
                self,
                ExecuteSkill,
                topic,
                self._execute_skill_callback,
            )
            self.get_logger().info(f'  ActionServer: {topic}')

        self.get_logger().info(f'Mock Skill Server started ({len(self._action_servers)} skills)')
        if FAILURE_CONFIG:
            self.get_logger().info(f'Failure config: {json.dumps(FAILURE_CONFIG, ensure_ascii=False)}')
        else:
            self.get_logger().info('Failure config: all skills succeed')

    def _should_fail(self, skill_name: str) -> Tuple[bool, Optional[dict]]:
        """判断本次执行是否应该失败，返回 (should_fail, config)"""
        cfg = FAILURE_CONFIG.get(skill_name)
        if not cfg:
            return False, None

        count = self._attempt_counts.get(skill_name, 0) + 1
        self._attempt_counts[skill_name] = count

        fail_times = cfg.get("fail_times", 0)
        if fail_times > 0 and count <= fail_times:
            return True, cfg

        return False, None

    def _execute_skill_callback(self, goal_handle):
        """处理技能执行请求"""
        skill_name = goal_handle.request.skill_name
        params = self._keyvalues_to_dict(goal_handle.request.params)

        self.get_logger().info('=' * 60)
        self.get_logger().info(f'Received skill: {skill_name}')
        self.get_logger().info(f'Params: {json.dumps(params, indent=2, ensure_ascii=False)}')

        # 发布 Feedback
        feedback_msg = ExecuteSkill.Feedback()
        feedback_msg.status = 'executing'
        feedback_msg.progress = 0.5
        goal_handle.publish_feedback(feedback_msg)

        # 优先检查失败配置
        should_fail, fail_cfg = self._should_fail(skill_name)
        if should_fail:
            attempt = self._attempt_counts.get(skill_name, 1)
            severity = fail_cfg.get("severity", "minor")
            error_msg = fail_cfg.get("error_msg", f"Mock failure: {skill_name}")
            error_type = fail_cfg.get("error_type", "mock_failure")
            self.get_logger().warning(
                f'✗ Skill MOCK FAIL: {skill_name}  '
                f'severity={severity}  attempt={attempt}  error={error_msg}'
            )
            result = ExecuteSkill.Result()
            result.success = False
            result.error_message = json.dumps({
                "error_type": error_type,
                "severity": severity,
                "message": error_msg,
            }, ensure_ascii=False)
            goal_handle.abort()
            return result

        # 查找技能处理函数
        handler = self.skill_behaviors.get(skill_name)
        if not handler:
            self.get_logger().error(f'Unknown skill: {skill_name}')
            result = ExecuteSkill.Result()
            result.success = False
            result.error_message = f"Skill '{skill_name}' not implemented in mock server"
            goal_handle.abort()
            return result

        # 执行模拟逻辑
        try:
            success, result_data, error_msg = handler(params)

            result = ExecuteSkill.Result()
            result.success = success
            result.result_data = json.dumps(result_data) if result_data else ''
            result.error_message = error_msg

            if success:
                self.get_logger().info(f'✓ Skill succeeded: {skill_name}')
                goal_handle.succeed()
            else:
                self.get_logger().warning(f'✗ Skill failed: {skill_name}  error={error_msg}')
                goal_handle.abort()

            return result

        except Exception as e:
            self.get_logger().error(f'Exception in skill execution: {e}')
            result = ExecuteSkill.Result()
            result.success = False
            result.error_message = str(e)
            goal_handle.abort()
            return result

    # ==================== Mock技能实现 ====================

    def _mock_move_to_point(self, params: dict) -> tuple:
        """模拟移动到点"""
        if 'target' not in params:
            return False, None, "Missing required parameter: 'target'"

        target = params['target']

        if isinstance(target, list):
            target_x = float(target[0])
            target_y = float(target[1])
            target_theta = float(target[2]) if len(target) > 2 else 0.0
        elif isinstance(target, str):
            if target.startswith("$"):
                self.get_logger().warning(f"Variable reference {target} not resolved, using (0, 0)")
                target_x, target_y, target_theta = 0.0, 0.0, 0.0
            else:
                try:
                    target_list = json.loads(target)
                    target_x = float(target_list[0])
                    target_y = float(target_list[1])
                    target_theta = float(target_list[2]) if len(target_list) > 2 else 0.0
                except Exception:
                    return False, None, f"Invalid target format: {target}"
        else:
            return False, None, f"Invalid target type: {type(target)}"

        self.get_logger().info(f'Moving to ({target_x}, {target_y}, {target_theta})')
        time.sleep(0.5)

        return True, {
            'reached': True,
            'final_x': target_x, 'final_y': target_y, 'final_theta': target_theta,
            'time_elapsed': 0.5,
        }, ""

    def _mock_detect_object(self, params: dict) -> tuple:
        """模拟物体检测"""
        if 'entity' not in params:
            return False, None, "Missing required parameter: 'entity'"

        entity = params['entity']
        self.get_logger().info(f'Detecting object: {entity}')
        time.sleep(0.3)

        if 'bbox' in params and 'distance_m' in params:
            result_data = {
                'entity': entity, 'detected': True,
                'bbox': params['bbox'], 'distance_m': params['distance_m'],
                'confidence': params.get('product_confidence', 0.9),
            }
        else:
            result_data = {
                'entity': entity, 'detected': True,
                'position': {'x': 1.5, 'y': 0.3, 'z': 0.8},
                'confidence': 0.92,
            }

        return True, result_data, ""

    def _mock_grasp_object(self, params: dict) -> tuple:
        """模拟抓取物体"""
        if 'bbox' not in params:
            return False, None, "bbox missing - localization required"

        self.get_logger().info(
            f'Grasping at bbox={params["bbox"]}  distance={params.get("distance_m", 0):.2f}m'
        )
        time.sleep(0.4)

        return True, {
            'grasped': True, 'bbox_used': params['bbox'],
            'distance_m': params.get('distance_m', 0.0),
            'grip_force': 25.0,
        }, ""

    def _mock_release_object(self, params: dict) -> tuple:
        """模拟释放物体"""
        self.get_logger().info('Releasing object')
        time.sleep(0.2)
        return True, {'released': True, 'gripper_open': True}, ""

    def _mock_talk(self, params: dict) -> tuple:
        """模拟 Talk 技能"""
        template_id = params.get('template_id')
        dynamic_template = params.get('dynamic_template')

        if template_id is None and dynamic_template is None:
            return True, {'spoken': False, 'message': 'No content to speak'}, ""

        if template_id is not None:
            self.get_logger().info(f'Talk: template_id={template_id}')
            time.sleep(0.3)
            return True, {'spoken': True, 'template_id': template_id, 'mode': 'fixed_template'}, ""

        preview = dynamic_template[:50] + '...' if len(dynamic_template) > 50 else dynamic_template
        self.get_logger().info(f'Talk: dynamic_template={preview}')
        time.sleep(0.5)
        return True, {'spoken': True, 'dynamic_template': dynamic_template, 'mode': 'streaming'}, ""

    # ==================== 工具方法 ====================

    @staticmethod
    def _keyvalues_to_dict(kvs) -> dict:
        result = {}
        for kv in kvs:
            try:
                result[kv.key] = json.loads(kv.value)
            except (json.JSONDecodeError, ValueError):
                result[kv.key] = kv.value
        return result


def main(args=None):
    rclpy.init(args=args)
    node = MockSkillServer()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
