import rclpy
from rclpy.node import Node
from std_msgs.msg import String
from hhs_interfaces.msg import AudioData
import json
import asyncio
import threading
from hhs_chat.huoshan_chat import HuoshanChat
from hhs_chat.huoshan_chat import ChatCallbackMsg

class ChatNode(Node):
    def __init__(self):
        super().__init__('chat_node')

        # 初始化火山引擎对话
        self.huoshan_chat = HuoshanChat(logger=self.get_logger())
        self.get_logger().info('火山引擎对话初始化成功')
        
        # 创建发布者，用于发布对话结果
        self.chat_publisher = self.create_publisher(String, 'chat_result', 10)
        self.tts_status_subscriber = self.create_subscription(
            String,
            'tts/status',
            self.tts_status_callback,
            10)
        # 创建发布者，用于发布对话结果
        self.tts_publisher = self.create_publisher(String, 'tts/play', 10)
        self.play_audio_publisher = self.create_publisher(AudioData, 'tts/audio_stream', 10)
        
        # 订阅唤醒词结果
        self.wakeup_subscription = self.create_subscription(
            String,
            'wakeup_result',
            self.wakeup_result_callback,
            10)
        
        # 订阅音频数据流（用于语音输入）
        self.audio_subscription = self.create_subscription(
            AudioData,
            'audio_stream',
            self.audio_stream_callback,
            10)
            
        self.is_chatting = False
        self.loop = None
        
        # 5秒无反馈超时定时器
        self.timeout_timer = None
        self.timeout_duration = 25.0
    
    def play_tts(self, tts_file):
        # welcome.wav
        # 2 ,sleep
        self.tts_publisher.publish(String(data=tts_file))
    
    def wakeup_result_callback(self, msg):
        """
        唤醒词结果回调
        
        Args:
            msg: 唤醒词结果消息
        """
        try:
            # 解析 JSON 字符串
            wakeup_data = json.loads(msg.data)
            is_wakeup = wakeup_data.get('is_wakeup', False)
            
            if is_wakeup:
                self.get_logger().info(f'🎉 检测到唤醒词，开始对话！')
                
                # 异步启动火山引擎对话
                self.start_huoshan()
                self.reset_timeout_timer()

        except Exception as e:
            self.get_logger().error(f'解析唤醒词结果时出错：{e}')
    
    def audio_stream_callback(self, msg):
        """
        音频数据流回调
        """
        if self.is_chatting:
            try:
                audio_data = bytes(msg.data)
                if self.loop and self.loop.is_running():
                    # 检查启动任务是否已完成或报错
                    if hasattr(self, 'start_future') and self.start_future.done():
                        try:
                            self.start_future.result() # 触发异常如果任务报错
                        except Exception as e:
                            self.get_logger().error(f'火山引擎启动任务报错，停止推送音频：{e}')
                            self.stop_huoshan()
                            return

                    self.loop.call_soon_threadsafe(self.huoshan_chat.push_audio, audio_data)
                    # self.get_logger().info(f'audio_stream_callback: Pushed {len(audio_data)} bytes')
                else:
                    self.get_logger().warn('事件循环未运行，无法推送音频')
            except Exception as e:
                self.get_logger().error(f'audio_stream_callback error: {e}')
    
    def huoshan_chat_callback(self, msg:ChatCallbackMsg):
        self.get_logger().info(f'huoshan_chat_callback: msg_type={msg.msg_type}')
        if msg.msg_type == 'AUDIO_DATA':
            audio_msg = AudioData()
            audio_msg.data = list(msg.audio_data)
            self.play_audio_publisher.publish(audio_msg)

        elif msg.msg_type == 'SERVER_ERROR':
            self.stop_huoshan()
        
        elif msg.msg_type == 'TTSSentenceStart':
            self.play_audio_publisher.publish(AudioData(status="start"))
        elif msg.msg_type == 'TTSSentenceEnd':
            self.play_audio_publisher.publish(AudioData(status="stop"))

        
        # 收到来自火山引擎的任何消息（包括语音、事件等）都视为活跃并重置定时器
        self.reset_timeout_timer()

      
    def tts_status_callback(self, msg):
        if msg.data == 'stop' or msg.data == 'complete':
            self.reset_timeout_timer()

        elif msg.data == 'playing':
            self.reset_timeout_timer()

    def reset_timeout_timer(self):
        """重置超时定时器"""
        if self.timeout_timer is not None:
            self.timeout_timer.reset()
        else:
            self.timeout_timer = self.create_timer(self.timeout_duration, self.timeout_callback)

    def timeout_callback(self):
        """超时处理：终止会话"""
        self.stop_huoshan()

    def start_huoshan(self):
        """在后台线程中启动 asyncio 事件循环并启动火山引擎对话"""
        # if self.is_chatting:
        #     return
        self.is_chatting = True
        def run_async_loop(loop):
            asyncio.set_event_loop(loop)
            try:
                loop.run_forever()
            except Exception as e:
                self.get_logger().error(f'事件循环运行出错：{e}')

        try:
            self.loop = asyncio.new_event_loop()
            self.t = threading.Thread(target=run_async_loop, args=(self.loop,), daemon=True)
            self.t.start()
            
            # 在 loop 中启动 start()
            # 记录 Future 以便捕获启动异常
            self.start_future = asyncio.run_coroutine_threadsafe(self.huoshan_chat.start(self.huoshan_chat_callback), self.loop)
            self.get_logger().info('已在后台线程启动火山引擎 asyncio 循环并提交启动任务')
        except Exception as e:
            self.get_logger().error(f'启动模块流程时出错：{e}')

    def stop_huoshan(self):
        if self.is_chatting == False:
            return
        self.is_chatting = False
        if self.timeout_timer is not None:
            self.timeout_timer.cancel()
            self.timeout_timer = None
        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.huoshan_chat.stop)
        self.get_logger().info('已停止火山引擎对话')
        self.play_tts("2.mp3")

    def destroy_node(self):
        super().destroy_node()

def main(args=None):
    rclpy.init(args=args)
    chat_node = ChatNode()
    try:
        rclpy.spin(chat_node)
    except KeyboardInterrupt:
        pass
    finally:
        if rclpy.ok():
            chat_node.destroy_node()
            rclpy.shutdown()

if __name__ == '__main__':
    main()
