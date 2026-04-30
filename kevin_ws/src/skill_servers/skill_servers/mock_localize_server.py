"""Mock Localize Skill Server - 模拟定位技能的各种场景

基于随机数（0-9）模拟10种真实定位场景：
0. 完美定位成功
1. 传感器数据不足
2. 地图匹配失败
3. 粒子滤波发散
4. GPS信号丢失
5. 里程计漂移过大
6. 环境特征不明显
7. 传感器标定错误
8. 重定位后成功
9. 定位成功但置信度低

使用方法：
1. 每次定位请求会随机生成0-9的数字，对应不同场景
2. 可通过环境变量强制指定场景：export LOCALIZE_SCENARIO=scenario_2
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


class MockLocalizeServer(Node):
    """Mock Localize Skill Server - 模拟各种定位场景"""

    def __init__(self):
        super().__init__('mock_localize_skill_server')

        # ExecuteSkill action server
        self._action_server = ActionServer(
            self,
            ExecuteSkill,
            '/skill/Localize/execute',
            self._execute_callback
        )

        # 从环境变量读取默认场景
        self.default_scenario = os.getenv('LOCALIZE_SCENARIO', 'auto')
        self.get_logger().info(
            f'Mock Localize Skill Server started on /skill/Localize/execute '
            f'(scenario={self.default_scenario})'
        )

    def _execute_callback(self, goal_handle):
        """处理定位请求，根据随机场景返回不同结果"""
        params = _keyvalues_to_dict(goal_handle.request.params)
        self.get_logger().info(f'Localize goal received, params: {params}')

        # 解析 initial_pose 参数（可选）
        initial_pose = params.get('initial_pose')
        map_name = params.get('map_name', 'default_map')
        use_gps = params.get('use_gps', True)

        if initial_pose:
            self.get_logger().info(f'Localizing with initial pose: {initial_pose}')
        else:
            self.get_logger().info('Localizing without initial pose (global localization)')

        # 确定场景（基于随机数0-9）
        scenario_num = self._determine_scenario()
        self.get_logger().info(f'Random scenario: {scenario_num}')

        # 根据场景返回结果
        return self._execute_scenario(goal_handle, scenario_num, initial_pose, map_name, use_gps)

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

    def _execute_scenario(self, goal_handle, scenario_num: int, initial_pose, map_name: str, use_gps: bool):
        """根据场景编号执行对应场景"""
        scenarios = {
            0: self._scenario_0_perfect_success,
            1: self._scenario_1_insufficient_sensor_data,
            2: self._scenario_2_map_matching_failed,
            3: self._scenario_3_particle_filter_diverged,
            4: self._scenario_4_gps_signal_lost,
            5: self._scenario_5_odometry_drift,
            6: self._scenario_6_low_feature_environment,
            7: self._scenario_7_sensor_calibration_error,
            8: self._scenario_8_relocalization_success,
            9: self._scenario_9_success_low_confidence,
        }

        scenario_func = scenarios.get(scenario_num)
        if scenario_func:
            return scenario_func(goal_handle, initial_pose, map_name, use_gps)
        else:
            self.get_logger().warn(f'Unknown scenario: {scenario_num}, using scenario 0')
            return self._scenario_0_perfect_success(goal_handle, initial_pose, map_name, use_gps)

    # ==================== 10种场景实现 ====================

    def _scenario_0_perfect_success(self, goal_handle, initial_pose, map_name: str, use_gps: bool):
        """场景0: 完美定位成功"""
        self.get_logger().info('✓ Scenario 0: Perfect localization')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'loading_map', 0.2)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'collecting_sensor_data', 0.4)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'matching_features', 0.6)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'converging', 0.8)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'localized', 1.0)

        result = ExecuteSkill.Result()
        result.success = True
        result.result_data = json.dumps({
            'localized': True,
            'x': random.uniform(-5.0, 5.0),
            'y': random.uniform(-5.0, 5.0),
            'theta': random.uniform(-3.14, 3.14),
            'confidence': 0.98,
            'covariance': [0.01, 0.01, 0.02],
            'map_name': map_name,
            'convergence_time': 1.3
        })
        goal_handle.succeed()
        return result

    def _scenario_1_insufficient_sensor_data(self, goal_handle, initial_pose, map_name: str, use_gps: bool):
        """场景1: 传感器数据不足"""
        self.get_logger().warn('✗ Scenario 1: Insufficient sensor data')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'loading_map', 0.2)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'collecting_sensor_data', 0.3)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'insufficient_data', 0.3)
        return _abort(goal_handle, '传感器数据不足，激光雷达扫描点过少（<100点）或相机图像质量差')

    def _scenario_2_map_matching_failed(self, goal_handle, initial_pose, map_name: str, use_gps: bool):
        """场景2: 地图匹配失败"""
        self.get_logger().warn('✗ Scenario 2: Map matching failed')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'loading_map', 0.2)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'collecting_sensor_data', 0.4)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'matching_features', 0.6)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'matching_failed', 0.6)
        return _abort(goal_handle, f'无法在地图 {map_name} 中找到匹配特征，环境可能已发生重大变化')

    def _scenario_3_particle_filter_diverged(self, goal_handle, initial_pose, map_name: str, use_gps: bool):
        """场景3: 粒子滤波发散"""
        self.get_logger().warn('✗ Scenario 3: Particle filter diverged')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'loading_map', 0.2)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'collecting_sensor_data', 0.4)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'matching_features', 0.6)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'converging', 0.7)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'diverged', 0.7)
        return _abort(goal_handle, 'AMCL粒子滤波器发散，粒子分布过于分散，无法收敛到单一位置')

    def _scenario_4_gps_signal_lost(self, goal_handle, initial_pose, map_name: str, use_gps: bool):
        """场景4: GPS信号丢失"""
        self.get_logger().warn('✗ Scenario 4: GPS signal lost')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'loading_map', 0.2)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'checking_gps', 0.3)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'gps_lost', 0.3)
        return _abort(goal_handle, 'GPS信号丢失或精度过低（HDOP>5），无法提供初始位置估计')

    def _scenario_5_odometry_drift(self, goal_handle, initial_pose, map_name: str, use_gps: bool):
        """场景5: 里程计漂移过大"""
        self.get_logger().warn('✗ Scenario 5: Odometry drift too large')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'loading_map', 0.2)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'collecting_sensor_data', 0.4)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'matching_features', 0.6)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'odometry_drift_detected', 0.6)
        return _abort(goal_handle, '里程计累积误差过大（>2m），轮子打滑或地面不平导致位置估计不可靠')

    def _scenario_6_low_feature_environment(self, goal_handle, initial_pose, map_name: str, use_gps: bool):
        """场景6: 环境特征不明显"""
        self.get_logger().warn('✗ Scenario 6: Low feature environment')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'loading_map', 0.2)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'collecting_sensor_data', 0.4)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'matching_features', 0.6)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'low_features', 0.6)
        return _abort(goal_handle, '环境特征不明显（空旷走廊/对称结构），无法唯一确定位置')

    def _scenario_7_sensor_calibration_error(self, goal_handle, initial_pose, map_name: str, use_gps: bool):
        """场景7: 传感器标定错误"""
        self.get_logger().warn('✗ Scenario 7: Sensor calibration error')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'loading_map', 0.2)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'checking_calibration', 0.3)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'calibration_error', 0.3)
        return _abort(goal_handle, '传感器外参标定错误，激光雷达与base_link坐标系变换不一致')

    def _scenario_8_relocalization_success(self, goal_handle, initial_pose, map_name: str, use_gps: bool):
        """场景8: 重定位后成功"""
        self.get_logger().info('✓ Scenario 8: Success after relocalization')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'loading_map', 0.2)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'collecting_sensor_data', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'matching_features', 0.5)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'low_confidence', 0.5)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'relocalization_triggered', 0.5)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'collecting_sensor_data', 0.7)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'converging', 0.9)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'localized', 1.0)

        result = ExecuteSkill.Result()
        result.success = True
        result.result_data = json.dumps({
            'localized': True,
            'x': random.uniform(-5.0, 5.0),
            'y': random.uniform(-5.0, 5.0),
            'theta': random.uniform(-3.14, 3.14),
            'confidence': 0.92,
            'covariance': [0.02, 0.02, 0.03],
            'map_name': map_name,
            'convergence_time': 2.1,
            'relocalization_count': 1,
            'note': '初次定位置信度低，触发全局重定位后成功'
        })
        goal_handle.succeed()
        return result

    def _scenario_9_success_low_confidence(self, goal_handle, initial_pose, map_name: str, use_gps: bool):
        """场景9: 定位成功但置信度低"""
        self.get_logger().info('✓ Scenario 9: Success with low confidence')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'loading_map', 0.2)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'collecting_sensor_data', 0.4)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'matching_features', 0.6)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'converging', 0.8)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'localized_low_confidence', 1.0)

        result = ExecuteSkill.Result()
        result.success = True
        result.result_data = json.dumps({
            'localized': True,
            'x': random.uniform(-5.0, 5.0),
            'y': random.uniform(-5.0, 5.0),
            'theta': random.uniform(-3.14, 3.14),
            'confidence': 0.68,
            'covariance': [0.08, 0.08, 0.12],
            'map_name': map_name,
            'convergence_time': 1.5,
            'note': '定位成功但置信度较低，建议移动到特征更明显的区域'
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
    node = MockLocalizeServer()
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
