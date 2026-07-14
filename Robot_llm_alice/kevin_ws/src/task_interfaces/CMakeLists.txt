cmake_minimum_required(VERSION 3.8)
project(task_interfaces)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# find dependencies
find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(std_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(action_msgs REQUIRED)

# Generate interfaces
rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/AudioData.msg"
  "msg/SettingList.msg"
  "msg/KeyValue.msg"
  "msg/Task.msg"
  "msg/TaskStatus.msg"
  "msg/SkillInfo.msg"
  "msg/AgentStatus.msg"
  "srv/AddTask.srv"
  "srv/CancelTask.srv"
  "srv/GetQueueStatus.srv"
  "srv/ListSkills.srv"
  "action/ExecuteTask.action"
  "action/ExecuteSkill.action"
  DEPENDENCIES std_msgs geometry_msgs action_msgs
)

if(BUILD_TESTING)
  find_package(ament_lint_auto REQUIRED)
  ament_lint_auto_find_test_dependencies()
endif()

ament_package()
