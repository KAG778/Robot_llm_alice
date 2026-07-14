cmake_minimum_required(VERSION 3.8)
project(hhs_tts)

# Default to C++14
if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 14)
endif()

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# Find dependencies
find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(rclcpp_components REQUIRED)
find_package(std_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)

# Add audio playback library dependencies for Linux
# Note: Using system commands (aplay, mpg123) instead of direct library linking
# No additional libraries needed for system command execution

# Include directories
include_directories(
  include
  include/hhs_tts
)

# Create library
add_library(audio_player
  src/audio_player.cpp
)

ament_target_dependencies(audio_player
  rclcpp
  rclcpp_components
  std_msgs
)

target_link_libraries(audio_player)

# Create executable
add_executable(tts_node
  src/tts_node.cpp
)

ament_target_dependencies(tts_node
  rclcpp
  rclcpp_components
  std_msgs
  geometry_msgs
)

# Add task_interfaces dependency
find_package(task_interfaces REQUIRED)
ament_target_dependencies(tts_node
  task_interfaces
)


target_link_libraries(tts_node
  audio_player
)

# Install
install(TARGETS
  audio_player
  tts_node
  DESTINATION lib/${PROJECT_NAME}
)

install(DIRECTORY
  launch
  DESTINATION share/${PROJECT_NAME}
)

install(DIRECTORY
  config
  DESTINATION share/${PROJECT_NAME}
)

install(DIRECTORY
  audio_files
  DESTINATION share/${PROJECT_NAME}
)

if(BUILD_TESTING)
  find_package(ament_lint_auto REQUIRED)
  ament_lint_auto_find_test_dependencies()
endif()

ament_package()