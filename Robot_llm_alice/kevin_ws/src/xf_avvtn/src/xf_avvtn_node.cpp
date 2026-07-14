#include <rclcpp/rclcpp.hpp>
#include <cstdio>
#include <rclcpp/rclcpp.hpp>
#include <signal.h>
#include <ament_index_cpp/get_package_share_directory.hpp>
#include "xf_avvtn_sdk.hpp"
#include "xf_avvtn_param.hpp"
#include "task_interfaces/msg/audio_data.hpp"
#include "std_msgs/msg/string.hpp"
#include "utils/cjson/cJSON.h"

using namespace std;

class XfAvvtnNode : public rclcpp::Node
{
public:
  XfAvvtnNode()
  : Node("xf_avvtn_node")
  {
    audio_publisher_ = create_publisher<task_interfaces::msg::AudioData>("audio_stream", 10);
    param.audioCallback = audioCallback;
    wakeup_publisher_ = create_publisher<std_msgs::msg::String>("wakeup_result", 10);
    param.wakeUpCallback = wakeUpCallback;

    // 每 30s 发一次心跳，防止 DDS publisher 长时间空闲后连接变 stale
    heartbeat_timer_ = create_wall_timer(
      std::chrono::seconds(30),
      []() {
        if (!wakeup_publisher_) return;
        std_msgs::msg::String msg;
        msg.data = "{\"is_wakeup\":false}";
        wakeup_publisher_->publish(msg);
      });

    int ret = sdk.init(getResourcePath() + "/avvtn.cfg", getResourcePath() + "/aiui/cfg/aiui.cfg", param);
    if (ret == 0)
    {
        RCLCPP_INFO(this->get_logger(), "xf_avvtn_node has been started.");
    }
    else
    {
        RCLCPP_ERROR(this->get_logger(), "xf_avvtn_node init failed.");
    }
  }
  string getResourcePath()
  {
    // 通过包路径获取资源路径
    string resource_path = ament_index_cpp::get_package_share_directory("xf_avvtn");
    // RCLCPP_INFO(this->get_logger(), "Resource path: %s", resource_path.c_str());
    return resource_path + "/resource";
  }
  static void audioCallback(const void *audio, int len,int type=1)
  {
    if(type==1)
       RCLCPP_INFO(rclcpp::get_logger("rclcpp"), "Audio callback: %d", len);
    task_interfaces::msg::AudioData msg;
    msg.data.assign((uint8_t *)audio, (uint8_t *)audio + len);
    audio_publisher_->publish(msg); // Publish the audio data: 16k 16bit 1 channel
    // RCLCPP_INFO(this->get_logger(), "Audio data published: %d", msg.data.size());
  }
  static void wakeUpCallback(const std::string &wake_up_word)
  {
    RCLCPP_INFO(rclcpp::get_logger("rclcpp"), "Wake up callback: %s", wake_up_word.c_str());
    if (!wakeup_publisher_) return;

    std_msgs::msg::String msg;
    cJSON *root = cJSON_CreateObject();
    cJSON_AddStringToObject(root, "text", wake_up_word.c_str());
    cJSON_AddNumberToObject(root, "similarity", 1.0);
    cJSON_AddBoolToObject(root, "is_wakeup", true);
    cJSON_AddStringToObject(root, "sim_type", "ivw");

    char *json_str = cJSON_PrintUnformatted(root);
    if (!json_str) { cJSON_Delete(root); return; }
    msg.data = json_str;
    cJSON_free(json_str);
    cJSON_Delete(root);

    wakeup_publisher_->publish(msg);
  }
  ~XfAvvtnNode()
  {
    sdk.deinit();
    param.audioCallback = nullptr;
    param.wakeUpCallback = nullptr;
  }
private:
  XfAvvtnSdk sdk;
  XfAvvtnParam param;
  rclcpp::TimerBase::SharedPtr heartbeat_timer_;
  static rclcpp::Publisher<task_interfaces::msg::AudioData>::SharedPtr audio_publisher_;
  static rclcpp::Publisher<std_msgs::msg::String>::SharedPtr wakeup_publisher_;
};
rclcpp::Publisher<task_interfaces::msg::AudioData>::SharedPtr XfAvvtnNode::audio_publisher_ = nullptr;
rclcpp::Publisher<std_msgs::msg::String>::SharedPtr XfAvvtnNode::wakeup_publisher_ = nullptr;

void signalHandler(int signum)
{
  RCLCPP_INFO(rclcpp::get_logger("rclcpp"), "Interrupt signal (%d) received. Shutting down...", signum);
  rclcpp::shutdown();
}

int main(int argc, char * argv[])
{
  rclcpp::init(argc, argv);
  signal(SIGINT, signalHandler);
  auto node = std::make_shared<XfAvvtnNode>();
  
  rclcpp::spin(node);
  rclcpp::shutdown();
  
  return 0;
}
