"""话题名枚举定义"""
from enum import Enum


class TopicName(str, Enum):
    """所有话题名集中定义"""
    # 输入
    BRAIN_INPUT_INSTRUCTION = "/brain/input/instruction"

    # 控制器
    CONTROLLER_STATUS = "/controller/status"
    CONTROLLER_FEEDBACK = "/controller/feedback"
    CONTROLLER_RESULT = "/controller/result"

    # 安全
    SAFETY_COLLISION = "/safety/collision"
    SAFETY_FORCE_LIMIT = "/safety/force_limit"

    # 抓取
    GRIPPER_CONTACT = "/gripper/contact"
    GRIPPER_SLIP_DETECT = "/gripper/slip_detect"

    # SkillDAG 完成信号 (controller -> brain)
    SKILL_DAG_COMPLETE = "/controller/skill_dag_complete"

    # 感知
    PERCEPTION_OBJECT_LOST = "/perception/object_lost"
    PERCEPTION_CONFIDENCE = "/perception/confidence"
