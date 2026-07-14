# SkillManagerNode 使用指南

## 概述

`SkillManagerNode` 是一个基于 ROS2 的技能管理节点，使用纯粹的 skill-based system，不再依赖 agent 和 task 的概念。

## 架构特点

### 1. 纯技能系统
- 移除了所有 Agent 相关逻辑
- 移除了 Task 概念，统一使用 Skill
- 直接使用 SkillManager 管理技能队列

### 2. 技能执行流程
```
HTTP/ROS2 消息 → SkillManagerNode → SkillManager → Skill执行函数 → ROS2 Action Client → SkillServerNode
```

### 3. 核心组件
- **SkillManager**: 管理技能队列和执行
- **Skill**: 技能实例（包含 skill_id, skill_type_id, params, execute_fn）
- **SkillDefinition**: 技能定义（在 rules.py 中定义）
- **ReplanStrategy**: 重排策略（基于 error_flag）

## 使用方式

### 1. 通过 HTTP 接口添加技能

```bash
curl -X POST http://localhost:9000/message \
  -H "Content-Type: application/json" \
  -d '{
    "message_type": "add_skill",
    "data": {
      "skill_id": 2,
      "params": {
        "entity": "cup",
        "vlm_config": {
          "confidence_threshold": 0.8
        }
      }
    },
    "priority": 0
  }'
```

### 2. 通过 ROS2 话题添加技能

```bash
ros2 topic pub /skill/add std_msgs/msg/String \
  'data: "{\"skill_id\": 1, \"params\": {\"target\": \"kitchen\"}}"'
```

### 3. 报告技能失败（触发重排）

```bash
curl -X POST http://localhost:9000/message \
  -H "Content-Type: application/json" \
  -d '{
    "message_type": "report_failure",
    "data": {
      "skill_instance_id": "skill_1",
      "error_message": "Detection failed",
      "error_flag": "detection_failed"
    }
  }'
```

### 4. 取消技能

```bash
curl -X POST http://localhost:9000/message \
  -H "Content-Type: application/json" \
  -d '{
    "message_type": "cancel_skill",
    "data": {
      "skill_instance_id": "skill_2"
    }
  }'
```

## 消息格式

### HTTP 消息格式
```json
{
  "message_type": "add_skill|cancel_skill|report_failure",
  "data": {
    // 根据消息类型不同而不同
  },
  "priority": 0
}
```

### 技能状态发布 (/skill/status)
```json
{
  "skill_id": "skill_1",
  "skill_name": "DetectObjectSkill",
  "status": "completed|failed|running",
  "timestamp": 1234567890.123
}
```

### 技能结果发布 (/skill/result)
```json
{
  "skill_id": "skill_1",
  "skill_name": "DetectObjectSkill",
  "status": "completed",
  "result": {...}
}
```

## 技能定义

所有技能定义在 `skill_manager/utils/rules.py` 中的 `SKILL_DEFINITIONS` 字典：

```python
SKILL_DEFINITIONS = {
    1: SkillDefinition(
        skill_id=1,
        skill_name="MoveToPointSkill",
        description="移动到指定位置",
        required_params=["target"],
        optional_params=[],
        replan_strategies=[...]
    ),
    2: SkillDefinition(
        skill_id=2,
        skill_name="DetectObjectSkill",
        description="检测物体位置",
        required_params=["entity"],
        optional_params=["object_height", "vlm_config"],
        replan_strategies=[...]
    ),
    # ... 更多技能定义
}
```

## 重排策略

当技能失败时，系统会自动根据 `error_flag` 查找对应的重排策略：

```python
ReplanStrategy(
    error_flag="detection_failed",
    description="检测失败，调整视角后重试",
    actions=[
        ReplanAction(
            action_type="insert_skill",
            target_skill_id=4,  # RotateSkill
            params={"template_id": "scan_rotation", "angle": 30},
            insert_position="before_current"
        ),
        ReplanAction(
            action_type="retry",
            params={"max_attempts": 2}
        )
    ],
    priority=10
)
```

## 与旧系统的区别

| 特性 | 旧系统 (Task-based) | 新系统 (Skill-based) |
|------|-------------------|---------------------|
| 核心概念 | Agent + Task | Skill |
| 初始化 | 需要创建 Agent 并注册技能 | 直接从配置创建 Skill |
| 执行方式 | Agent 执行 Task | SkillManager 执行 Skill |
| 重排逻辑 | 回调函数 | 基于 error_flag 的策略 |
| 消息接口 | /task/* | /skill/* |

## 示例：完整的技能执行流程

```python
# 1. 添加技能到队列
POST /message
{
  "message_type": "add_skill",
  "data": {
    "skill_id": 2,
    "params": {"entity": "cup"}
  }
}

# 2. SkillManager 自动执行技能
# skill_manager.execute_next_skill() 被定时器调用

# 3. 如果失败，自动触发重排
# _trigger_replanning() 根据 error_flag 查找策略

# 4. 应用重排策略
# _apply_replan_strategy() 执行动作序列

# 5. 发布结果
# /skill/status 和 /skill/result 话题发布状态和结果
```

## 注意事项

1. **ExecuteSkill Action**: 需要有一个 SkillServerNode 提供 `/skill/execute` action 服务
2. **技能实例 ID**: 自动生成格式为 `skill_1`, `skill_2`, `replan_skill_1` 等
3. **技能类型 ID**: 对应 `SKILL_DEFINITIONS` 中的键（1-5）
4. **参数验证**: 添加技能时会自动验证必需参数
5. **重排策略**: 基于 error_flag 自动匹配，无需手动编写回调

## 调试

查看技能队列状态：
```python
status = skill_manager.get_queue_status()
# 返回: {'pending': 2, 'running': 1, 'completed': 3, ...}
```

查看当前执行的技能：
```python
current_skill = skill_manager.get_current_skill()
```

查看所有技能：
```python
all_skills = skill_manager.skills  # dict[str, Skill]
```
