# Skill Manager 与 Brain 集成说明

## 概述

skill_manager 已完成与上层 brain 的 `/brain/feedback` 端点集成，实现了分层自治的错误处理机制：
- **Skill 级重试**：skill_manager 根据规则库自动处理，无需上报 brain
- **Task 级错误**：skill_manager 无法处理时，上报 brain 进行重规划

---

## 架构流程

```
下层执行器错误
    ↓
skill_manager 接收
    ↓
匹配 rules.py 中的重排策略
    ↓
├─ 可处理 → Skill 级重试（重试/替换/修改参数）
│              ↓
│           成功 → 继续执行
│              ↓
│           失败 → 继续重试（最多 max_retries 次）
│
└─ 无法处理 → 上报 brain
               ↓
            POST /brain/feedback
               ↓
            brain 根据 severity 重规划
            ├─ minor    → 重规划当前 Task
            ├─ major    → 重规划当前+后续 Tasks
            └─ critical → 废弃整个 TaskDAG
```

---

## 配置说明

### 1. 环境变量配置

在启动 skill_manager 前设置 brain 地址：

```bash
export BRAIN_HOST=localhost  # brain 的主机地址
export BRAIN_PORT=8000       # brain 的端口号（默认 8000）
```

### 2. Brain 端配置

确保 brain 的 HTTP 服务器已启动并监听 `/brain/feedback` 端点：

```python
# brain 端启动代码示例
from brain.interfaces.ros2_comm.http_server import BrainHttpServer

server = BrainHttpServer(host="0.0.0.0", port=8000)
server.on_feedback = handle_feedback_callback  # 注册回调
server.start()
```

---

## 错误信息格式

### SkillDAGFeedback Schema

skill_manager 发送到 brain 的错误信息符合以下格式：

```python
{
    "task_id": str,                    # 任务 ID
    "code": 0,                         # 0=失败, 1=成功
    "severity": str,                   # "minor" | "major" | "critical"
    "failed_skill": str,               # 失败的 skill 名称
    "vlm_summary": str,                # 错误消息总结
    "timestamp": float,                # 时间戳

    # 详细信息
    "error_type": str,                 # 错误类型（如 "grasp_failed"）
    "retry_history": [                 # 重试历史
        {
            "attempt": 1,
            "error_flag": "grasp_failed",
            "error_message": "物体滑落",
            "timestamp": 1234567890.0,
            "strategy": "调整抓取策略后重试"
        }
    ],
    "suggested_action": str,           # 建议动作（"replan_current" 等）
    "skill_id": str,                   # Skill ID
    "skill_type_id": int               # Skill 类型 ID
}
```

---

## 错误严重级别映射

### Minor（轻微错误）
- `low_confidence` - VLM 置信度低
- `lighting_issue` - 光照问题
- `timeout` - 超时
- `object_slipped` - 物体滑落

**处理策略**：重规划当前 Task

### Major（严重错误）
- `path_blocked` - 路径被阻挡
- `grasp_failed` - 抓取失败
- `detection_failed` - 检测失败
- `localization_lost` - 定位丢失
- `release_failed` - 释放失败
- `gripper_stuck` - 夹爪卡住
- `bbox_missing` - bbox 缺失

**处理策略**：重规划当前及后续 Tasks

### Critical（致命错误）
- `system_error` - 系统错误
- `hardware_failure` - 硬件故障
- `safety_violation` - 安全违规

**处理策略**：废弃整个 TaskDAG，回到顶层重新规划

**升级规则**：
- Minor 错误重试 ≥ max_retries → 升级为 Major
- Major 错误重试 ≥ max_retries → 升级为 Critical

---

## Skill 重排规则示例

在 [rules.py](skill_manager/utils/rules.py) 中定义的策略：

### 1. Grasp Skill - bbox_missing
```python
ReplanStrategy(
    error_flag="bbox_missing",
    description="bbox缺失，插入Localize技能获取目标位置",
    actions=[
        ReplanAction(
            action_type="insert_skill",
            target_skill_id=2,  # Localize
            params={
                "entity": "target_object",
                "vlm_config": {"confidence_threshold": 0.9}
            },
            insert_position="before_current"
        ),
        ReplanAction(
            action_type="retry",
            params={"max_attempts": 1}
        )
    ]
)
```

### 2. Nav Skill - path_blocked
```python
ReplanStrategy(
    error_flag="path_blocked",
    description="路径被阻挡，重新规划路径",
    actions=[
        ReplanAction(
            action_type="retry",
            params={"max_attempts": 1}
        )
    ]
)
```

---

## 测试方法

### 1. 模拟 Skill 失败

```python
# 在下层执行器返回失败状态
return (SkillStatus.FAILURE, "VLM detection failed: object not found")
```

### 2. 验证 Skill 级重试

查看日志，应看到：
```
[skill_manager] Skill failed: Grasp → VLM detection failed
[skill_manager] Retry 1/3
[skill_manager] Applying replan strategy: bbox缺失，插入Localize技能
```

### 3. 验证上报 brain

当重试超过 max_retries 后，查看日志：
```
[skill_manager] Task failure (severity=major): 技能执行失败: Grasp
[skill_manager] Sending feedback to brain: http://localhost:8000/brain/feedback
[skill_manager] Feedback sent to brain successfully
```

在 brain 端应收到完整的错误信息。

---

## 常见问题

### Q1: brain 地址配置不对怎么办？
A: 设置环境变量 `BRAIN_HOST` 和 `BRAIN_PORT`，或修改 skill_manager_node.py 中的默认值。

### Q2: 如何添加新的错误类型？
A: 在 [rules.py](skill_manager/utils/rules.py) 的 `ERROR_FLAG_MAPPINGS` 和 `ERROR_SEVERITY_MAPPINGS` 中添加映射。

### Q3: 如何调整重试次数？
A: 修改 Skill 实例的 `max_retries` 参数（默认为 3）。

### Q4: brain 未启动时 skill_manager 会报错吗？
A: 不会，会记录错误日志但不会中断 skill_manager 运行。

---

## 修改的文件清单

### Brain 侧
1. **[/home/thor/alice_ws/brain/interfaces/ros2_comm/schemas.py](../../alice_ws/brain/interfaces/ros2_comm/schemas.py)**
   - 扩展 `SkillDAGFeedback` Schema，添加 `error_type`, `retry_history`, `suggested_action` 等字段

### Skill Manager 侧
1. **[skill_manager/utils/rules.py](skill_manager/utils/rules.py)**
   - 添加 `ERROR_SEVERITY_MAPPINGS` 映射表
   - 添加 `determine_error_severity()` 函数

2. **[skill_manager/skill_manager.py](skill_manager/skill_manager.py)**
   - Skill 类添加 `retry_history` 字段
   - `_handle_skill_failure()` 记录重试历史
   - 添加 `_send_task_failure_to_brain()` 方法
   - 添加 `_generate_suggested_action()` 方法

3. **[skill_manager/skill_manager_node.py](skill_manager/skill_manager_node.py)**
   - `_on_task_failure()` 支持新旧格式兼容
   - 添加 `_send_http_to_brain()` 方法
   - 构建完整的 SkillDAGFeedback 消息

---

## 下一步工作

- [ ] 在 brain 端实现接收 `/brain/feedback` 后的重规划逻辑
- [ ] 添加更多错误类型和重排策略
- [ ] 完善重试历史的统计和分析
- [ ] 添加监控和告警机制
