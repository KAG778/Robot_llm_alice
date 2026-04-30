"""Action 名枚举定义"""
from enum import Enum


class ActionName(str, Enum):
    """所有 Action 名集中定义"""
    EXECUTE_ACTION_SEQUENCE = "/controller/execute_action_sequence"
    NAVIGATE_TO = "/navigation/navigate_to"
    GRASP_OBJECT = "/manipulation/grasp"
