#!/usr/bin/env python3
"""测试 TaskDAGParser 的 prompt 格式（不需要实际调用 LLM）"""

import sys
sys.path.insert(0, '/home/hhs/workspace/projects/alice_ws')

from brain.nodes.l0.task_dag_parser import TASK_DAG_PARSE_SYSTEM_PROMPT

def main():
    print("=" * 80)
    print("TaskDAGParser System Prompt")
    print("=" * 80)
    print(TASK_DAG_PARSE_SYSTEM_PROMPT)
    print("=" * 80)

    # 检查关键改进点
    checks = [
        ("任务拆分规则", "【重要】任务拆分规则" in TASK_DAG_PARSE_SYSTEM_PROMPT),
        ("示例1: 书+关灯", "请把书放到书架上，然后关灯" in TASK_DAG_PARSE_SYSTEM_PROMPT),
        ("示例2: 三步指令", "先去厨房拿水杯，然后装水，接着送给用户" in TASK_DAG_PARSE_SYSTEM_PROMPT),
        ("单一动作原则", "每个 Task 只能包含一个主要动作" in TASK_DAG_PARSE_SYSTEM_PROMPT),
        ("连接词: 再", "\"再\"" in TASK_DAG_PARSE_SYSTEM_PROMPT),
    ]

    print("\n✓ Prompt 改进验证:")
    all_passed = True
    for name, passed in checks:
        status = "✓" if passed else "✗"
        print(f"  {status} {name}: {'通过' if passed else '失败'}")
        if not passed:
            all_passed = False

    if all_passed:
        print("\n✓ 所有改进点都已正确应用到 prompt 中！")
        print("\n改进内容:")
        print("  1. 添加了明确的任务拆分规则")
        print("  2. 添加了复合指令拆分示例（书+关灯）")
        print("  3. 添加了三步复合指令示例（拿水杯+装水+送给用户）")
        print("  4. 强调了单一动作原则")
        print("  5. 扩展了连接词列表（包含'再'）")
        return 0
    else:
        print("\n✗ 部分改进点未应用")
        return 1

if __name__ == "__main__":
    sys.exit(main())
