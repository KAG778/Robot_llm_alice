#!/usr/bin/env python3
"""
VLM任务触发器 - 修复版
当VLM检测到物体时，自动创建抓取任务
"""
import rclpy
from rclpy.node import Node
from std_msgs.msg import String
import json

class VLMTaskTrigger(Node):
    def __init__(self):
        super().__init__('vlm_task_trigger')

        # 订阅VLM检测结果
        self.create_subscription(
            String,
            '/object_pose/day2',
            self.on_detection,
            10
        )

        # 订阅任务结果，用于跟踪任务状态
        self.create_subscription(
            String,
            '/task/result',
            self.on_task_result,
            10
        )

        # 发布任务
        self.task_pub = self.create_publisher(String, '/task/add_simple', 10)

        self.tasks_created = 0
        self.active_tasks = {}  # 跟踪每个物体的活跃任务: {target: task_id}
        self.get_logger().info('🤖 VLM Task Trigger started')
        self.get_logger().info('📡 Listening to: /object_pose/day2')
        self.get_logger().info('📡 Listening to: /task/result')
        self.get_logger().info('📤 Publishing to: /task/add_simple')

    def on_detection(self, msg):
        try:
            data = json.loads(msg.data)
            if data.get('found'):
                target = data.get('target', 'unknown')
                distance = data.get('distance_m', 0)
                bbox = data.get('bbox_2d_xyxy', [])
                xyz = data.get('xyz_m', [])

                # 检查该物体是否已有活跃任务
                if target in self.active_tasks:
                    # 已有任务在处理，跳过
                    return

                # 记录检测结果
                self.get_logger().info(
                    f"✅ 检测到物体: {target} (距离: {distance:.2f}m, 位置: {xyz})"
                )

                # 创建抓取任务 - 使用正确的技能名和参数
                task_id = f'grasp_{target}_{int(self.get_clock().now().nanoseconds/1e9)}'
                task = {
                    'task_id': task_id,
                    'name': f'抓取{target}',
                    'skill_name': 'GraspObjectSkill',  # ✅ 正确的技能名
                    'params': {
                        'object_id': target,  # ✅ 必需参数
                        'bbox': str(bbox),    # 额外信息
                        'xyz': str(xyz),      # 额外信息
                        'distance': distance  # 额外信息
                    }
                }

                # 发布任务
                task_msg = String()
                task_msg.data = json.dumps(task)
                self.task_pub.publish(task_msg)

                # 记录活跃任务
                self.active_tasks[target] = task_id
                self.tasks_created += 1
                self.get_logger().info(
                    f"📤 已发布抓取任务 #{self.tasks_created}: {task['name']} (ID: {task_id})"
                )
            else:
                # 未检测到物体 - 静默处理，避免日志泛滥
                pass

        except json.JSONDecodeError as e:
            self.get_logger().error(f'❌ JSON解析失败: {e}')
        except Exception as e:
            self.get_logger().error(f'❌ 处理检测结果失败: {e}')

    def on_task_result(self, msg):
        """监听任务结果，清理已完成的任务"""
        try:
            data = json.loads(msg.data)
            task_id = data.get('task_id', '')
            status = data.get('status', '')
            task_name = data.get('name', '')

            # 查找并清理对应的活跃任务
            for target, active_task_id in list(self.active_tasks.items()):
                if active_task_id == task_id:
                    del self.active_tasks[target]

                    if status == 'completed':
                        result = data.get('result', '')
                        self.get_logger().info(
                            f"✅ 任务成功: {task_name} (物体: {target}, 结果: {result})"
                        )
                    elif status == 'failed':
                        error = data.get('error', 'Unknown error')
                        self.get_logger().warning(
                            f"❌ 任务失败: {task_name} (物体: {target}, 错误: {error})"
                        )
                    else:
                        self.get_logger().info(
                            f"ℹ️ 任务结束: {task_name} (物体: {target}, 状态: {status})"
                        )
                    break

        except json.JSONDecodeError as e:
            self.get_logger().error(f'❌ JSON解析失败: {e}')
        except Exception as e:
            self.get_logger().error(f'❌ 处理任务结果失败: {e}')

def main():
    rclpy.init()
    node = VLMTaskTrigger()

    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        node.get_logger().info('👋 停止触发器...')
    finally:
        node.get_logger().info(f'📊 总共创建了 {node.tasks_created} 个任务')
        node.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()
