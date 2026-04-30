# LLM智能重规划系统使用指南

## 概述

LLM智能重规划系统使用大语言模型分析任务失败信息，做出智能的重规划决策。相比传统的基于规则的方法，LLM可以：

- 理解复杂的自然语言错误信息
- 根据上下文做出更灵活的决策
- 处理规则难以覆盖的边缘情况
- 给出清晰的决策理由

## 架构

```
失败反馈 → LLMTaskReplannerNode → ReplanDecision → 执行重规划
```

### 核心组件

1. **ReplanDecision** (`brain/schemas/replan_decision.py`)
   - 定义LLM返回的决策数据结构
   - 包含错误分类、重规划动作、参数修改建议等

2. **LLMTaskReplannerNode** (`brain/nodes/l3/llm_task_replanner.py`)
   - 调用LLM分析失败信息
   - 返回结构化的重规划决策
   - 包含fallback机制（LLM失败时使用规则）

## 使用方法

### 1. 在Flow中集成

```python
from brain.nodes.l3.llm_task_replanner import LLMTaskReplannerNode
from brain.llm.qwen_client import QwenClient

# 初始化LLM客户端
llm = QwenClient(
    api_key="your-api-key",
    model="qwen-plus"
)

# 创建LLM重规划节点
llm_replanner = LLMTaskReplannerNode(llm)

# 在Flow中使用
flow.add_node("llm_replanner", llm_replanner)
```

### 2. 替换现有的TaskReplannerNode

在 `brain/integration/run_real.py` 中：

```python
# 旧代码
from brain.nodes.l3.task_replanner import TaskReplannerNode
replanner = TaskReplannerNode()

# 新代码
from brain.nodes.l3.llm_task_replanner import LLMTaskReplannerNode
from brain.llm.qwen_client import QwenClient

llm = QwenClient(api_key=os.getenv("QWEN_API_KEY"))
replanner = LLMTaskReplannerNode(llm)
```

### 3. 处理LLM决策结果

```python
# 获取LLM决策
decision = shared.get("replan_decision")

if decision:
    if decision.action == "abort":
        # 终止任务
        logger.error(f"Task aborted: {decision.reason}")
        break

    elif decision.action == "replan_from_failed":
        # 从失败点继续
        start_index = decision.start_from_skill_index
        remaining_skills = get_skills_from_index(skill_dag, start_index)

        # 如果需要修改参数
        if decision.should_modify_params:
            apply_param_modifications(
                remaining_skills[0],
                decision.param_modifications
            )

        # 重新下发
        dispatch = build_partial_dispatch(remaining_skills, task_id)
        client.send(task_id, dispatch)

    elif decision.action == "replan_current":
        # 重新执行当前Task
        dispatch = build_ros_dispatch(skill_dag, "", task_id)
        client.send(task_id, dispatch)
```

## 决策示例

### 示例1: 硬件故障 → 终止任务

**输入：**
```
失败技能: Localize
错误信息: "相机未打开，无法获取图像"
```

**LLM决策：**
```yaml
error_category: hardware_failure
action: abort
reason: 相机硬件未就绪，需要人工检查并重启相机设备后才能继续
confidence: 0.95
```

**执行：** 终止任务，通知用户检查硬件

---

### 示例2: 临时性错误 → 从失败点继续

**输入：**
```
失败技能: Localize
错误信息: "AMCL粒子滤波器发散，粒子分布过于分散"
Task技能序列: [Localize, Nav, Detect, Grasp]
```

**LLM决策：**
```yaml
error_category: temporary_error
action: replan_from_failed
reason: 粒子滤波发散是临时性定位问题，机器人移动到特征更明显的区域后可能恢复
start_from_skill_index: 0  # 从Localize重新开始
confidence: 0.85
```

**执行：** 只重新执行 [Localize, Nav, Detect, Grasp]，不重复之前已完成的技能

---

### 示例3: 参数错误 → 修改参数后重试

**输入：**
```
失败技能: Nav
错误信息: "目标坐标(5.20, 3.10)超出已知地图边界"
```

**LLM决策：**
```yaml
error_category: parameter_error
action: replan_from_failed
reason: 目标坐标超出地图边界，需要调整到有效范围内
should_modify_params: true
param_modifications:
  target: [4.5, 2.8]
start_from_skill_index: 0
confidence: 0.90
```

**执行：** 修改Nav技能的target参数为[4.5, 2.8]，然后重新执行

---

### 示例4: 抓取失败 → 调整策略后重试

**输入：**
```
失败技能: Grasp
错误信息: "物体从夹爪中滑落，当前力度50N不足或物体表面过于光滑"
Task技能序列: [Localize, Nav, Detect, Grasp, Nav, Release]
```

**LLM决策：**
```yaml
error_category: temporary_error
action: replan_from_failed
reason: 抓取力度不足导致物体滑落，增加夹爪力度后可能成功
should_modify_params: true
param_modifications:
  grip_force: 70
start_from_skill_index: 3  # 从Grasp开始（索引3）
confidence: 0.88
```

**执行：**
1. 修改Grasp技能的grip_force参数为70
2. 只重新执行 [Grasp, Nav, Release]
3. 不重复前面已完成的 [Localize, Nav, Detect]

## 优势对比

### 传统规则方法
```python
if severity == "minor":
    action = "replan_current"  # 重新执行整个Task
elif severity == "major":
    action = "replan_downstream"
```

**问题：**
- ❌ 重新执行整个Task，浪费时间
- ❌ 无法区分硬件错误和临时错误
- ❌ 无法根据具体情况调整参数

### LLM智能方法
```python
decision = llm_analyze(error_info)
# 返回：
# - error_category: "temporary_error"
# - action: "replan_from_failed"
# - start_from_skill_index: 3
# - param_modifications: {"grip_force": 70}
```

**优势：**
- ✅ 只重新执行失败及后续技能
- ✅ 智能区分错误类型
- ✅ 自动给出参数调整建议
- ✅ 提供清晰的决策理由

## Fallback机制

如果LLM调用失败（网络问题、超时等），系统会自动fallback到基于规则的决策：

```python
try:
    decision = self._analyze_failure_with_llm(feedback, task_dag)
except Exception as e:
    logger.error(f"LLM analysis failed: {e}, falling back to rule-based")
    return self._fallback_decision(feedback)
```

这确保了系统的鲁棒性。

## 配置

### 环境变量

```bash
# Qwen API密钥
export QWEN_API_KEY="your-api-key"

# 可选：指定模型
export QWEN_MODEL="qwen-plus"  # 或 qwen-turbo
```

### 调整LLM参数

```python
llm_replanner = LLMTaskReplannerNode(llm)

# 修改重试次数和温度
llm_replanner.parser.max_retries = 3
llm_replanner.parser.temperature = 0.3
```

## 监控和调试

### 查看LLM决策日志

```python
logger.info(
    f"LLM decision: {decision.action} "
    f"(category={decision.error_category}, "
    f"confidence={decision.confidence:.2f})"
)
```

### 查看决策理由

```python
if decision:
    print(f"决策: {decision.action}")
    print(f"理由: {decision.reason}")
    print(f"置信度: {decision.confidence}")
```

## 下一步

1. **实现部分重执行逻辑**
   - 修改 `build_ros_dispatch` 支持指定起始技能索引
   - 实现 `get_skills_from_index` 函数

2. **实现参数修改逻辑**
   - 实现 `apply_param_modifications` 函数
   - 在重新下发前应用参数修改

3. **集成到主流程**
   - 在 `run_real.py` 中替换 `TaskReplannerNode`
   - 处理 `replan_from_failed` 动作

4. **测试和优化**
   - 测试各种失败场景
   - 根据实际效果调整prompt
   - 收集LLM决策数据，持续优化
