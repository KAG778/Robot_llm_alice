#ifndef XF_AVVTN_HPP_
#define XF_AVVTN_HPP_
#include "std_msgs/msg/string.hpp"

namespace xf_avvtn
{

class XfAvvtn 
{
public:
  explicit XfAvvtn();
  virtual ~XfAvvtn();

private:
  rclcpp::Publisher<std_msgs::msg::String>::SharedPtr publisher_;
  rclcpp::TimerBase::SharedPtr timer_;
  
  void timer_callback();
};

}  // namespace xf_avvtn

#endif  // XF_AVVTN_HPP_
