# 场景测试框架 (Scenario Test Framework)

**Phase 1 完成 ✓**

## 概述

这是一个为无人商超机器人系统设计的业务场景测试框架，支持从单次任务到24小时全天候的多层级测试场景。

## 当前状态（Phase 1）

### 已实现的功能

1. **世界模型层** (`world/`)
   - 商超环境模拟（SupermarketWorld）
   - 实体定义（货架、商品、顾客、机器人）
   - 空间模型和导航
   - YAML配置支持

2. **事件引擎** (`events/`)
   - 事件类型定义（顾客、库存、异常、系统）
   - 脚本事件源（预定义时间线）
   - 事件优先级和调度

3. **运行时框架** (`runtime/`)
   - 模拟时钟（支持时间加速，如100倍速）
   - 场景运行器
   - 状态快照（为 Phase 4 准备）

4. **适配器层** (`adapters/`)
   - 模拟控制器端口（GOTO, PICK, SAY等动作）
   - 模拟LLM端口（支持mock/real/hybrid模式）
   - Brain系统适配器

5. **故事场景库** (`stories/`)
   - Story基类和断言系统
   - Level 1: 单次任务故事
     - CustomerFindProductStory ✓

6. **度量系统** (`metrics/`)
   - 基础指标采集
   - 任务跟踪
   - 多维度摘要（完成率、时效、健康度）

### 测试验证

```bash
# 运行所有 Level 1 测试
pytest tests/scenarios/tests/test_level1.py -v

# 运行特定故事测试
pytest tests/scenarios/tests/test_level1.py::TestLevel1Stories::test_customer_find_product -v
```

**当前测试状态**: 7/7 通过 ✓

### 示例使用

```python
from tests.scenarios import SupermarketWorld, ScenarioRunner
from tests.scenarios.stories.level1_tasks import CustomerFindProductStory
from tests.scenarios.adapters import create_test_brain
from tests.scenarios.runtime import SimulatedClock

# 创建世界和故事
world = SupermarketWorld.create_minimal()
story = CustomerFindProductStory()

# 创建Brain适配器（100倍速）
clock = SimulatedClock(scale=100.0)
brain = create_test_brain(world, clock, llm_mode="mock")

# 运行场景
with ScenarioRunner(world, story, brain_adapter=brain, time_scale=100.0) as runner:
    result = runner.run()

# 检查结果
print(f"Success: {result.success}")
print(f"Duration: {result.duration_simulated:.1f}s simulated")
for assertion in result.assertions:
    print(f"  {assertion.assertion_name}: {assertion.passed}")
```

## 下一步计划

### Phase 2: 度量与断言增强
- 完整的五维度指标采集器
- 更多内置断言
- 测试报告生成

### Phase 3: 故事库扩展
- 全部 Level 1 故事（6个）
- Level 2 多任务交织故事
- 概率事件源

### Phase 4: 长时运行能力
- 状态快照和恢复
- 断点续跑
- Level 3 轮班故事

### Phase 5: LLM评估系统
- 四层决策质量评估
- LLM-as-Judge
- 评估数据集

### Phase 6: 完整闭环
- Level 4 全天候场景
- 交互式事件注入
- 可视化和CI集成

## 架构设计文档

完整设计详见: [docs/plans/2026-01-23-scenario-test-framework-design.md](../../docs/plans/2026-01-23-scenario-test-framework-design.md)

## 目录结构

```
tests/scenarios/
├── world/              # 世界模型
│   ├── entities.py     # 实体定义
│   ├── spatial.py      # 空间模型
│   ├── supermarket.py  # 商超世界主类
│   └── configs/        # 世界配置
│       └── minimal.yaml
├── events/             # 事件引擎
│   ├── types.py        # 事件类型
│   ├── engine.py       # 事件引擎
│   └── sources/        # 事件源
│       └── script.py
├── stories/            # 故事场景库
│   ├── base.py         # Story基类
│   └── level1_tasks/   # L1单任务故事
│       └── customer_find_product.py
├── runtime/            # 运行时框架
│   ├── clock.py        # 模拟时钟
│   └── runner.py       # 场景运行器
├── metrics/            # 度量系统
│   └── collector.py
├── adapters/           # 系统集成
│   ├── ports.py        # 模拟端口
│   ├── brain_adapter.py # Brain适配器
│   └── factory.py
├── tests/              # 测试用例
│   ├── test_level1.py  # L1测试
│   └── test_debug.py   # 调试测试
├── conftest.py         # pytest配置
└── README.md           # 本文件
```
