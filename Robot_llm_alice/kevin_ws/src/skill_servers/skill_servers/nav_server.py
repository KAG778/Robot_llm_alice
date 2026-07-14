"""Nav Skill Server - 对接 nav2 NavigateToPose action"""

from __future__ import annotations

import json

import rclpy
from nav2_msgs.action import NavigateToPose
from rclpy.action import ActionClient, ActionServer
from rclpy.node import Node
from geometry_msgs.msg import PoseStamped
from tf2_ros import Buffer, TransformListener

from task_interfaces.action import ExecuteSkill
from task_interfaces.msg import KeyValue


class NavServer(Node):
    """Nav Skill Server - 接收 /skill/Nav/execute，转发给 nav2"""

    def __init__(self):
        super().__init__('nav_skill_server')

        # ExecuteSkill action server（供 skill_manager 调用）
        self._action_server = ActionServer(
            self,
            ExecuteSkill,
            '/skill/Nav/execute',
            self._execute_callback
        )

        # nav2 action client
        self._nav_client = ActionClient(self, NavigateToPose, '/navigate_to_pose')

        self.get_logger().info('Nav Skill Server started on /skill/Nav/execute')

    def _execute_callback(self, goal_handle):
        """处理来自 skill_manager 的导航请求"""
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

        # 等待 nav2 就绪
        if not self._nav_client.wait_for_server(timeout_sec=5.0):
            return _abort(goal_handle, 'nav2 /navigate_to_pose not available')

        # 构造 NavigateToPose goal
        nav_goal = NavigateToPose.Goal()
        nav_goal.pose = _make_pose_stamped(x, y, theta)

        # 发送给 nav2，同步等待结果
        send_future = self._nav_client.send_goal_async(nav_goal)
        rclpy.spin_until_future_complete(self, send_future)

        nav_goal_handle = send_future.result()
        if not nav_goal_handle or not nav_goal_handle.accepted:
            return _abort(goal_handle, 'nav2 rejected the goal')

        # 发布 feedback
        fb = ExecuteSkill.Feedback()
        fb.status = 'navigating'
        fb.progress = 0.1
        goal_handle.publish_feedback(fb)

        # 等待导航完成
        result_future = nav_goal_handle.get_result_async()
        rclpy.spin_until_future_complete(self, result_future)

        nav_result = result_future.result()
        if nav_result is None:
            return _abort(goal_handle, 'nav2 result is None')

        from action_msgs.msg import GoalStatus
        if nav_result.status == GoalStatus.STATUS_SUCCEEDED:
            self.get_logger().info('Navigation succeeded')
            result = ExecuteSkill.Result()
            result.success = True
            result.result_data = json.dumps({
                'reached': True,
                'final_x': x,
                'final_y': y,
                'final_theta': theta
            })
            goal_handle.succeed()
            return result
        else:
            return _abort(goal_handle, f'nav2 failed with status: {nav_result.status}')


# ==================== 工具函数 ====================

def _parse_target(target) -> tuple:
    """解析 target 参数，返回 (x, y, theta)，失败返回 (None, None, None)"""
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


def _make_pose_stamped(x: float, y: float, theta: float) -> PoseStamped:
    """构造 PoseStamped 消息（yaw → quaternion）"""
    import math
    pose = PoseStamped()
    pose.header.frame_id = 'map'
    pose.pose.position.x = x
    pose.pose.position.y = y
    pose.pose.position.z = 0.0
    pose.pose.orientation.z = math.sin(theta / 2.0)
    pose.pose.orientation.w = math.cos(theta / 2.0)
    return pose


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
    node = NavServer()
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
