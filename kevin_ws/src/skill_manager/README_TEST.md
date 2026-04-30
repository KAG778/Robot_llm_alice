# Skill Manager 测试指南 (ROS2版本)

## 🚀 快速开始

### 测试方案选择

#### ⭐ 方案1: 独立测试 (推荐先运行此方案)
**无需ROS2,快速验证核心逻辑**

```bash
cd /home/thor/KEVIN_WS/src/skill_manager
python3 test_mock_skill_server.py
```

---

#### ⭐ 方案2: ROS2完整集成测试

需要3个终端:

**终端1** - 启动8090重规划服务器:
```bash
cd /home/thor/KEVIN_WS/src/skill_manager
python3 test_mock_8090_server.py
```

**终端2** - 启动skill_manager_node (需要ROS2环境):
```bash
# Source ROS2环境
source /opt/ros/jazzy/setup.bash
source /home/thor/KEVIN_WS/install/setup.bash

# 启动节点
cd /home/thor/KEVIN_WS/src/skill_manager
python3 -m skill_manager.skill_manager_node
```

**终端3** - 发送测试数据:
```bash
cd /home/thor/KEVIN_WS/src/skill_manager
python3 test_client.py
```

---

#### ⭐ 方案3: 使用自动化脚本

**一键启动** (会自动启动8090服务器和skill_manager_node):

```bash
# 先source ROS2环境
source /opt/ros/jazzy/setup.bash
source /home/thor/KEVIN_WS/install/setup.bash

# 运行脚本
cd /home/thor/KEVIN_WS/src/skill_manager
./ros2_test.sh
```

然后在另一个终端发送测试数据:
```bash
cd /home/thor/KEVIN_WS/src/skill_manager
python3 test_client.py
```

---

## 📋 测试前准备

### 1. 检查ROS2环境

```bash
# 检查ROS2是否安装
which ros2

# 检查ROS_DISTRO环境变量
echo $ROS_DISTRO
# 应该输出: jazzy
```

### 2. Source环境

```bash
source /opt/ros/jazzy/setup.bash
source /home/thor/KEVIN_WS/install/setup.bash
```

### 3. 安装Python依赖

```bash
pip install requests flask
```

### 4. 构建工作空间 (如果还未构建)

```bash
cd /home/thor/KEVIN_WS
colcon build --packages-select skill_manager
source install/setup.bash
```

---

## 🧪 测试场景说明

### 场景1: 独立核心逻辑测试

**文件**: `test_mock_skill_server.py`

**运行**:
```bash
python3 test_mock_skill_server.py
```

**测试内容**:
1. ✅ 所有技能成功执行
2. ✅ 技能失败后通过规则恢复
3. ✅ 超过3次重试触发回调

**预期输出**:
```
🧪 Test Scenario 1: All Skills Success
  🚶 Executing MoveToPointSkill
  ✅ MoveToPointSkill succeeded
  👁️ Executing DetectObjectSkill
  ✅ DetectObjectSkill succeeded
  ...
✅ Scenario 1 completed!

🧪 Test Scenario 2: Skill Failure with Recovery
  ❌ DetectObjectSkill failed (attempt 1)
  ✅ DetectObjectSkill succeeded (attempt 2)
✅ Scenario 2 completed!

🧪 Test Scenario 3: Max Retries Exceeded
  ❌ GraspObjectSkill failed: grasp_failed
  ...
  🔴 MAX RETRIES EXCEEDED!
  ➡️ Should send replan request to port 8090
✅ Scenario 3 completed!
```

---

### 场景2: 完整ROS2集成测试

**目的**: 测试9000端口接收 → 技能执行 → 失败恢复 → 8090重规划

**步骤**:

1. **启动8090服务器** (终端1):
   ```bash
   python3 test_mock_8090_server.py
   ```

   等待看到:
   ```
   Listening on http://localhost:8090
   ```

2. **启动skill_manager_node** (终端2):
   ```bash
   source /opt/ros/jazzy/setup.bash
   source /home/thor/KEVIN_WS/install/setup.bash
   python3 -m skill_manager.skill_manager_node
   ```

   等待看到:
   ```
   Starting Skill Manager Server on 0.0.0.0:9000
   HTTP Server started on port 9000
   Skill Manager Node started
   ```

3. **发送测试数据** (终端3):
   ```bash
   python3 test_client.py
   ```

   应该看到:
   ```
   ✅ Success! Response:
   {
     "success": true,
     "message": "Message received and processed"
   }
   ```

4. **观察日志**:

   - 终端2 (skill_manager_node) 会显示技能执行过程
   - 如果技能失败,会看到规则匹配和恢复
   - 如果3次失败,终端1 (8090) 会收到重规划请求

---

## 🔍 验证测试结果

### 验证9000端口

```bash
# 健康检查
curl http://localhost:9000/

# 检查状态
curl http://localhost:9000/status
```

预期输出:
```json
{
  "status": "running",
  "service": "Skill Manager Server"
}
```

### 验证8090端口

```bash
# 查看收到的重规划请求
curl http://localhost:8090/requests

# 清空请求历史
curl -X POST http://localhost:8090/clear
```

### 手动发送JSON测试

```bash
curl -X POST http://localhost:9000/message \
  -H "Content-Type: application/json" \
  -d @test_data.json
```

---

## 📊 测试检查清单

运行测试后,验证以下功能:

### 基础功能
- [ ] 9000端口正常接收JSON
- [ ] JSON格式验证正常
- [ ] ID和skills字段正确解析
- [ ] 技能队列被正确覆盖

### 技能执行
- [ ] 技能按顺序执行
- [ ] 成功后自动执行下一个
- [ ] 失败被正确捕获

### 失败恢复
- [ ] error_flag正确提取
- [ ] 规则库匹配成功
- [ ] 根据规则添加新技能
- [ ] 失败后成功重试

### 重规划机制
- [ ] 3次失败后触发回调
- [ ] 向8090发送POST请求
- [ ] 请求包含完整失败信息
- [ ] error_flag正确传递

### ROS2集成
- [ ] /skill/status话题正常发布
- [ ] /skill/result话题正常发布
- [ ] Action调用正常工作

---

## 🐛 故障排查

### Q1: ModuleNotFoundError: No module named 'rclpy'

**原因**: 未source ROS2环境

**解决**:
```bash
source /opt/ros/jazzy/setup.bash
source /home/thor/KEVIN_WS/install/setup.bash
```

### Q2: ModuleNotFoundError: No module named 'task_interfaces'

**原因**: 工作空间未构建或未source

**解决**:
```bash
cd /home/thor/KEVIN_WS
colcon build --packages-select task_interfaces skill_manager
source install/setup.bash
```

### Q3: 连接9000端口被拒绝

**原因**: skill_manager_node未启动

**检查**:
```bash
ps aux | grep skill_manager_node
netstat -tuln | grep 9000
```

### Q4: 8090端口没收到重规划请求

**可能原因**:
1. 技能没有真正失败3次
2. 8090服务器未启动
3. 回调未正确注册

**检查**:
```bash
# 查看skill_manager_node日志
# 应该看到 "exceeded max retries"

# 检查8090是否运行
curl http://localhost:8090/
```

### Q5: ImportError: cannot import name 'ExecuteSkill'

**原因**: task_interfaces包未构建

**解决**:
```bash
cd /home/thor/KEVIN_WS
colcon build --packages-select task_interfaces
source install/setup.bash
```

---

## 📁 测试文件说明

| 文件 | 说明 | 是否需要ROS2 |
|------|------|-------------|
| test_mock_skill_server.py | 独立核心逻辑测试 | ❌ 不需要 |
| test_mock_8090_server.py | 模拟8090重规划服务器 | ❌ 不需要 |
| test_client.py | 向9000发送测试数据 | ❌ 不需要 |
| test_data.json | 测试JSON数据 | ❌ 不需要 |
| ros2_test.sh | 自动化测试脚本 | ✅ 需要 |
| skill_manager_node.py | ROS2节点主程序 | ✅ 需要 |

---

## 💡 建议的测试顺序

1. **先运行独立测试**,验证核心逻辑正确:
   ```bash
   python3 test_mock_skill_server.py
   ```

2. **然后进行集成测试**,验证完整流程:
   - 启动8090服务器
   - 启动skill_manager_node
   - 发送测试数据

3. **最后测试失败恢复**,修改实际技能服务器让其失败,观察恢复过程

---

## 📞 需要帮助?

如果遇到问题:
1. 检查ROS2环境是否正确source
2. 查看详细日志输出
3. 检查端口占用情况
4. 验证依赖是否完整安装

---

祝测试顺利! 🎉
