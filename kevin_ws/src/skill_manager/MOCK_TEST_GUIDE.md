# Skill Manager 测试指南

## 概述

由于下层技能服务器还未开发，本测试环境提供了一个Mock服务器来验证skill_manager的功能。

## 测试架构

```
┌─────────────────────┐
│  HTTP测试脚本        │  test_skill_manager.py
│  (发送任务请求)      │
└──────────┬──────────┘
           │ HTTP POST :9000
           ↓
┌─────────────────────┐
│  Skill Manager      │  skill_manager_node
│  (核心业务逻辑)      │
└──────────┬──────────┘
           │ ROS2 Action: /skill/execute
           ↓
┌─────────────────────┐
│  Mock Skill Server  │  mock_skill_server.py
│  (模拟技能执行)      │
└─────────────────────┘
```

## 快速开始

### 方法1：使用启动脚本（推荐）

```bash
cd /home/thor/KEVIN_WS

# 给脚本添加执行权限
chmod +x start_mock_test.sh

# 启动测试环境（会打开3个终端窗口）
./start_mock_test.sh
```

### 方法2：手动启动

打开3个终端，分别运行：

**终端1 - Mock Skill Server:**
```bash
cd /home/thor/KEVIN_WS
source install/setup.bash
python3 src/skill_manager/mock_skill_server.py
```

**终端2 - Skill Manager Node:**
```bash
cd /home/thor/KEVIN_WS
source install/setup.bash
ros2 run skill_manager skill_manager_node
```

**终端3 - 测试脚本:**
```bash
cd /home/thor/KEVIN_WS
python3 src/skill_manager/test_skill_manager.py
```

## 测试用例

### TEST 1: 简单移动
测试基本的参数转换功能（`target: [x, y]` → `target_x, target_y`）

### TEST 2: 完整抓取放置流程
测试你提供的完整JSON，包括：
- MoveToPointSkill
- DetectObjectSkill (带VLM配置)
- GraspObjectSkill
- RotateSkill
- ReleaseObjectSkill

### TEST 3: 无效参数
测试错误处理和重试机制

### TEST 4: 未知技能
测试未知skill_id的处理

## 验证点

### 1. 参数转换
在Mock Server的日志中，应该看到：
```
Received skill: MoveToPointSkill
Params: {
  "target_x": 10.5,  ← 已经转换
  "target_y": 8.2
}
```

### 2. 技能执行顺序
在Skill Manager的日志中，应该看到技能按顺序执行：
```
[INFO] Executing skill: MoveToPointSkill
[INFO] Skill MoveToPointSkill completed successfully
[INFO] Triggering next skill: DetectObjectSkill
[INFO] Executing skill: DetectObjectSkill
...
```

### 3. VLM集成（可选）
如果VLM客户端配置正确，DetectObjectSkill会先调用VLM获取bbox和distance

### 4. 重试机制
对于失败的技能，应该看到重试日志：
```
[INFO] Skill failed: MoveToPointSkill (attempt 1/3)
[INFO] Skill failed: MoveToPointSkill (attempt 2/3)
```

### 5. ROS2话题
可以监听状态话题：
```bash
# 新开终端
ros2 topic echo /skill/status
ros2 topic echo /skill/result
```

## Mock Server 功能

Mock Server模拟了以下技能：
- ✅ **MoveToPointSkill**: 需要 `target_x`, `target_y`
- ✅ **DetectObjectSkill**: 需要 `entity`，检查是否有VLM增强数据
- ✅ **GraspObjectSkill**: 需要 `object_policy`
- ✅ **RotateSkill**: 需要 `template_id`
- ✅ **ReleaseObjectSkill**: 无必需参数

每个技能都会：
1. 验证必需参数
2. 打印接收到的参数（用于调试）
3. 模拟执行延迟（0.2-0.5秒）
4. 返回成功结果

## 预期输出示例

### Skill Manager Node (终端2)
```
[INFO] [skill_manager_node]: Skill Manager Node started
[INFO] [skill_manager_node]: HTTP Server started on port 9000
[INFO] [skill_manager_node]: Received HTTP message: 235 bytes
[INFO] [skill_manager_node]: Task ID: test_move_001, Skills count: 1
[INFO] [skill_manager_node]: Executing skill: MoveToPointSkill
[INFO] [skill_manager_node]: Sending params to skill server: {'target_x': 10.5, 'target_y': 8.2}
[INFO] [skill_manager_node]: Skill succeeded: MoveToPointSkill
[INFO] [skill_manager_node]: Skill completed: MoveToPointSkill
```

### Mock Skill Server (终端1)
```
[INFO] [mock_skill_server]: Mock Skill Server started on /skill/execute
============================================================
[INFO] [mock_skill_server]: Received skill: MoveToPointSkill
[INFO] [mock_skill_server]: Params: {
  "target_x": "10.5",
  "target_y": "8.2"
}
[INFO] [mock_skill_server]: Moving to (10.5, 8.2, 0.0)
[INFO] [mock_skill_server]: ✓ Skill succeeded: MoveToPointSkill
[INFO] [mock_skill_server]: Result: {"reached": true, "final_x": 10.5, "final_y": 8.2, ...}
```

## 调试技巧

### 1. 查看完整的ROS2 Action通信
```bash
ros2 action list
ros2 action info /skill/execute
ros2 action send_goal /skill/execute task_interfaces/action/ExecuteSkill "{skill_name: 'MoveToPointSkill', params: []}"
```

### 2. 检查HTTP服务器
```bash
curl -X POST http://localhost:9000/set_task_sequence \
  -H "Content-Type: application/json" \
  -d '{"ID": "test", "skills": [{"skill_id": 1, "params": {"target": [5, 3]}}]}'
```

### 3. 查看ROS2节点
```bash
ros2 node list
ros2 node info /skill_manager_node
ros2 node info /mock_skill_server
```

## 故障排除

### 问题1: Mock Server不接收请求
**症状**: Skill Manager报告 "Server not available"

**解决**:
```bash
# 检查Action Server是否启动
ros2 action list

# 应该看到 /skill/execute
```

### 问题2: 参数格式错误
**症状**: Mock Server报告 "Missing required parameters"

**原因**: Skill Manager的参数转换逻辑有问题

**调试**: 在Mock Server日志中查看实际接收到的参数格式

### 问题3: HTTP请求失败
**症状**: 测试脚本无法连接

**解决**:
```bash
# 检查端口
netstat -tulpn | grep 9000

# 检查Skill Manager是否启动
ros2 node list | grep skill_manager
```

## 下一步

当Mock测试通过后：
1. ✅ 验证了参数转换逻辑正确
2. ✅ 验证了技能序列执行正确
3. ✅ 验证了错误处理和重试机制
4. ✅ 验证了VLM集成（如果配置）

就可以等待下层开发完成，届时只需：
- 停止Mock Server
- 启动真实的Skill Server
- **无需修改skill_manager代码**

## 文件清单

- `mock_skill_server.py` - Mock技能服务器
- `test_skill_manager.py` - 测试脚本
- `start_mock_test.sh` - 启动脚本
- `MOCK_TEST_GUIDE.md` - 本文档
