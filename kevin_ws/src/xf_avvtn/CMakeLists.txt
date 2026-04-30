cmake_minimum_required(VERSION 3.10...3.20)
project(xf_avvtn)

set(CMAKE_CXX_STANDARD 11)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# find all source file and merge them
file(GLOB_RECURSE SOURCE ${CMAKE_CURRENT_SOURCE_DIR}/src/*.cpp
     ${CMAKE_CURRENT_SOURCE_DIR}/src/*.hpp
     ${CMAKE_CURRENT_SOURCE_DIR}/src/*.c
     ${CMAKE_CURRENT_SOURCE_DIR}/src/*.inl)

# find dependencies
find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(std_msgs REQUIRED)
find_package(ament_index_cpp REQUIRED)
find_package(task_interfaces REQUIRED)
find_package(OpenCV REQUIRED)
find_package(CURL REQUIRED)

# Definition for hardware config
set(MIC_NUM 8)
add_definitions(-DMIC_NUM=${MIC_NUM})

# Message Log
message(STATUS "CMAKE_BUILD_TYPE=${CMAKE_BUILD_TYPE}")
message(STATUS "CMAKE_SYSTEM_NAME=${CMAKE_SYSTEM_NAME}")

# Add all c and cpp file as executable
add_executable(xf_avvtn_node)
target_sources(xf_avvtn_node PUBLIC ${SOURCE})

# include directories
target_include_directories(xf_avvtn_node PUBLIC
     ${OpenCV_INCLUDE_DIRS}
     $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
     $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include/avvtn_api>
     $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include/xf_avvtn>
     $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/src/utils/jsoncpp>
     $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/src/utils>
     $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/src>
     $<INSTALL_INTERFACE:include>)

# link the directory
target_link_directories(xf_avvtn_node PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/libs/arm)
# Set RPATH to find shared libraries at runtime
set_target_properties(xf_avvtn_node PROPERTIES
    BUILD_RPATH "${CMAKE_CURRENT_SOURCE_DIR}/libs/arm"
    INSTALL_RPATH "$ORIGIN"
    BUILD_WITH_INSTALL_RPATH TRUE
)
# link the library
target_link_libraries(xf_avvtn_node udev portaudio avvtn_mic${MIC_NUM} aiui pthread ${OpenCV_LIBS} ${CURL_LIBRARIES})

# 为目标添加依赖关系
ament_target_dependencies(xf_avvtn_node
    rclcpp
    std_msgs
    ament_index_cpp
    task_interfaces
    OpenCV
)

# 安装目标
install(TARGETS
  xf_avvtn_node
  DESTINATION lib/${PROJECT_NAME}
)

# 安装头文件
install(DIRECTORY include/
  DESTINATION include
)

# 安装 库文件
install(DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/libs/arm/"
        DESTINATION lib/${PROJECT_NAME}
        FILES_MATCHING
        PATTERN "*.so"
        PATTERN "*.so.*"  # 包含带版本号的库文件
)

# 安装配置文件
install(DIRECTORY 
  launch
  resource
  DESTINATION share/${PROJECT_NAME}
)

# set(CMAKE_BUILD_TYPE "Debug")
# if("${CMAKE_BUILD_TYPE}" STREQUAL "Debug")
#   add_definitions(-DDEBUG)
# else()
#   add_definitions(-DNDEBUG)
# endif()

# 使能 AddressSanitizer
# if (CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
#     add_compile_options(-fsanitize=address -g)
#     add_link_options(-fsanitize=address)
# endif()

if(BUILD_TESTING)
  find_package(ament_lint_auto REQUIRED)
  # the following line skips the linter which checks for copyrights
  # comment the line when a copyright and license is added to all source files
  set(ament_cmake_copyright_FOUND TRUE)
  # the following line skips cpplint (only works in a git repo)
  # comment the line when this package is in a git repo and when
  # a copyright and license is added to all source files
  set(ament_cmake_cpplint_FOUND TRUE)
  ament_lint_auto_find_test_dependencies()
endif()

ament_package()
