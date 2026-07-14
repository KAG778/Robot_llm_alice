# Skill Manager 重构总结

## 完成的工作

### 1. 重构 rules.py

#### 新增数据结构

- **ReplanAction**: 语义层面的抽象动作
  - `action_type`: 动作类型 (insert_skill, modify_param, cancel_skill, retry)
  - `target_skill_id`: 目标技能ID
  - `params`: 动作参数
  - `insert_position`: 插入位置

- **ReplanStrategy**: 基于错误flag的重排策略
  - `error_flag`: 错误标识
  - `description`: 策略描述
  - `actions`: 动作序列
  - `priority`: 优先级

- **SkillDefinition**: 扩展后的技能定义
  - 新增 `replan_strategies` 字段，包含该技能的所有重排策略

#### 技能定义更新

为5个技能添加了完整的replan策略：

1. **MoveToPointSkill** (ID: 1)
   - path_blocked: 路径被阻挡
   - localization_lost: 定位丢失
   - timeout: 超时

2. **DetectObjectSkill** (ID: 2)
   - detection_failed: 检测失败
   - low_confidence: 置信度低
   - lighting_issue: 光照问题

3. **GraspObjectSkill** (ID: 3)
   - grasp_failed: 抓取失败
   - object_slipped: 物体滑落
   - collision_detected: 检测到碰撞

4. **RotateSkill** (ID: 4)
   - rotation_blocked: 旋转受阻
   - motor_error: 电机错误

5. **ReleaseObjectSkill** (ID: 5)
   - release_failed: 释放失败
   - gripper_stuck: 夹爪卡住

#### 新增辅助函数

- `get_replan_strategy(skill_id, error_flag)`: 获取指定技能的特定错误策略
- `get_all_replan_strategies(skill_id)`: 获取技能的所有策略

### 2. 重构 skill_manager.py

#### 新增方法

- **`report_skill_failure(skill_id, error_msg, error_flag)`**: 供外部调用报告技能失败

- **`_trigger_replanning(failed_skill, error_flag)`**: 重写的重规划触发方法
  - 支持基于error_flag查找策略
  - 自动从error_message提取error_flag
  - 向后兼容on_replan_needed回调

- **`_extract_error_flag(error_message)`**: 从错误消息中提取错误标识
  - 支持12种常见错误关键字映射

- **`_apply_replan_strategy(failed_skill, strategy)`**: 应用重排策略

- **`_execute_replan_action(failed_skill, action, index)`**: 执行单个重排动作

- **动作执行方法**:
  - `_action_insert_skill()`: 插入新技能
  - `_action_modify_param()`: 修改参数（支持嵌套参数）
  - `_action_cancel_skill()`: 取消技能
  - `_action_retry()`: 重试技能

#### 修改的方法

- **`_handle_skill_failure()`**: 新增error_flag参数，传递给_trigger_replanning

### 3. 创建示例和文档

- **example_replan_usage.py**: 完整的使用示例
  - 查看技能的replan策略
  - 根据error_flag获取策略
  - 模拟技能失败和replan
  - 展示所有错误标识映射

- **REPLAN_ARCHITECTURE.md**: 完整的架构文档
  - 核心组件说明
  - 技能与错误标识映射表
  - 使用方式说明
  - 映射流程图
  - 扩展指南

## 核心特性

### 1. 语义抽象

重排逻辑在语义层面定义，不依赖具体实现：

```python
ReplanAction(
    action_type="insert_skill",
    target_skill_id=4,  # RotateSkill
    params={"angle": 30},
    insert_position="before_current"
)
```

### 2. 灵活映射

SkillManager将语义动作映射到具体函数调用：

```
insert_skill → _action_insert_skill() → 创建Skill实例 → 插入队列
modify_param → _action_modify_param() → 修改skill.params
retry → _action_retry() → 重置状态为pending
```

### 3. 多种使用方式

- **自动提取**: 从error_message自动提取error_flag
- **显式指定**: 通过report_skill_failure显式指定
- **执行函数返回**: execute_fn返回包含error_flag的结果

### 4. 向后兼容

保留on_replan_needed回调，支持自定义重排逻辑

## 使用示例

### 基本使用

```python
# 创建SkillManager
manager = SkillManager(
    manager_id="task_001",
    skills_config=[
        {"skill_id": 2, "params": {"entity": "杯子"}},
        {"skill_id": 3, "params": {"object_policy": "cup_grasp_v1"}}
    ]
)

# 报告技能失败（自动应用replan策略）
manager.report_skill_failure(
    skill_id="skill_1",
    error_msg="Detection failed",
    error_flag="detection_failed"
)

# 队列自动更新：[DetectObjectSkill] → [RotateSkill, DetectObjectSkill]
```

### 查询策略

```python
from skill_manager.utils.rules import get_replan_strategy

# 获取特定错误的策略
strategy = get_replan_strategy(2, "detection_failed")
print(f"策略: {strategy.description}")
print(f"动作数量: {len(strategy.actions)}")
```

## 优势

1. **可配置**: 修改SKILL_DEFINITIONS即可调整策略
2. **可扩展**: 易于添加新错误标识和动作类型
3. **可维护**: 策略集中管理
4. **类型安全**: 使用dataclass和类型注解
5. **文档完善**: 包含完整示例和架构文档

## 文件清单

- `skill_manager/utils/rules.py`: 技能定义和replan策略
- `skill_manager/skill_manager.py`: SkillManager核心逻辑
- `example_replan_usage.py`: 使用示例
- `REPLAN_ARCHITECTURE.md`: 架构文档
- `REPLAN_SUMMARY.md`: 本总结文档

## 下一步建议

1. 为每个技能添加更多error_flag和策略
2. 实现execute_fn返回error_flag的机制
3. 添加策略优先级冲突检测
4. 实现策略执行的日志记录和可视化
5. 添加单元测试覆盖所有动作类型
