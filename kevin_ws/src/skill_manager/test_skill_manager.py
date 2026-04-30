#!/usr/bin/env python3
"""测试脚本 - 向skill_manager发送HTTP请求"""

import requests
import json
import time


def send_task_sequence(task_data: dict):
    """发送任务序列"""
    url = 'http://localhost:9000/set_task_sequence'

    print("=" * 60)
    print(f"Sending request to {url}")
    print(json.dumps(task_data, indent=2, ensure_ascii=False))
    print("=" * 60)

    try:
        response = requests.post(url, json=task_data, timeout=5.0)

        if response.status_code == 200:
            print("✓ Request sent successfully")
            print(f"Response: {response.text}")
        else:
            print(f"✗ Request failed: {response.status_code}")
            print(f"Response: {response.text}")

    except requests.exceptions.RequestException as e:
        print(f"✗ HTTP request failed: {e}")


def test_simple_move():
    """测试简单移动"""
    print("\n" + "=" * 60)
    print("TEST 1: Simple Move")
    print("=" * 60)

    task = {
        "ID": "test_move_001",
        "skills": [
            {
                "skill_id": 1,
                "params": {
                    "target": [10.5, 8.2]
                }
            }
        ]
    }

    send_task_sequence(task)
    time.sleep(3)


def test_full_pick_and_place():
    """测试完整的抓取放置流程"""
    print("\n" + "=" * 60)
    print("TEST 2: Full Pick and Place Sequence")
    print("=" * 60)

    task = {
        "ID": "test_pick_place_001",
        "skills": [
            {
                "skill_id": 1,
                "params": {
                    "target": [5.0, 3.0]
                }
            },
            {
                "skill_id": 2,
                "params": {
                    "entity": "杯子",
                    "object_height": 0.12,
                    "vlm_config": {
                        "prompt_template": "locate_for_grasp",
                        "entity": "杯子",
                        "confidence_threshold": 0.85,
                        "max_attempts": 3,
                        "timeout": 5.0
                    },
                    "successor_context": "grasp"
                }
            },
            {
                "skill_id": 3,
                "params": {
                    "object_policy": "cup_grasp_v1"
                }
            },
            {
                "skill_id": 1,
                "params": {
                    "target": [10.5, 8.2]
                }
            },
            {
                "skill_id": 4,
                "params": {
                    "template_id": "1"
                }
            },
            {
                "skill_id": 2,
                "params": {
                    "entity": "桌面空白区域",
                    "vlm_config": {
                        "prompt_template": "locate_for_release",
                        "entity": "桌面空白区域",
                        "confidence_threshold": 0.8,
                        "max_attempts": 2,
                        "timeout": 3.0
                    },
                    "successor_context": "release",
                    "object_height": 0.1
                }
            },
            {
                "skill_id": 5,
                "params": {}
            }
        ]
    }

    send_task_sequence(task)
    time.sleep(10)


def test_with_invalid_params():
    """测试错误参数（应该触发重试）"""
    print("\n" + "=" * 60)
    print("TEST 3: Invalid Parameters (should trigger retry)")
    print("=" * 60)

    task = {
        "ID": "test_invalid_001",
        "skills": [
            {
                "skill_id": 1,
                "params": {
                    # 故意不提供target参数
                    "speed": 1.0
                }
            }
        ]
    }

    send_task_sequence(task)
    time.sleep(5)


def test_unknown_skill():
    """测试未知技能ID"""
    print("\n" + "=" * 60)
    print("TEST 4: Unknown Skill ID")
    print("=" * 60)

    task = {
        "ID": "test_unknown_001",
        "skills": [
            {
                "skill_id": 999,  # 不存在的技能ID
                "params": {}
            }
        ]
    }

    send_task_sequence(task)
    time.sleep(3)


def main():
    print("\n" + "=" * 80)
    print(" Skill Manager Test Suite")
    print("=" * 80)
    print("\nMake sure the following are running:")
    print("  1. Mock Skill Server:   ros2 run skill_manager mock_skill_server")
    print("  2. Skill Manager Node:  ros2 run skill_manager skill_manager_node")
    print("\n" + "=" * 80)

    input("\nPress Enter to start tests...")

    # 运行测试
    test_simple_move()

    input("\nPress Enter for next test...")
    test_full_pick_and_place()

    input("\nPress Enter for next test...")
    test_with_invalid_params()

    input("\nPress Enter for next test...")
    test_unknown_skill()

    print("\n" + "=" * 80)
    print(" All tests completed!")
    print("=" * 80)


if __name__ == '__main__':
    main()
