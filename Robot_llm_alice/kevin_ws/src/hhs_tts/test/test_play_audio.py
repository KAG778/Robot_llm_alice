#!/usr/bin/env python3

import rclpy
from rclpy.node import Node
from std_msgs.msg import String
import time

class TestTTS(Node):
    def __init__(self):
        super().__init__('test_tts')
        self.publisher_ = self.create_publisher(String, '/tts/play', 10)
        self.command_publisher_ = self.create_publisher(String, '/tts/command', 10)
        
    def play_audio(self, filename):
        msg = String()
        msg.data = filename
        self.publisher_.publish(msg)
        self.get_logger().info(f'Publishing: {filename}')
        
    def send_command(self, command):
        msg = String()
        msg.data = command
        self.command_publisher_.publish(msg)
        self.get_logger().info(f'Publishing command: {command}')

def main(args=None):
    rclpy.init(args=args)
    test_node = TestTTS()
    
    print("TTS Test Script")
    print("===============")
    print("1. Play welcome sound")
    print("2. Play warning sound") 
    print("3. Stop playback")
    print("4. Exit")
    
    try:
        while True:
            choice = input("\nEnter choice (1-4): ")
            
            if choice == '1':
                test_node.play_audio('welcome.mp3')
            elif choice == '2':
                test_node.play_audio('warning.wav')
            elif choice == '3':
                test_node.send_command('stop')
            elif choice == '4':
                break
            else:
                print("Invalid choice")
                
            time.sleep(0.1)  # Small delay
            
    except KeyboardInterrupt:
        pass
    finally:
        test_node.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()