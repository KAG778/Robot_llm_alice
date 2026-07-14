#!/usr/bin/env python3
"""测试客户端 - 向9000端口发送技能序列"""

import requests
import json
import time
import sys


def send_skill_sequence(json_file='test_data.json', port=9000):
    """
    向9000端口发送技能序列

    Args:
        json_file: JSON文件路径
        port: 目标端口
    """
    url = f'http://localhost:{port}/message'

    # 读取JSON文件
    try:
        with open(json_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        print(f"❌ Error: File '{json_file}' not found")
        return False
    except json.JSONDecodeError as e:
        print(f"❌ Error: Invalid JSON format: {e}")
        return False

    # 发送请求
    print(f"\n{'='*80}")
    print(f"📤 Sending skill sequence to {url}")
    print(f"{'='*80}")
    print(f"Task ID: {data.get('ID', 'N/A')}")
    print(f"Skills count: {len(data.get('skills', []))}")
    print(f"\nJSON payload:")
    print(json.dumps(data, indent=2, ensure_ascii=False))
    print(f"{'='*80}\n")

    try:
        response = requests.post(
            url,
            json=data,
            headers={'Content-Type': 'application/json'},
            timeout=5.0
        )

        if response.status_code == 200:
            print(f"✅ Success! Response:")
            print(json.dumps(response.json(), indent=2, ensure_ascii=False))
            return True
        else:
            print(f"❌ Failed with status code: {response.status_code}")
            print(f"Response: {response.text}")
            return False

    except requests.exceptions.ConnectionError:
        print(f"❌ Error: Could not connect to {url}")
        print(f"Make sure the skill_manager_node is running on port {port}")
        return False
    except requests.exceptions.Timeout:
        print(f"❌ Error: Request timeout")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False


def check_server_status(port=9000):
    """检查服务器状态"""
    url = f'http://localhost:{port}/status'
    try:
        response = requests.get(url, timeout=2.0)
        if response.status_code == 200:
            print(f"✅ Server at port {port} is running")
            print(f"Status: {json.dumps(response.json(), indent=2)}")
            return True
        else:
            print(f"⚠️ Server returned status code: {response.status_code}")
            return False
    except requests.exceptions.ConnectionError:
        print(f"❌ Server at port {port} is not responding")
        return False
    except Exception as e:
        print(f"❌ Error checking server: {e}")
        return False


if __name__ == '__main__':
    print("\n" + "="*80)
    print("🧪 SKILL MANAGER TEST CLIENT")
    print("="*80 + "\n")

    # 检查服务器状态
    print("Step 1: Checking server status...")
    if not check_server_status():
        print("\n⚠️ Please start skill_manager_node first:")
        print("   python -m skill_manager.skill_manager_node")
        sys.exit(1)

    print("\n")

    # 发送测试数据
    print("Step 2: Sending skill sequence...")
    json_file = 'test_data.json' if len(sys.argv) < 2 else sys.argv[1]
    success = send_skill_sequence(json_file)

    if success:
        print("\n✅ Test completed successfully!")
        print("\n💡 Tips:")
        print("   - Check the skill_manager_node logs for execution details")
        print("   - Monitor port 8090 for replan requests (if skills fail)")
        print("   - Use 'curl http://localhost:9000/status' to check server status")
    else:
        print("\n❌ Test failed!")
        sys.exit(1)
