# brain/config/perception_library.py
"""感知配置库，供 LLM 推理选择 + 置信度触发机制"""

from typing import List, Tuple

# 1. 感知配置库（供 LLM 选择）
PERCEPTION_LIBRARY = {
    "vlm_object_search": {
        "description": "视觉搜索目标物体，获取位置和置信度",
        "topics": ["/perception/confidence", "/perception/object_lost"],
        "inject": ["vlm_snapshot"],
        "monitor_mode": 3,
        "use_when": "需要在场景中定位特定物体，获取视觉信息"
    },
    "gripper_feedback": {
        "description": "抓取过程中的触觉反馈监控",
        "topics": ["/gripper/contact", "/gripper/slip_detect"],
        "inject": ["physical_snapshot"],
        "monitor_mode": 2,
        "use_when": "执行抓取动作，需要监控抓握状态和滑动检测"
    },
    "navigation_safety": {
        "description": "移动过程中的安全监控",
        "topics": ["/safety/collision", "/controller/feedback"],
        "inject": ["physical_snapshot"],
        "monitor_mode": 1,
        "use_when": "机器人移动时，需要避障和碰撞检测"
    },
    "arm_pose_monitor": {
        "description": "机械臂姿态监控",
        "topics": ["/controller/feedback"],
        "inject": ["physical_snapshot"],
        "monitor_mode": 0,
        "use_when": "需要获取当前机械臂姿态和状态"
    }
}


def get_perception_library_prompt() -> str:
    """生成供 LLM 选择的感知配置描述"""
    lines = ["可用的感知配置:"]
    for name, cfg in PERCEPTION_LIBRARY.items():
        lines.append(f"- {name}: {cfg['description']} (使用场景: {cfg['use_when']})")
    return "\n".join(lines)


# 2. 意图类型 → 感知配置的直接索引（规则表）
INTENT_PERCEPTION_INDEX = {
    "定位类": {
        "perceptions": ["vlm_object_search"],
        "required_args": ["object"],
    },
    "抓取类": {
        "perceptions": ["gripper_feedback", "vlm_object_search"],
        "required_args": ["object"],
    },
    "移动类": {
        "perceptions": ["navigation_safety"],
        "required_args": ["location"],
    },
    "放置类": {
        "perceptions": ["gripper_feedback", "arm_pose_monitor"],
        "required_args": ["object", "location"],
    },
    "交付类": {
        "perceptions": ["gripper_feedback", "vlm_object_search"],
        "required_args": ["object", "recipient"],
    },
    "打开类": {
        "perceptions": ["arm_pose_monitor"],
        "required_args": ["object"],
    },
    "关闭类": {
        "perceptions": ["arm_pose_monitor"],
        "required_args": ["object"],
    },
    "等待类": {
        "perceptions": [],
        "required_args": [],
    },
    "停止类": {
        "perceptions": [],
        "required_args": [],
    },
}

# 3. 特殊关键词列表（触发 LLM 复核）
SPECIAL_KEYWORDS = ["小心", "易碎", "危险", "轻轻", "慢慢", "快速", "紧急", "仔细", "稳定"]

# 4. 置信度阈值
CONFIDENCE_THRESHOLD = 0.7


def calc_confidence_and_trigger(intent) -> Tuple[float, List[str], bool]:
    """
    计算置信度并判断是否需要 LLM 复核。

    组合方案：任一条件触发 LLM 复核
    - 条件1: 规则未覆盖该意图类型
    - 条件2: 参数不完整
    - 条件3: 包含特殊关键词

    Args:
        intent: 单个抽象意图 (AbstractIntent)

    Returns:
        (置信度, 感知配置列表, 是否需要LLM复核)
    """
    triggers: List[str] = []  # 记录触发原因

    # 条件1: 规则覆盖度检查
    if intent.type.value not in INTENT_PERCEPTION_INDEX:
        return 0.0, [], True  # 未覆盖，必须 LLM 复核

    rule = INTENT_PERCEPTION_INDEX[intent.type.value]
    perceptions = rule["perceptions"]
    confidence = 1.0

    # 条件2: 参数完整度检查
    missing = [arg for arg in rule["required_args"] if arg not in intent.args]
    if missing:
        confidence -= 0.3 * len(missing)
        triggers.append(f"missing_args:{missing}")

    # 条件3: 特殊关键词检查
    text = str(intent.args)
    found_keywords = [kw for kw in SPECIAL_KEYWORDS if kw in text]
    if found_keywords:
        confidence -= 0.2
        triggers.append(f"special_keywords:{found_keywords}")

    # 阈值判断：任一条件触发即需要 LLM 复核
    need_llm = confidence < CONFIDENCE_THRESHOLD or len(triggers) > 0

    return confidence, perceptions, need_llm
