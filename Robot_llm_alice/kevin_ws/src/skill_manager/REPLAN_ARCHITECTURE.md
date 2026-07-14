# 基于语义动作的Replan系统架构文档

## 概述

该系统将replan逻辑从代码层面抽象到语义层面，每个技能定义包含多个基于错误标识(error_flag)的重排策略。SkillManager可以根据错误标识自动应用相应的语义动作序列。

## 核心组件

### 1. ReplanAction (语义动作)

定义在 `rules.py` 中，表示一个抽象的重排动作。

```python
@dataclass
class ReplanAction:
    action_type: str  # 动作类型
    target_skill_id: Optional[int]  # 目标技能ID
    params: dict[str, Any]  # 动作参数
    insert_position: str  # 插入位置
```

**支持的动作类型:**

- `insert_skill`: 在指定位置插入新技能
  - 需要: `target_skill_id`, `params`, `insert_position`
  - 示例: 在检测失败后插入旋转技能

- `modify_param`: 修改技能参数
  - 需要: `params` (键值对)
  - 支持嵌套参数修改 (如 `vlm_config.confidence_threshold`)
  - 示例: 降低置信度阈值

- `cancel_skill`: 取消指定技能
  - 需要: `params["skill_id"]`
  - 示例: ���消后续不必要的技能

- `retry`: 重试当前技能
  - 可选: `params["max_attempts"]`, `params["delay"]`
  - 示例: 延迟2秒后重试

**插入位置选项:**

- `before_current`: 在当前失败技能之前插入
- `after_current`: 在当前失败技能之后插入
- `end`: 在队列末尾插入

### 2. ReplanStrategy (重排策略)

定义在 `rules.py` 中，表示针对特定错误的完整重排方案。

```python
@dataclass
class ReplanStrategy:
    error_flag: str  # 错误标识
    description: str  # 策略描述
    actions: list[ReplanAction]  # 动作序列
    priority: int  # 优先级
```

### 3. SkillDefinition (技能定义)

每个技能包含多个replan策略。

```python
@dataclass
class SkillDefinition:
    skill_id: int
    skill_name: str
    description: str
    required_params: list[str]
    optional_params: list[str]
    replan_strategies: list[ReplanStrategy]  # 重排策略列表
```

## 技能与错误标识映射

### 1. MoveToPointSkill (skill_id: 1)

| 错误标识 | 描述 | 重排动作 |
|---------|------|---------|
| `path_blocked` | 路径被阻挡 | 插入DetectObjectSkill检测障碍物 → 重试 |
| `localization_lost` | 定位丢失 | 插入DetectObjectSkill重新定位 → 重试 |
| `timeout` | 超时 | 修改timeout参数 → 重试 |

### 2. DetectObjectSkill (skill_id: 2)

| 错误标识 | 描述 | 重排动作 |
|---------|------|---------|
| `detection_failed` | 检测失败 | 插入RotateSkill调整视角 → 重试 |
| `low_confidence` | 置信度低 | 修改vlm_config参数 → 重试 |
| `lighting_issue` | 光照问题 | 修改vlm_config.timeout → 重试 |

### 3. GraspObjectSkill (skill_id: 3)

| 错误标识 | 描述 | 重排动作 |
|---------|------|---------|
| `grasp_failed` | 抓取失败 | 插入DetectObjectSkill重新检测 → 重试 |
| `object_slipped` | 物体滑落 | 修改object_policy → 重试 |
| `collision_detected` | 检测到碰撞 | 插入RotateSkill调整姿态 → 重试 |

### 4. RotateSkill (skill_id: 4)

| 错误标识 | 描述 | 重排动作 |
|---------|------|---------|
| `rotation_blocked` | 旋转受阻 | 修改angle参数 → 重试 |
| `motor_error` | 电机错误 | 延迟重试 |

### 5. ReleaseObjectSkill (skill_id: 5)

| 错误标识 | 描述 | 重排动作 |
|---------|------|---------|
| `release_failed` | 释放失败 | 插入DetectObjectSkill检测放置位置 → 重试 |
| `gripper_stuck` | 夹爪卡住 | 修改force_open参数 → 重试 |

## 使用方式

### 方式1: 自动错误标识提取

SkillManager会自动从错误消息中提取错误标识：

```python
# 错误消息包含关键字 "detection"
skill.error_message = "Detection failed: object not found"
# 自动提取为 error_flag = "detection_failed"
```

**关键字映射:**

```python
{
    "detection/detect": "detection_failed",
    "grasp": "grasp_failed",
    "slip": "object_slipped",
    "collision": "collision_detected",
    "blocked": "path_blocked",
    "localization": "localization_lost",
    "timeout": "timeout",
    "confidence": "low_confidence",
    "lighting": "lighting_issue",
    "rotation": "rotation_blocked",
    "motor": "motor_error",
    "release": "release_failed",
    "gripper": "gripper_stuck"
}
```

### 方式2: 显式指定错误标识

通过 `report_skill_failure` 方法显式指定：

```python
manager.report_skill_failure(
    skill_id="skill_1",
    error_msg="Detection failed",
    error_flag="detection_failed"  # 显式指定
)
```

### 方式3: 在execute_fn中返回错误标识

执行函数可以返回包含错误标识的结果：

```python
def execute_detect(**params):
    try:
        result = detect_object(params)
        return SkillStatus.SUCCESS, result
    except DetectionError as e:
        # 返回错误标识
        return SkillStatus.FAILURE, {"error_flag": "detection_failed"}
```

## SkillManager中的映射流程

```
1. 技能执行失败
   ↓
2. _handle_skill_failure(skill, error_msg, error_flag)
   ↓
3. _trigger_replanning(failed_skill, error_flag)
   ↓
4. 如果没有error_flag，从error_message中提取
   ↓
5. get_replan_strategy(skill_type_id, error_flag)
   ↓
6. _apply_replan_strategy(failed_skill, strategy)
   ↓
7. 遍历strategy.actions，执行每个动作:
   - _action_insert_skill()
   - _action_modify_param()
   - _action_cancel_skill()
   - _action_retry()
```

## 动作执行映射

### insert_skill 映射

```python
def _action_insert_skill(action, reference_index):
    # 1. 根据target_skill_id获取技能定义
    skill_def = get_skill_definition(action.target_skill_id)

    # 2. 创建新的Skill实例
    new_skill = Skill(
        skill_id=f"replan_skill_{n}",
        skill_type_id=action.target_skill_id,
        skill_name=skill_def.skill_name,
        params=action.params
    )

    # 3. 根据insert_position插入到队列
    self.skill_queue.insert(insert_index, new_skill_id)
```

### modify_param 映射

```python
def _action_modify_param(skill, action):
    for key, value in action.params.items():
        # 支持嵌套参数: "vlm_config.confidence_threshold"
        if "." in key:
            keys = key.split(".")
            # 递归修改嵌套字典
            target[keys[-1]] = value
        else:
            skill.params[key] = value
```

### retry 映射

```python
def _action_retry(skill, action):
    max_attempts = action.params.get("max_attempts", 1)
    delay = action.params.get("delay", 0)

    # 重置状态为pending
    skill.status = "pending"
    skill.error_message = ""

    # 可选延迟
    if delay > 0:
        time.sleep(delay)
```

## 扩展指南

### 添加新的错误标识

1. 在对应的SkillDefinition中添加新的ReplanStrategy
2. 在`_extract_error_flag`中添加关键字映射

### 添加新的动作类型

1. 在ReplanAction中定义新的action_type
2. 在`_execute_replan_action`中添加处理分支
3. 实现对应的`_action_xxx`方法

### 添加新技能

1. 在SKILL_DEFINITIONS中添加新的SkillDefinition
2. 定义该技能的replan_strategies
3. 确保skill_id唯一

## 优势

1. **语义抽象**: 重排逻辑在语义层面定义，不依赖具体实现
2. **可配置**: 通过修改SKILL_DEFINITIONS即可调整策略，无需修改代码
3. **可扩展**: 易于添加新的错误标识和动作类型
4. **可维护**: 策略集中管理，便于理解和修改
5. **灵活映射**: SkillManager负责将语义动作映射到具体函数调用
6. **向后兼容**: 保留on_replan_needed回调，支持自定义重排逻辑

## 示例场景

### 场景1: 检测失败后自动调整视角

```
DetectObjectSkill失败 (error_flag="detection_failed")
  ↓
应用策略: "检测失败，调整视角后重试"
  ↓
动作1: insert_skill(RotateSkill, angle=30, position="before_current")
  ↓
动作2: retry(max_attempts=2)
  ↓
队列变化: [DetectObjectSkill] → [RotateSkill, DetectObjectSkill]
```

### 场景2: 抓取失败后重新检测

```
GraspObjectSkill失败 (error_flag="grasp_failed")
  ↓
应用策略: "抓取失败，重新检测物体位置后重试"
  ↓
动作1: insert_skill(DetectObjectSkill, params={...}, position="before_current")
  ↓
动作2: retry(max_attempts=1)
  ↓
队列变化: [GraspObjectSkill] → [DetectObjectSkill, GraspObjectSkill]
```

### 场景3: 置信度低时调整参数

```
DetectObjectSkill失败 (error_flag="low_confidence")
  ↓
应用策略: "置信度低，调整VLM配置后重试"
  ↓
动作1: modify_param(vlm_config.confidence_threshold=0.7)
  ↓
动作2: retry(max_attempts=1)
  ↓
参数变化: confidence_threshold: 0.85 → 0.7
```
