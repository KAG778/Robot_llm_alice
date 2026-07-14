"""测试消息类型定义"""
import pytest
from pydantic import ValidationError


def test_ros_header_creation():
    from brain.contracts.messages import RosHeader
    header = RosHeader(stamp=1.0, frame_id="base_link")
    assert header.stamp == 1.0
    assert header.frame_id == "base_link"


def test_ros_header_default_frame_id():
    from brain.contracts.messages import RosHeader
    header = RosHeader(stamp=1.0)
    assert header.frame_id == ""


def test_collision_msg_creation():
    from brain.contracts.messages import RosHeader, CollisionMsg
    header = RosHeader(stamp=1.0)
    msg = CollisionMsg(header=header, detected=True, distance=0.05)
    assert msg.detected is True
    assert msg.distance == 0.05
    assert msg.object_id is None


def test_slip_detect_msg_validation():
    from brain.contracts.messages import RosHeader, SlipDetectMsg
    header = RosHeader(stamp=1.0)
    msg = SlipDetectMsg(header=header, slip_detected=True, slip_value=0.5)
    assert 0.0 <= msg.slip_value <= 1.0


def test_gripper_contact_msg():
    from brain.contracts.messages import RosHeader, GripperContactMsg
    header = RosHeader(stamp=1.0)
    msg = GripperContactMsg(header=header, in_contact=True, contact_force=10.5)
    assert msg.in_contact is True
    assert msg.contact_force == 10.5
