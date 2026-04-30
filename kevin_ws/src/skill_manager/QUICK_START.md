# 测试方案总结

## 📁 已创建的测试文件

所有测试文件位于: `/home/thor/KEVIN_WS/src/skill_manager/`

### 1. 测试数据
- **test_data.json** - 你提供的完整技能序列JSON

### 2. 测试工具
- **test_client.py** - 向9000端口发送测试数据
- **test_mock_8090_server.py** - 模拟8090重规划服务器
- **test_mock_skill_server.py** - 独立的技能执行模拟测试

### 3. 文档
- **TEST_GUIDE.md** - 详细的测试指南
- **QUICK_START.md** - 本快速开始文档

### 4. 脚本
- **quick_test.sh** - 快速启动测试环境的脚本

---

## 🚀 快速开始

### 方法1: 独立测试(无需ROS2)

测试技能管理器的核心逻辑:

```bash
cd /home/thor/KEVIN_WS/src/skill_manager
python3 test_mock_skill_server.py
```

这将运行3个测试场景:
- ✅ 所有技能成功
- ✅ 技能失败后恢复
- ✅ 超过最大重试次数

---

### 方法2: 完整集成测试(需要ROS2)

#### 步骤1: 启动测试服务器

```bash
cd /home/thor/KEVIN_WS/src/skill_manager
./quick_test.sh
```

这会启动8090端口服务器,等待接收重规划请求。

#### 步骤2: 启动 skill_manager_node

在**另一个终端**:

```bash
cd /home/thor/KEVIN_WS/src/skill_manager
python3 -m skill_manager.skill_manager_node
```

#### 步骤3: 发送测试数据

在**第三个终端**:

```bash
cd /home/thor/KEVIN_WS/src/skill_manager
python3 test_client.py
```

---

## 🎯 测试目标

### ✅ 已实现的功能

1. **9000端口接收JSON**
   - 接收JSON格式的技能序列
   - 验证JSON格式
   - 解析ID和skills字段

2. **覆盖技能队列**
   - 新的技能序列覆盖旧的
   - 自动绑定执行函数

3. **顺序执行技能**
   - 按顺序执行技能
   - 成功后指针下移
   - 自动执行下一个

4. **失败处理**
   - 捕获技能失败
   - 提取error_flag
   - 匹配规则库

5. **失败恢复**
   - 根据error_flag查找策略
   - 插入新技能(如RotateSkill)
   - 修改参数
   - 重试技能

6. **最大重试控制**
   - 每个技能最多重试3次
   - 3次后触发重规划

7. **向8090发送重规划请求**
   - 包含完整的失败信息
   - 包含error_flag
   - 包含任务ID

---

## 📊 测试验证点

### 基础功能测试
```bash
# 1. 检查9000端口
curl http://localhost:9000/

# 2. 检查服务器状态
curl http://localhost:9000/status

# 3. 手动发送JSON
curl -X POST http://localhost:9000/message \
  -H "Content-Type: application/json" \
  -d @test_data.json
```

### 重规划测试
```bash
# 查看8090收到的重规划请求
curl http://localhost:8090/requests

# 清空请求历史
curl -X POST http://localhost:8090/clear
```

---

## 📝 测试检查清单

在运行测试后,验证以下内容:

### 场景1: 正常流程
- [ ] 9000端口成功接收JSON
- [ ] 技能序列被正确解析(7个技能)
- [ ] 技能按顺序执行
- [ ] 所有技能成功完成

### 场景2: 失败恢复
- [ ] 技能失败被正确捕获
- [ ] error_flag被正确提取
- [ ] 规则库匹配成功
- [ ] 新技能被插入队列
- [ ] 失败的技能重试成功

### 场景3: 最大重试
- [ ] 技能失败3次
- [ ] 触发on_max_retries_exceeded回调
- [ ] 向8090发送POST请求
- [ ] 请求包含完整信息

### 场景4: ROS2集成
- [ ] /skill/status话题正常发布
- [ ] /skill/result话题正常发布
- [ ] ROS2 Action调用正常

---

## 🔍 调试提示

### 查看日志级别

skill_manager_node的日志会显示:
- `INFO`: 正常操作(接收消息、执行技能)
- `WARNING`: 警告(空队列、缺少回调)
- `ERROR`: 错误(技能失败、超过重试)

### 常见输出

**正常执行**:
```
Received raw JSON: {...}
Parsed - Task ID: test_task_001, Skills count: 7
Task sequence updated: 7 skills
Executing skill: MoveToPointSkill
Skill MoveToPointSkill completed successfully
```

**失败恢复**:
```
Skill DetectObjectSkill failed: detection_failed (attempt 1/3)
Attempting to recover skill DetectObjectSkill with replan strategy
Found replan strategy for error_flag 'detection_failed': 检测失败，调整视角后重试
Inserted skill RotateSkill at position 1
```

**超过重试**:
```
Skill DetectObjectSkill failed: detection_failed (attempt 3/3)
Skill DetectObjectSkill exceeded max retries (3)
Skill DetectObjectSkill exceeded max retries (3). Requesting replan from 8090 port.
Sending replan request to http://localhost:8090/replan
Replan request sent successfully
```

---

## 📞 问题排查

### Q: 端口被占用
```bash
# 查找占用进程
lsof -i :9000
lsof -i :8090

# 杀死进程
kill -9 <PID>
```

### Q: 无法连接到服务器
```bash
# 检查服务是否运行
ps aux | grep skill_manager
ps aux | grep test_mock

# 检查防火墙
sudo iptables -L
```

### Q: JSON解析失败
```bash
# 验证JSON格式
cat test_data.json | python3 -m json.tool
```

---

## 🎓 下一步

1. **集成真实技能服务器**
   - 修改技能服务器返回真实的error_flag
   - 测试实际的机器人操作

2. **完善规则库**
   - 添加更多error_flag定义
   - 优化重排策略

3. **实现真实的8090服务**
   - 接收重规划请求
   - 调用规划算法
   - 返回新的技能序列

4. **添加监控**
   - 技能执行时间统计
   - 失败率统计
   - 重规划频率统计

---

## 📧 反馈

如果测试中遇到问题,请记录:
- 使用的测试场景
- 完整的错误日志
- 预期行为 vs 实际行为

祝测试顺利! 🎉
