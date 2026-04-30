"""Mock Nav Skill Server - 模拟导航技能的各种场景

基于随机数（0-9）模拟10种真实导航场景：
0. 完美导航成功
1. 静态障碍物阻挡路径
2. 机器人定位/坐标丢失
3. 目标点超出地图范围
4. 动态障碍物持续干扰
5. 导航超时
6. 局部代价地图碰撞风险
7. 机器人底盘故障/急停
8. 地图更新后重规划成功
9. 到达目标但存在位置偏差

使用方法：
1. 每次导航请求会随机生成0-9的数字，对应不同场景
2. 可通过环境变量强制指定场景：export NAV_SCENARIO=scenario_2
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


class MockNavServer(Node):
    """Mock Nav Skill Server - 模拟各种导航场景"""

    def __init__(self):
        super().__init__('mock_nav_skill_server')

        # ExecuteSkill action server
        self._action_server = ActionServer(
            self,
            ExecuteSkill,
            '/skill/Nav/execute',
            self._execute_callback
        )

        # 从环境变量读取默认场景
        self.default_scenario = os.getenv('NAV_SCENARIO', 'auto')
        self.get_logger().info(
            f'Mock Nav Skill Server started on /skill/Nav/execute '
            f'(scenario={self.default_scenario})'
        )

    def _execute_callback(self, goal_handle):
        """处理导航请求，根据随机场景返回不同结果"""
        params = _keyvalues_to_dict(goal_handle.request.params)
        self.get_logger().info(f'Nav goal received, params: {params}')

        # 解析 target 参数
        target = params.get('target')
        if target is None:
            return _abort(goal_handle, "Missing required param: 'target'")

        x, y, theta = _parse_target(target)
        if x is None:
            return _abort(goal_handle, f"Invalid target format: {target}")

        self.get_logger().info(f'Navigating to x={x:.3f}, y={y:.3f}, theta={theta:.3f}')

        # 确定场景（基于随机数0-9）
        scenario_num = self._determine_scenario()
        self.get_logger().info(f'Random scenario: {scenario_num}')

        # 根据场景返回结果
        return self._execute_scenario(goal_handle, scenario_num, x, y, theta)

    def _determine_scenario(self) -> int:
        """生成0-9的随机数来确定场景"""
        # 如果设置了环境变量且不是auto，尝试解析场景编号
        if self.default_scenario != 'auto':
            try:
                # 支持 scenario_0 到 scenario_9 格式
                if self.default_scenario.startswith('scenario_'):
                    return int(self.default_scenario.split('_')[1])
                # 支持直接数字格式
                return int(self.default_scenario)
            except (ValueError, IndexError):
                self.get_logger().warn(
                    f'Invalid scenario format: {self.default_scenario}, using random'
                )

        # 生成0-9的随机数
        return random.randint(0, 9)

    def _execute_scenario(self, goal_handle, scenario_num: int, x: float, y: float, theta: float):
        """根据场景编号执行对应场景"""
        scenarios = {
            0: self._scenario_0_perfect_success,
            1: self._scenario_1_static_obstacle,
            2: self._scenario_2_localization_lost,
            3: self._scenario_3_out_of_bounds,
            4: self._scenario_4_dynamic_obstacle,
            5: self._scenario_5_timeout,
            6: self._scenario_6_collision_risk,
            7: self._scenario_7_emergency_stop,
            8: self._scenario_8_map_update_success,
            9: self._scenario_9_success_with_deviation,
        }

        scenario_func = scenarios.get(scenario_num)
        if scenario_func:
            return scenario_func(goal_handle, x, y, theta)
        else:
            self.get_logger().warn(f'Unknown scenario: {scenario_num}, using scenario 0')
            return self._scenario_0_perfect_success(goal_handle, x, y, theta)

    # ==================== 10种场景实现 ====================

    def _scenario_0_perfect_success(self, goal_handle, x: float, y: float, theta: float):
        """场景0: 完美导航成功"""
        self.get_logger().info('✓ Scenario 0: Perfect navigation')

        # Feedback过程
        self._publish_feedback(goal_handle, 'starting', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'planning_path', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'following_path', 0.5)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'approaching_target', 0.7)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'reached', 1.0)

        result = ExecuteSkill.Result()
        result.success = True
        result.result_data = json.dumps({
            'reached': True,
            'final_x': x,
            'final_y': y,
            'final_theta': theta,
            'position_error': 0.03,
            'angle_error': 1.5,
            'distance_traveled': random.uniform(5.0, 12.0)
        })
        goal_handle.succeed()
        return result

    def _scenario_1_static_obstacle(self, goal_handle, x: float, y: float, theta: float):
        """场景1: 静态障碍物阻挡路径"""
        self.get_logger().warn('✗ Scenario 1: Static obstacle blocking')

        self._publish_feedback(goal_handle, 'starting', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'planning_path', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'following_path', 0.5)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'obstacle_detected', 0.55)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'path_blocked', 0.55)

        return _abort(goal_handle, '检测到静态障碍物阻挡路径，无法找到替代路径')

    def _scenario_2_localization_lost(self, goal_handle, x: float, y: float, theta: float):
        """场景2: 机器人定位/坐标丢失"""
        self.get_logger().warn('✗ Scenario 2: Localization lost')

        self._publish_feedback(goal_handle, 'starting', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'planning_path', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'following_path', 0.5)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'localization_unstable', 0.5)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'localization_lost', 0.5)

        return _abort(goal_handle, '机器人定位置信度过低（< 0.3），AMCL粒子发散，无法确定当前位置')

    def _scenario_3_out_of_bounds(self, goal_handle, x: float, y: float, theta: float):
        """场景3: 目标点超出地图范围"""
        self.get_logger().warn('✗ Scenario 3: Target out of bounds')

        self._publish_feedback(goal_handle, 'starting', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'planning_path', 0.15)
        time.sleep(0.1)
        self._publish_feedback(goal_handle, 'target_out_of_bounds', 0.15)

        return _abort(goal_handle, f'目标坐标({x:.2f}, {y:.2f})超出已知地图边界，无法规划路径')

    def _scenario_4_dynamic_obstacle(self, goal_handle, x: float, y: float, theta: float):
        """场景4: 动态障碍物持续干扰"""
        self.get_logger().warn('✗ Scenario 4: Dynamic obstacle interference')

        self._publish_feedback(goal_handle, 'starting', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'planning_path', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'following_path', 0.5)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'dynamic_obstacle_detected', 0.6)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'replanning', 0.55)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'replanning_failed', 0.6)

        return _abort(goal_handle, '动态障碍物（行人/移动物体）持续阻挡，5次重规划后仍无法通过')

    def _scenario_5_timeout(self, goal_handle, x: float, y: float, theta: float):
        """场景5: 导航超时"""
        self.get_logger().warn('✗ Scenario 5: Navigation timeout')

        self._publish_feedback(goal_handle, 'starting', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'planning_path', 0.3)
        time.sleep(0.4)
        self._publish_feedback(goal_handle, 'following_path', 0.5)
        time.sleep(0.4)
        self._publish_feedback(goal_handle, 'slow_progress', 0.6)
        time.sleep(0.4)
        self._publish_feedback(goal_handle, 'slow_progress', 0.65)
        time.sleep(0.4)
        self._publish_feedback(goal_handle, 'timeout', 0.68)

        return _abort(goal_handle, '导航超过最大允许时间（60秒），当前进度68%，可能路径过于复杂或遇到未知障碍')

    def _scenario_6_collision_risk(self, goal_handle, x: float, y: float, theta: float):
        """场景6: 局部代价地图碰撞风险"""
        self.get_logger().warn('✗ Scenario 6: Collision risk')

        self._publish_feedback(goal_handle, 'starting', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'planning_path', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'following_path', 0.5)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'approaching_target', 0.7)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'collision_risk', 0.75)

        return _abort(goal_handle, '局部路径规划器检测到碰撞风险，目标点周围空间不足（< 0.3m安全距离）')

    def _scenario_7_emergency_stop(self, goal_handle, x: float, y: float, theta: float):
        """场景7: 机器人底盘故障/急停"""
        self.get_logger().warn('✗ Scenario 7: Emergency stop')

        self._publish_feedback(goal_handle, 'starting', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'planning_path', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'following_path', 0.5)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'emergency_stop', 0.5)

        return _abort(goal_handle, '底盘触发急停信号，可能原因：碰撞传感器触发/电机过载/安全按钮按下')

    def _scenario_8_map_update_success(self, goal_handle, x: float, y: float, theta: float):
        """场景8: 地图更新后重规划成功"""
        self.get_logger().info('✓ Scenario 8: Success after map update')

        self._publish_feedback(goal_handle, 'starting', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'planning_path', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'following_path', 0.4)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'map_updated', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'replanning', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'following_new_path', 0.5)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'approaching_target', 0.7)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'reached', 1.0)

        result = ExecuteSkill.Result()
        result.success = True
        result.result_data = json.dumps({
            'reached': True,
            'final_x': x,
            'final_y': y,
            'final_theta': theta,
            'position_error': 0.05,
            'angle_error': 3.0,
            'distance_traveled': random.uniform(8.0, 15.0),
            'replanning_count': 1,
            'extra_distance_percent': 35
        })
        goal_handle.succeed()
        return result

    def _scenario_9_success_with_deviation(self, goal_handle, x: float, y: float, theta: float):
        """场景9: 到达目标但存在位置偏差"""
        self.get_logger().info('✓ Scenario 9: Success with deviation')

        self._publish_feedback(goal_handle, 'starting', 0.1)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'planning_path', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'following_path', 0.5)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'approaching_target', 0.7)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'reached_with_deviation', 1.0)

        result = ExecuteSkill.Result()
        result.success = True
        result.result_data = json.dumps({
            'reached': True,
            'final_x': x + random.uniform(-0.18, 0.18),
            'final_y': y + random.uniform(-0.18, 0.18),
            'final_theta': theta + random.uniform(-10, 10),
            'position_error': 0.18,
            'angle_error': 10.0,
            'distance_traveled': random.uniform(6.0, 13.0),
            'note': '地面不平或轮子打滑导致累积误差'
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

def _parse_target(target) -> tuple:
    """解析 target 参数，返回 (x, y, theta)"""
    try:
        if isinstance(target, list):
            x = float(target[0])
            y = float(target[1])
            theta = float(target[2]) if len(target) > 2 else 0.0
            return x, y, theta
        if isinstance(target, str):
            parsed = json.loads(target)
            return _parse_target(parsed)
    except Exception:
        pass
    return None, None, None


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
    node = MockNavServer()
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
