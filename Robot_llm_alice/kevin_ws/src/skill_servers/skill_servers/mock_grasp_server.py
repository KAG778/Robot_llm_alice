"""Mock Grasp Skill Server - 模拟抓取技能的各种场景

基于随机数（0-9）模拟10种真实抓取场景：
0. 完美抓取成功
1. 目标物体未检测到
2. 抓取位置计算失败
3. 机械臂运动学求解失败
4. 夹爪力度不足，物体滑落
5. 碰撞检测触发
6. 抓取超时
7. 夹爪传感器故障
8. 调整姿态后抓取成功
9. 抓取成功但位置偏移

使用方法：
1. 每次抓取请求会随机生成0-9的数字，对应不同场景
2. 可通过环境变量强制指定场景：export GRASP_SCENARIO=scenario_2
"""

from __future__ import annotations

import json
import os
import random
import time

import rclpy
from rclpy.action import ActionServer
from rclpy.node import Node

from task_interfaces.action import ExecuteSkill
from task_interfaces.msg import KeyValue


class MockGraspServer(Node):
    """Mock Grasp Skill Server - 模拟各种抓取场景"""

    def __init__(self):
        super().__init__('mock_grasp_skill_server')

        # ExecuteSkill action server
        self._action_server = ActionServer(
            self,
            ExecuteSkill,
            '/skill/Grasp/execute',
            self._execute_callback
        )

        # 从环境变量读取默认场景
        self.default_scenario = os.getenv('GRASP_SCENARIO', 'auto')
        self.get_logger().info(
            f'Mock Grasp Skill Server started on /skill/Grasp/execute '
            f'(scenario={self.default_scenario})'
        )

    def _execute_callback(self, goal_handle):
        """处理抓取请求，根据随机场景返回不同结果"""
        params = _keyvalues_to_dict(goal_handle.request.params)
        self.get_logger().info(f'Grasp goal received, params: {params}')

        # 解析 object_id 参数
        object_id = params.get('object_id')
        if object_id is None:
            return _abort(goal_handle, "Missing required param: 'object_id'")

        approach_angle = params.get('approach_angle', 0.0)
        grip_force = params.get('grip_force', 50.0)

        self.get_logger().info(f'Grasping object: {object_id} (angle={approach_angle}, force={grip_force})')

        # 确定场景（基于随机数0-9）
        scenario_num = self._determine_scenario()
        self.get_logger().info(f'Random scenario: {scenario_num}')

        # 根据场景返回结果
        return self._execute_scenario(goal_handle, scenario_num, object_id, approach_angle, grip_force)

    def _determine_scenario(self) -> int:
        """生成0-9的随机数来确定场景"""
        if self.default_scenario != 'auto':
            try:
                if self.default_scenario.startswith('scenario_'):
                    return int(self.default_scenario.split('_')[1])
                return int(self.default_scenario)
            except (ValueError, IndexError):
                self.get_logger().warn(
                    f'Invalid scenario format: {self.default_scenario}, using random'
                )

        return random.randint(0, 9)

    def _execute_scenario(self, goal_handle, scenario_num: int, object_id: str, approach_angle: float, grip_force: float):
        """根据场景编号执行对应场景"""
        scenarios = {
            0: self._scenario_0_perfect_success,
            1: self._scenario_1_object_not_detected,
            2: self._scenario_2_grasp_pose_failed,
            3: self._scenario_3_ik_solution_failed,
            4: self._scenario_4_object_slipped,
            5: self._scenario_5_collision_detected,
            6: self._scenario_6_timeout,
            7: self._scenario_7_gripper_sensor_fault,
            8: self._scenario_8_retry_success,
            9: self._scenario_9_success_with_offset,
        }

        scenario_func = scenarios.get(scenario_num)
        if scenario_func:
            return scenario_func(goal_handle, object_id, approach_angle, grip_force)
        else:
            self.get_logger().warn(f'Unknown scenario: {scenario_num}, using scenario 0')
            return self._scenario_0_perfect_success(goal_handle, object_id, approach_angle, grip_force)

    # ==================== 10种场景实现 ====================

    def _scenario_0_perfect_success(self, goal_handle, object_id: str, approach_angle: float, grip_force: float):
        """场景0: 完美抓取成功"""
        self.get_logger().info('✓ Scenario 0: Perfect grasp')
        self._publish_feedback(goal_handle, 'detecting_object', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'computing_grasp_pose', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'moving_to_pregrasp', 0.5)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'approaching', 0.7)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'grasping', 0.9)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'grasped', 1.0)

        result = ExecuteSkill.Result()
        result.success = True
        result.result_data = json.dumps({
            'grasped': True,
            'object_id': object_id,
            'grip_force_applied': grip_force,
            'grasp_quality': 0.95,
            'position_error': 0.002,
            'execution_time': 1.5
        })
        goal_handle.succeed()
        return result

    def _scenario_1_object_not_detected(self, goal_handle, object_id: str, approach_angle: float, grip_force: float):
        """场景1: 目标物体未检测到"""
        self.get_logger().warn('✗ Scenario 1: Object not detected')
        self._publish_feedback(goal_handle, 'detecting_object', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'object_not_found', 0.1)
        return _abort(goal_handle, f'目标物体 {object_id} 未在视野范围内检测到，可能被遮挡或已移除')

    def _scenario_2_grasp_pose_failed(self, goal_handle, object_id: str, approach_angle: float, grip_force: float):
        """场景2: 抓取位置计算失败"""
        self.get_logger().warn('✗ Scenario 2: Grasp pose computation failed')
        self._publish_feedback(goal_handle, 'detecting_object', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'computing_grasp_pose', 0.3)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'grasp_pose_failed', 0.3)
        return _abort(goal_handle, '无法计算有效的抓取姿态，物体形状不规则或表面特征不足')

    def _scenario_3_ik_solution_failed(self, goal_handle, object_id: str, approach_angle: float, grip_force: float):
        """场景3: 机械臂运动学求解失败"""
        self.get_logger().warn('✗ Scenario 3: IK solution failed')
        self._publish_feedback(goal_handle, 'detecting_object', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'computing_grasp_pose', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'solving_ik', 0.4)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'ik_failed', 0.4)
        return _abort(goal_handle, '逆运动学求解失败，目标位置超出机械臂工作空间或存在关节限位')

    def _scenario_4_object_slipped(self, goal_handle, object_id: str, approach_angle: float, grip_force: float):
        """场景4: 夹爪力度不足，物体滑落"""
        self.get_logger().warn('✗ Scenario 4: Object slipped')
        self._publish_feedback(goal_handle, 'detecting_object', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'computing_grasp_pose', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'moving_to_pregrasp', 0.5)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'approaching', 0.7)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'grasping', 0.9)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'object_slipped', 0.9)
        return _abort(goal_handle, f'物体从夹爪中滑落，当前力度{grip_force}N不足或物体表面过于光滑')

    def _scenario_5_collision_detected(self, goal_handle, object_id: str, approach_angle: float, grip_force: float):
        """场景5: 碰撞检测触发"""
        self.get_logger().warn('✗ Scenario 5: Collision detected')
        self._publish_feedback(goal_handle, 'detecting_object', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'computing_grasp_pose', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'moving_to_pregrasp', 0.5)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'collision_detected', 0.5)
        return _abort(goal_handle, '运动规划检测到潜在碰撞，周围环境存在障碍物')

    def _scenario_6_timeout(self, goal_handle, object_id: str, approach_angle: float, grip_force: float):
        """场景6: 抓取超时"""
        self.get_logger().warn('✗ Scenario 6: Grasp timeout')
        self._publish_feedback(goal_handle, 'detecting_object', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'computing_grasp_pose', 0.3)
        time.sleep(0.4)
        self._publish_feedback(goal_handle, 'moving_to_pregrasp', 0.5)
        time.sleep(0.4)
        self._publish_feedback(goal_handle, 'timeout', 0.6)
        return _abort(goal_handle, '抓取操作超时（>10秒），机械臂运动速度过慢或路径规划复杂')

    def _scenario_7_gripper_sensor_fault(self, goal_handle, object_id: str, approach_angle: float, grip_force: float):
        """场景7: 夹爪传感器故障"""
        self.get_logger().warn('✗ Scenario 7: Gripper sensor fault')
        self._publish_feedback(goal_handle, 'detecting_object', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'computing_grasp_pose', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'moving_to_pregrasp', 0.5)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'approaching', 0.7)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'sensor_fault', 0.7)
        return _abort(goal_handle, '夹爪力传感器读数异常，无法确认抓取状态')

    def _scenario_8_retry_success(self, goal_handle, object_id: str, approach_angle: float, grip_force: float):
        """场景8: 调整姿态后抓取成功"""
        self.get_logger().info('✓ Scenario 8: Success after retry')
        self._publish_feedback(goal_handle, 'detecting_object', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'computing_grasp_pose', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'moving_to_pregrasp', 0.4)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'collision_detected', 0.4)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'adjusting_approach', 0.4)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'moving_to_pregrasp', 0.6)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'approaching', 0.8)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'grasping', 0.95)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'grasped', 1.0)

        result = ExecuteSkill.Result()
        result.success = True
        result.result_data = json.dumps({
            'grasped': True,
            'object_id': object_id,
            'grip_force_applied': grip_force,
            'grasp_quality': 0.88,
            'position_error': 0.005,
            'execution_time': 2.3,
            'retry_count': 1,
            'note': '初次尝试检测到碰撞，调整接近角度后成功'
        })
        goal_handle.succeed()
        return result

    def _scenario_9_success_with_offset(self, goal_handle, object_id: str, approach_angle: float, grip_force: float):
        """场景9: 抓取成功但位置偏移"""
        self.get_logger().info('✓ Scenario 9: Success with offset')
        self._publish_feedback(goal_handle, 'detecting_object', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'computing_grasp_pose', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'moving_to_pregrasp', 0.5)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'approaching', 0.7)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'grasping', 0.9)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'grasped_with_offset', 1.0)

        result = ExecuteSkill.Result()
        result.success = True
        result.result_data = json.dumps({
            'grasped': True,
            'object_id': object_id,
            'grip_force_applied': grip_force,
            'grasp_quality': 0.75,
            'position_error': 0.015,
            'execution_time': 1.6,
            'note': '物体检测位置存在偏差，抓取点偏离中心约15mm'
        })
        goal_handle.succeed()
        return result

    def _publish_feedback(self, goal_handle, status: str, progress: float):
        """发布feedback的辅助方法"""
        fb = ExecuteSkill.Feedback()
        fb.status = status
        fb.progress = progress
        goal_handle.publish_feedback(fb)


# ==================== 工具函数 ====================

def _keyvalues_to_dict(kvs) -> dict:
    """KeyValue 列表转字典"""
    result = {}
    for kv in kvs:
        try:
            result[kv.key] = json.loads(kv.value)
        except (json.JSONDecodeError, ValueError):
            result[kv.key] = kv.value
    return result


def _abort(goal_handle, error_msg: str):
    """统一处理 abort 并返回失败结果"""
    goal_handle.abort()
    result = ExecuteSkill.Result()
    result.success = False
    result.error_message = error_msg
    return result


def main(args=None):
    rclpy.init(args=args)
    node = MockGraspServer()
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
