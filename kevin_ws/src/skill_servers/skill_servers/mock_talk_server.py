"""Mock Talk Skill Server - 模拟语音播报技能的各种场景

基于随机数（0-9）模拟10种真实语音播报场景：
0. 完美语音播报成功
1. 音频设备未找到/故障
2. 语音合成引擎失败
3. 音量设置过低/静音
4. 语音内容过长导致超时
5. 不支持的语言/方言
6. 背景噪音过大影响播报
7. 扬声器硬件故障
8. 重试后语音合成成功
9. 播报成功但音质有损

使用方法：
1. 每次播报请求会随机生成0-9的数字，对应不同场景
2. 可通过环境变量强制指定场景：export TALK_SCENARIO=scenario_2
"""

from __future__ import annotations

import json
import os
import random
import time

import rclpy
from rclpy.action import ActionServer
from rclpy.node import Node

from task_interfaces.action import ExecuteSkill
from task_interfaces.msg import KeyValue


class MockTalkServer(Node):
    """Mock Talk Skill Server - 模拟各种语音播报场景"""

    def __init__(self):
        super().__init__('mock_talk_skill_server')

        # ExecuteSkill action server
        self._action_server = ActionServer(
            self,
            ExecuteSkill,
            '/skill/Talk/execute',
            self._execute_callback
        )

        # 从环境变量读取默认场景
        self.default_scenario = os.getenv('TALK_SCENARIO', 'auto')
        self.get_logger().info(
            f'Mock Talk Skill Server started on /skill/Talk/execute '
            f'(scenario={self.default_scenario})'
        )

    def _execute_callback(self, goal_handle):
        """处理语音播报请求，根据随机场景返回不同结果"""
        params = _keyvalues_to_dict(goal_handle.request.params)
        self.get_logger().info(f'Talk goal received, params: {params}')

        # 解析 text 参数
        text = params.get('text')
        if text is None:
            return _abort(goal_handle, "Missing required param: 'text'")

        language = params.get('language', 'zh-CN')
        volume = params.get('volume', 0.8)

        self.get_logger().info(f'Speaking text: "{text[:50]}..." (lang={language}, vol={volume})')

        # 确定场景（基于随机数0-9）
        scenario_num = self._determine_scenario()
        self.get_logger().info(f'Random scenario: {scenario_num}')

        # 根据场景返回结果
        return self._execute_scenario(goal_handle, scenario_num, text, language, volume)

    def _determine_scenario(self) -> int:
        """生成0-9的随机数来确定场景"""
        if self.default_scenario != 'auto':
            try:
                if self.default_scenario.startswith('scenario_'):
                    return int(self.default_scenario.split('_')[1])
                return int(self.default_scenario)
            except (ValueError, IndexError):
                self.get_logger().warn(
                    f'Invalid scenario format: {self.default_scenario}, using random'
                )

        return random.randint(0, 9)

    def _execute_scenario(self, goal_handle, scenario_num: int, text: str, language: str, volume: float):
        """根据场景编号执行对应场景"""
        scenarios = {
            0: self._scenario_0_perfect_success,
            1: self._scenario_1_audio_device_error,
            2: self._scenario_2_tts_engine_failed,
            3: self._scenario_3_volume_too_low,
            4: self._scenario_4_text_too_long,
            5: self._scenario_5_language_not_supported,
            6: self._scenario_6_background_noise,
            7: self._scenario_7_speaker_hardware_fault,
            8: self._scenario_8_retry_success,
            9: self._scenario_9_success_with_quality_loss,
        }

        scenario_func = scenarios.get(scenario_num)
        if scenario_func:
            return scenario_func(goal_handle, text, language, volume)
        else:
            self.get_logger().warn(f'Unknown scenario: {scenario_num}, using scenario 0')
            return self._scenario_0_perfect_success(goal_handle, text, language, volume)

    # ==================== 10种场景实现 ====================

    def _scenario_0_perfect_success(self, goal_handle, text: str, language: str, volume: float):
        """场景0: 完美语音播报成功"""
        self.get_logger().info('✓ Scenario 0: Perfect speech')

        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'synthesizing', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'playing', 0.5)
        time.sleep(0.4)
        self._publish_feedback(goal_handle, 'completed', 1.0)

        result = ExecuteSkill.Result()
        result.success = True
        result.result_data = json.dumps({
            'spoken': True,
            'text_length': len(text),
            'duration_seconds': len(text) * 0.08,
            'language': language,
            'volume': volume,
            'audio_quality': 'excellent'
        })
        goal_handle.succeed()
        return result

    def _scenario_1_audio_device_error(self, goal_handle, text: str, language: str, volume: float):
        """场景1: 音频设备未找到/故障"""
        self.get_logger().warn('✗ Scenario 1: Audio device error')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'device_not_found', 0.1)
        return _abort(goal_handle, '音频设备未找到或无法访问，请检查扬声器连接或ALSA配置')

    def _scenario_2_tts_engine_failed(self, goal_handle, text: str, language: str, volume: float):
        """场景2: 语音合成引擎失败"""
        self.get_logger().warn('✗ Scenario 2: TTS engine failed')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'synthesizing', 0.3)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'synthesis_failed', 0.3)
        return _abort(goal_handle, '语音合成引擎返回错误，可能是TTS服务未启动或文本包含不支持字符')

    def _scenario_3_volume_too_low(self, goal_handle, text: str, language: str, volume: float):
        """场景3: 音量设置过低/静音"""
        self.get_logger().warn('✗ Scenario 3: Volume too low')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'volume_check', 0.2)
        time.sleep(0.1)
        self._publish_feedback(goal_handle, 'volume_too_low', 0.2)
        return _abort(goal_handle, f'系统音量过低（当前{volume*100:.0f}%），低于最小可听阈值（20%）')

    def _scenario_4_text_too_long(self, goal_handle, text: str, language: str, volume: float):
        """场景4: 语音内容过长导致超时"""
        self.get_logger().warn('✗ Scenario 4: Text too long')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'synthesizing', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'playing', 0.5)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'timeout', 0.6)
        return _abort(goal_handle, f'文本长度{len(text)}字符，预计播报时间超过最大允许时长（30秒）')

    def _scenario_5_language_not_supported(self, goal_handle, text: str, language: str, volume: float):
        """场景5: 不支持的语言/方言"""
        self.get_logger().warn('✗ Scenario 5: Language not supported')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'language_check', 0.15)
        time.sleep(0.1)
        self._publish_feedback(goal_handle, 'language_not_supported', 0.15)
        return _abort(goal_handle, f'不支持的语言代码: {language}，当前仅支持 zh-CN, en-US, ja-JP')

    def _scenario_6_background_noise(self, goal_handle, text: str, language: str, volume: float):
        """场景6: 背景噪音过大影响播报"""
        self.get_logger().warn('✗ Scenario 6: Background noise too high')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'noise_detected', 0.15)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'noise_too_high', 0.15)
        return _abort(goal_handle, '环境噪音过大（>75dB），建议等待安静环境或提高音量')

    def _scenario_7_speaker_hardware_fault(self, goal_handle, text: str, language: str, volume: float):
        """场景7: 扬声器硬件故障"""
        self.get_logger().warn('✗ Scenario 7: Speaker hardware fault')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'synthesizing', 0.3)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'playing', 0.5)
        time.sleep(0.1)
        self._publish_feedback(goal_handle, 'hardware_fault', 0.5)
        return _abort(goal_handle, '扬声器硬件故障，检测到音频输出异常或驱动错误')

    def _scenario_8_retry_success(self, goal_handle, text: str, language: str, volume: float):
        """场景8: 重试后语音合成成功"""
        self.get_logger().info('✓ Scenario 8: Success after retry')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'synthesizing', 0.3)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'synthesis_failed', 0.3)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'retrying', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'synthesizing', 0.5)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'playing', 0.7)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'completed', 1.0)
        result = ExecuteSkill.Result()
        result.success = True
        result.result_data = json.dumps({
            'spoken': True,
            'text_length': len(text),
            'duration_seconds': len(text) * 0.08,
            'language': language,
            'volume': volume,
            'retry_count': 1,
            'audio_quality': 'good'
        })
        goal_handle.succeed()
        return result

    def _scenario_9_success_with_quality_loss(self, goal_handle, text: str, language: str, volume: float):
        """场景9: 播报成功但音质有损"""
        self.get_logger().info('✓ Scenario 9: Success with quality loss')
        self._publish_feedback(goal_handle, 'initializing', 0.1)
        time.sleep(0.2)
        self._publish_feedback(goal_handle, 'synthesizing', 0.3)
        time.sleep(0.3)
        self._publish_feedback(goal_handle, 'playing', 0.5)
        time.sleep(0.4)
        self._publish_feedback(goal_handle, 'completed_with_degradation', 1.0)
        result = ExecuteSkill.Result()
        result.success = True
        result.result_data = json.dumps({
            'spoken': True,
            'text_length': len(text),
            'duration_seconds': len(text) * 0.08,
            'language': language,
            'volume': volume,
            'audio_quality': 'degraded',
            'note': '音频采样率降低或编码质量下降，但内容可听清'
        })
        goal_handle.succeed()
        return result

    def _publish_feedback(self, goal_handle, status: str, progress: float):
        """发布feedback的辅助方法"""
        fb = ExecuteSkill.Feedback()
        fb.status = status
        fb.progress = progress
        goal_handle.publish_feedback(fb)


# ==================== 工具函数 ====================

def _keyvalues_to_dict(kvs) -> dict:
    """KeyValue 列表转字典"""
    result = {}
    for kv in kvs:
        try:
            result[kv.key] = json.loads(kv.value)
        except (json.JSONDecodeError, ValueError):
            result[kv.key] = kv.value
    return result


def _abort(goal_handle, error_msg: str):
    """统一处理 abort 并返回失败结果"""
    goal_handle.abort()
    result = ExecuteSkill.Result()
    result.success = False
    result.error_message = error_msg
    return result


def main(args=None):
    rclpy.init(args=args)
    node = MockTalkServer()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
