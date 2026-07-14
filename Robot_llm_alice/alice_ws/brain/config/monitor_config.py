"""
监听模式配置表

定义下层 Controller 的监听模式映射:
- MODE_BASIC (0): 基础监听，仅记录日志
- MODE_CTRL_SAFETY (1): 控制安全监听，监控碰撞和力限制
- MODE_GRASP (2): 抓取监听，监控滑动和抓握力
- MODE_VLM_SEARCH (3): VLM 搜索监听，监控置信度
"""

MONITOR_MODE_TABLE = {
    0: {  # MODE_BASIC
        "name": "basic",
        "watch_topics": ["/controller/status"],
        "thresholds": {},
        "escalation": "log_only"
    },
    1: {  # MODE_CTRL_SAFETY
        "name": "ctrl_safety",
        "watch_topics": [
            "/controller/feedback",
            "/safety/collision",
            "/safety/force_limit"
        ],
        "thresholds": {
            "force_limit": 50.0,
            "collision_dist": 0.05
        },
        "escalation": "pause_and_report"
    },
    2: {  # MODE_GRASP
        "name": "grasp",
        "watch_topics": [
            "/controller/feedback",
            "/safety/collision",
            "/gripper/contact",
            "/gripper/slip_detect"
        ],
        "thresholds": {
            "slip_threshold": 0.1,
            "grip_force_min": 5.0
        },
        "escalation": "retry_or_report"
    },
    3: {  # MODE_VLM_SEARCH
        "name": "vlm_search",
        "watch_topics": [
            "/controller/feedback",
            "/perception/object_lost",
            "/perception/confidence"
        ],
        "thresholds": {
            "confidence_min": 0.7
        },
        "escalation": "vlm_summary_to_llm"
    }
}


# 便捷常量
MODE_BASIC = 0
MODE_CTRL_SAFETY = 1
MODE_GRASP = 2
MODE_VLM_SEARCH = 3
