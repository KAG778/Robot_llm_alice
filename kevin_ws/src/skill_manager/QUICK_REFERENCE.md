# Replan系统快速参考

## 错误标识速查表

| 技能 | 错误标识 | 触发关键字 | 重排动作 |
|-----|---------|-----------|---------|
| **MoveToPointSkill** | | | |
| | `path_blocked` | "blocked" | 插入DetectObjectSkill → 重试 |
| | `localization_lost` | "localization" | 插入DetectObjectSkill → 重试 |
| | `timeout` | "timeout" | 修改timeout参数 → 重试 |
| **DetectObjectSkill** | | | |
| | `detection_failed` | "detection", "detect" | 插入RotateSkill → 重试 |
| | `low_confidence` | "confidence" | 修改vlm_config → 重试 |
| | `lighting_issue` | "lighting" | 修改vlm_config.timeout → 重试 |
| **GraspObjectSkill** | | | |
| | `grasp_failed` | "grasp" | 插入DetectObjectSkill → 重试 |
| | `object_slipped` | "slip" | 修改object_policy → 重试 |
| | `collision_detected` | "collision" | 插入RotateSkill → 重试 |
| **RotateSkill** | | | |
| | `rotation_blocked` | "rotation" | 修改angle参数 → 重试 |
| | `motor_error` | "motor" | 延迟重试 |
| **ReleaseObjectSkill** | | | |
| | `release_failed` | "release" | 插入DetectObjectSkill → 重试 |
| | `gripper_stuck` | "gripper" | 修改force_open → 重试 |

## 语义动作类型

### 1. insert_skill
在指定位置插入新技能

```python
ReplanAction(
    action_type="insert_skill",
    target_skill_id=4,  # RotateSkill
    params={"angle": 30},
    insert_position="before_current"  # 或 "after_current", "end"
)
```

### 2. modify_param
修改技能参数（支持嵌套）

```python
ReplanAction(
    action_type="modify_param",
    params={
        "timeout": 60.0,
        "vlm_config.confidence_threshold": 0.7  # 嵌套参数
    }
)
```

### 3. cancel_skill
取消指定技能

```python
ReplanAction(
    action_type="cancel_skill",
    params={"skill_id": "skill_3"}
)
```

### 4. retry
重试当前技能

```python
ReplanAction(
    action_type="retry",
    params={
        "max_attempts": 2,
        "delay": 2.0  # 延迟秒数
    }
)
```

## 常用API

### 查询技能定义

```python
from skill_manager.utils.rules import get_skill_definition

skill_def = get_skill_definition(2)  # DetectObjectSkill
print(skill_def.skill_name)
print(skill_def.required_params)
```

### 查询replan策略

```python
from skill_manager.utils.rules import get_replan_strategy

strategy = get_replan_strategy(2, "detection_failed")
print(strategy.description)
for action in strategy.actions:
    print(f"  - {action.action_type}")
```

### 报告技能失败

```python
# 方式1: 显式指定error_flag
manager.report_skill_failure(
    skill_id="skill_1",
    error_msg="Detection failed",
    error_flag="detection_failed"
)

# 方式2: 自动从error_msg提取
manager.report_skill_failure(
    skill_id="skill_1",
    error_msg="Detection failed: object not found"  # 包含"detection"关键字
)
```

### 创建SkillManager

```python
from skill_manager.skill_manager import SkillManager

manager = SkillManager(
    manager_id="task_001",
    skills_config=[
        {
            "skill_id": 1,
            "params": {"target": [10.5, 8.2]}
        },
        {
            "skill_id": 2,
            "params": {
                "entity": "杯子",
                "vlm_config": {
                    "confidence_threshold": 0.85
                }
            }
        }
    ]
)
```

## 添加新策略

### 1. 在rules.py中添加

```python
SKILL_DEFINITIONS = {
    2: SkillDefinition(
        skill_id=2,
        skill_name="DetectObjectSkill",
        # ... 其他字段 ...
        replan_strategies=[
            # 添加新策略
            ReplanStrategy(
                error_flag="new_error",
                description="新错误的处理策略",
                actions=[
                    ReplanAction(
                        action_type="insert_skill",
                        target_skill_id=4,
                        params={"angle": 45}
                    ),
                    ReplanAction(
                        action_type="retry",
                        params={"max_attempts": 1}
                    )
                ],
                priority=8
            )
        ]
    )
}
```

### 2. 在skill_manager.py中添加关键字映射

```python
def _extract_error_flag(self, error_message: str) -> Optional[str]:
    error_mappings = {
        # ... 现有映射 ...
        "new_keyword": "new_error",  # 添加新映射
    }
```

## 调试技巧

### 查看队列状态

```python
print(f"队列: {manager.skill_queue}")
print(f"技能数量: {len(manager.skills)}")

for skill_id in manager.skill_queue:
    skill = manager.skills[skill_id]
    print(f"{skill_id}: {skill.skill_name} ({skill.status})")
```

### 查看技能详情

```python
skill = manager.skills["skill_1"]
print(f"名称: {skill.skill_name}")
print(f"状态: {skill.status}")
print(f"参数: {skill.params}")
print(f"错误: {skill.error_message}")
```

### 查看所有策略

```python
from skill_manager.utils.rules import SKILL_DEFINITIONS

for skill_id, skill_def in SKILL_DEFINITIONS.items():
    print(f"\n{skill_def.skill_name}:")
    for strategy in skill_def.replan_strategies:
        print(f"  - {strategy.error_flag}: {strategy.description}")
```

## 完整示例

```python
from skill_manager.skill_manager import SkillManager

# 1. 创建manager
manager = SkillManager(
    manager_id="demo",
    skills_config=[
        {"skill_id": 2, "params": {"entity": "杯子"}},
        {"skill_id": 3, "params": {"object_policy": "cup_grasp_v1"}}
    ]
)

# 2. 查看初始队列
print(f"初始队列: {manager.skill_queue}")
# 输出: ['skill_1', 'skill_2']

# 3. 模拟技能失败
manager.report_skill_failure(
    skill_id="skill_1",
    error_msg="Detection failed",
    error_flag="detection_failed"
)

# 4. 查看replan后的队列
print(f"Replan后队列: {manager.skill_queue}")
# 输出: ['replan_skill_3', 'skill_1', 'skill_2']
# 其中replan_skill_3是插入的RotateSkill

# 5. 查看新插入的技能
new_skill = manager.skills["replan_skill_3"]
print(f"新技能: {new_skill.skill_name}")
print(f"参数: {new_skill.params}")
# 输出: RotateSkill, {"template_id": "scan_rotation", "angle": 30}
```
