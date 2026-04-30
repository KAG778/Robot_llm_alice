#!/usr/bin/env python3
"""
测试 VLM 集成功能

使用方法:
1. 启动 Qwen VLM 服务 (端口 8080)
2. 启动相机节点
3. 启动 SkillManagerNode
4. 运行此脚本
"""

import requests
import json
import time

def test_detect_object_with_vlm():
    """测试检测物体（自动调用 VLM）"""
    print("=" * 60)
    print("测试: DetectObjectSkill 自动调用 VLM")
    print("=" * 60)

    # 构造任务消息
    task_data = {
        "ID": "test_vlm_001",
        "skills": [
            {
                "skill_id": 2,  # DetectObjectSkill
                "params": {
                    "entity": "芬达"  # 只提供物体名称，VLM 会自动检测 bbox 和距离
                }
            }
        ]
    }

    print(f"\n发送任务: {json.dumps(task_data, ensure_ascii=False, indent=2)}")

    try:
        # 发送 HTTP 请求到 SkillManagerNode (正确的端点是 /message)
        response = requests.post(
            'http://localhost:9000/message',
            json=task_data,
            timeout=30.0
        )

        print(f"\n响应状态码: {response.status_code}")
        print(f"响应内容: {response.text}")

        if response.status_code == 200:
            print("\n✅ 任务发送成功!")
            print("查看日志以确认:")
            print("  1. VLM 被调用")
            print("  2. bbox 和 distance_m 被注入")
            print("  3. 技能执行成功")
        else:
            print(f"\n❌ 任务发送失败: {response.status_code}")

    except requests.exceptions.ConnectionError:
        print("\n❌ 连接失败: SkillManagerNode 未运行 (端口 9000)")
    except requests.exceptions.Timeout:
        print("\n❌ 请求超时: VLM 调用可能耗时过长")
    except Exception as e:
        print(f"\n❌ 错误: {e}")


def test_grasp_object_with_vlm():
    """测试抓取物体（自动调用 VLM）"""
    print("\n" + "=" * 60)
    print("测试: GraspObjectSkill 自动调用 VLM")
    print("=" * 60)

    task_data = {
        "ID": "test_vlm_002",
        "skills": [
            {
                "skill_id": 3,  # GraspObjectSkill
                "params": {
                    "entity": "矿泉水",  # VLM 会自动检测
                    "object_policy": "gentle_grasp"
                }
            }
        ]
    }

    print(f"\n发送任务: {json.dumps(task_data, ensure_ascii=False, indent=2)}")

    try:
        response = requests.post(
            'http://localhost:9000/message',
            json=task_data,
            timeout=30.0
        )

        print(f"\n响应状态码: {response.status_code}")
        print(f"响应内容: {response.text}")

        if response.status_code == 200:
            print("\n✅ 任务发送成功!")
        else:
            print(f"\n❌ 任务发送失败: {response.status_code}")

    except Exception as e:
        print(f"\n❌ 错误: {e}")


def test_combined_skills():
    """测试组合技能（检测 + 抓取）"""
    print("\n" + "=" * 60)
    print("测试: 检测 + 抓取组合")
    print("=" * 60)

    task_data = {
        "ID": "test_vlm_003",
        "skills": [
            {
                "skill_id": 2,
                "params": {"entity": "芬达"}
            },
            {
                "skill_id": 3,
                "params": {
                    "entity": "芬达",
                    "object_policy": "gentle_grasp"
                }
            }
        ]
    }

    print(f"\n发送任务: {json.dumps(task_data, ensure_ascii=False, indent=2)}")
    print("\n说明:")
    print("  - 第一个技能会调用 VLM 检测 '芬达'")
    print("  - 第二个技能可能会复用检测结果（如果实现了缓存）")

    try:
        response = requests.post(
            'http://localhost:9000/message',
            json=task_data,
            timeout=30.0
        )

        print(f"\n响应状态码: {response.status_code}")

        if response.status_code == 200:
            print("\n✅ 任务发送成功!")
        else:
            print(f"\n❌ 任务发送失败: {response.status_code}")

    except Exception as e:
        print(f"\n❌ 错误: {e}")


def check_prerequisites():
    """检查前置条件"""
    print("=" * 60)
    print("检查前置条件")
    print("=" * 60)

    checks = {
        "SkillManagerNode (9000)": "http://localhost:9000",
        "Qwen VLM (8080)": "http://localhost:8080"
    }

    all_ok = True
    for name, url in checks.items():
        try:
            # 简单的连接测试
            requests.get(url, timeout=1.0)
            print(f"✅ {name}: 可访问")
        except requests.exceptions.ConnectionError:
            print(f"❌ {name}: 不可访问")
            all_ok = False
        except Exception:
            print(f"⚠️  {name}: 状态未知")

    print()
    return all_ok


if __name__ == '__main__':
    print("\n" + "=" * 60)
    print("VLM 集成测试脚本")
    print("=" * 60)

    # 检查前置条件
    if not check_prerequisites():
        print("\n⚠️  警告: 某些服务未运行，测试可能失败")
        print("\n确保以下服务已启动:")
        print("  1. Qwen VLM 服务 (端口 8080)")
        print("  2. 相机节点 (发布 RGB 和 Depth 话题)")
        print("  3. SkillManagerNode (端口 9000)")
        print()
        input("按 Enter 继续测试...")

    # 运行测试
    time.sleep(1)
    test_detect_object_with_vlm()

    time.sleep(2)
    test_grasp_object_with_vlm()

    time.sleep(2)
    test_combined_skills()

    print("\n" + "=" * 60)
    print("测试完成")
    print("=" * 60)
    print("\n查看 SkillManagerNode 的日志以确认:")
    print("  - VLM 调用是否成功")
    print("  - bbox 和 distance_m 是否正确注入")
    print("  - 技能是否正确执行")
    print()
