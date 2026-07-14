#include <rclcpp/rclcpp.hpp>

#include "avvtn_capture/avvtn_capture.h"

using namespace std;
class XfAvvtnSdk
{
public:
  XfAvvtnSdk(){
    RCLCPP_INFO(rclcpp::get_logger("rclcpp"), "XfAvvtnSdk has been started.");
  }
  // 初始化函数
  int init(string avvtnConfigPath, string aiuiConfigPath, XfAvvtnParam &param){
    param_ = param;
    int ret = capture.Init(avvtnConfigPath.c_str(), aiuiConfigPath.c_str(), param);
    if (ret != 0)
    {
        std::cerr << "AvvtnProcessNew Error" << std::endl;
        capture.Destory();
    }
    return ret;
  }
  int deinit(){
    capture.Destory();
    return 0;
  }
  ~XfAvvtnSdk(){
    deinit();
  }
  AvvtnCapture capture;
  XfAvvtnParam param_;
};