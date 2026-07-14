# 阶段一: 系统结构完整梳理

> 📅 创建日期: 2026-01-26
> 📝 版本: v1.0
> 👤 负责人: alice_ws团队

---

## 📋 文档导航

本目录包含具身机器人上层任务规划系统的完整结构化梳理文档,涵盖**架构文档**、**差距分析**和**重构指南**三大核心部分。

### 核心文档 (按推荐阅读顺序)

| 序号 | 文档名称 | 文件路径 | 字数 | 说明 |
|------|---------|---------|------|------|
| 1️⃣ | **系统架构文档** | [01-system-architecture.md](./01-system-architecture.md) | ~25000字 | 系统总览+20个可视化图表 |
| 2️⃣ | **实现差距分析** | [02-implementation-gap-analysis.md](./02-implementation-gap-analysis.md) | ~18000字 | 已实现/未实现功能清单 |
| 3️⃣ | **重构指南** | [03-refactoring-guide.md](./03-refactoring-guide.md) | ~20000字 | 优化方案+实施路线图 |

**总计**: ~63000字 | ~120页A4纸 | 包含30+可视化图表

---

## 🎯 文档用途

### 对于新人:
- 📖 快速了解系统全貌 → 阅读**系统架构文档**
- 🔍 了解哪些功能已完成 → 查看**差距分析报告**
- 🛠️ 参与开发前了解代码规范 → 参考**重构指南**

### 对于开发者:
- 🏗️ 规划新功能开发 → 参考**架构文档**的组件清单
- ✅ 确定任务优先级 → 查看**差距分析**的P0/P1清单
- 🔧 进行代码重构 → 遵循**重构指南**的原则

### 对于项目管理者:
- 📊 了解项目完成度 → 查看**差距分析**的完成度矩阵
- ⏱️ 评估剩余工作量 → 参考**差距分析**的工作量预估
- 📈 制定开发计划 → 使用**重构指南**的路线图

---

## 📚 文档结构详解

### 1️⃣ 系统架构文档 (ARCH-2026-01-26-001)

**包含内容**:
- ✅ 系统总览 (输入→处理→输出)
- ✅ **20个可视化图表**:
  - 系统全景图 (3层视图)
  - 四层架构映射图
  - 数据流转图
  - 4个业务流程序列图 (正常/打断/澄清/安全)
  - 状态机转换图
  - SharedStore内存布局图
  - ROS2通信拓扑图
  - 可观测性事件流图
  - PocketFlow节点执行生命周期图
  - Flow路由与分支决策树
  - Monitor Flow异步执行模型
  - RAG知识库查询流程图
  - LLM集成架构图
  - ActionSequence生成与执行链路图
  - 可观测性事件类型分类图
  - 测试场景覆盖矩阵
  - 系统部署视图
  - 错误恢复策略图
  - 性能监控仪表盘设计
  - 模块依赖关系图
- ✅ 核心组件清单 (Flows/Nodes/Schemas/Ports)
- ✅ 关键技术子系统 (RAG/LLM/ActionSeq/可观测性)
- ✅ 部署与运行说明
- ✅ 关键文件索引

**适合人群**: 所有角色 (必读)

---

### 2️⃣ 实现差距分析报告 (GAP-2026-01-26-001)

**包含内容**:
- ✅ 总体完成度评估 (70%架构/55%功能/35%测试)
- ✅ 按架构层级的详细差距分析:
  - L1层: EntityLinker/IntentRefiner/历史栈
  - L2层: ConflictAnalyzer/SafetyValidator/澄清流
  - L3层: SupervisorFSM/Executor/FeedbackHandler
  - L4层: Snapshot/Cleanup/Stitcher (未集成)
  - Monitor Flow: 异步监控
- ✅ 按功能需求(REQ)的差距分析 (对照PRD)
- ✅ RAG/LLM实现差距
- ✅ **按优先级排序的待办清单**:
  - P0 (阻塞功能): 4项, ~13人天
  - P1 (关键功能): 6项, ~19人天
  - P2 (增强鲁棒性): 5项, ~11人天
  - P3 (优化提升): 4项, ~9人天
- ✅ 风险评估 (高/中/低风险项)
- ✅ 测试场景覆盖分析
- ✅ 改进路线图 (4个Phase)

**关键度量**:
| 维度 | 当前值 | 目标值 | 差距 |
|------|-------|-------|------|
| 架构完成度 | 70% | 95% | -25% |
| 功能需求完成度 | 55% | 90% | -35% |
| 测试覆盖率 | 35% | 75% | -40% |
| RAG可用性 | 0% | 80% | -80% |
| L4集成度 | 5% | 85% | -80% |

**适合人群**: 开发者、项目管理者

---

### 3️⃣ 重构指南 (REFACTOR-2026-01-26-001)

**包含内容**:
- ✅ 重构原则与策略 (渐进式/接口优先/测试先行)
- ✅ **架构层面重构**:
  - SharedStore并发安全 (VersionedDict)
  - RAG接口实现补全 (FileRAG→VectorRAG)
  - L4层完整集成 (Replan Flow)
  - 真实ROS2桥接 (Ros2RealControllerPort)
- ✅ **代码质量重构**:
  - 消除代码重复 (shared_helpers/AuditEventBuilder)
  - 类型注解完善 (SharedState Protocol)
  - 错误处理增强 (自定义异常类型)
  - 配置管理规范化 (pydantic Settings)
- ✅ **性能优化**:
  - RAG查询缓存 (LRU Cache)
  - 异步IO优化 (AsyncNode)
  - EventLog批量写入
- ✅ **测试覆盖改进**:
  - 单元测试补充清单 (L1/L2/L3/L4)
  - 集成测试场景
  - 测试工具建设 (fixtures/mocks)
- ✅ **重构实施路线图** (4个Phase, 8周)
- ✅ **重构检查清单** (重构前/后)

**代码示例**: 包含大量可执行的重构代码示例

**适合人群**: 开发者 (编码前参考)

---

## 🔗 关联文档

### 设计文档
- [系统需求定义.md](../../系统需求定义.md) - PRD文档
- [最小系统.md](../../最小系统.md) - 架构设计V2.0
- [docs/plans/](../plans/) - 各子系统设计文档

### 实现报告
- [implementation-report.md](../implementation-report.md) - 可观测性实现报告

### 测试文档
- [tests/scenarios/TEST_REPORT.md](../../tests/scenarios/TEST_REPORT.md) - 测试报告

---

## 📖 推荐阅读路径

### 路径1: 快速了解 (30分钟)
1. 阅读本README
2. 浏览**系统架构文档**的可视化图表 (第1-3节)
3. 查看**差距分析**的完成度矩阵 (第1节)

### 路径2: 开发准备 (2小时)
1. 精读**系统架构文档**全文
2. 查看**差距分析**的P0/P1待办清单
3. 了解**重构指南**的代码规范部分

### 路径3: 深度学习 (1天)
1. 研读**系统架构文档**,对照代码理解
2. 研读**差距分析**,识别改进点
3. 研读**重构指南**,规划重构任务

---

## 🛠️ 文档维护

### 更新频率
- **架构文档**: 架构重大变更时更新 (预计每季度)
- **差距分析**: 每2周更新实现状态标记 (✅/🟡/⚠️/❌)
- **重构指南**: 重构完成后补充经验 (持续更新)

### 维护责任
| 文档 | 主要维护者 | Review者 |
|------|-----------|---------|
| 系统架构文档 | 架构师 | 技术Leader |
| 差距分析 | 项目经理 | 开发Lead |
| 重构指南 | 开发Lead | 架构师 |

### 反馈渠道
- 📧 文档错误: 提交Issue with tag "documentation"
- 💡 改进建议: 提交Issue with tag "enhancement"
- ❓ 问题咨询: 联系项目负责人

---

## 📊 文档统计

### 文档规模
- **总字数**: ~63,000字
- **总页数**: ~120页 (A4纸, 12号字)
- **可视化图表**: 30+个
- **代码示例**: 50+段

### 覆盖范围
- **架构组件**: 20+个 (Flows/Nodes/Schemas/Ports)
- **功能需求**: 12个REQ (对照PRD)
- **待办任务**: 19项 (P0-P3分级)
- **重构方案**: 15+个

---

## 🎓 术语表

| 术语 | 英文 | 说明 |
|------|------|------|
| **L1-L4层** | Layer 1-4 | 四层嵌套HFSM架构 |
| **SharedStore** | - | 全局共享状态存储 |
| **PocketFlow** | - | 工作流引擎框架 |
| **RAG** | Retrieval-Augmented Generation | 检索增强生成(知识库) |
| **LLM** | Large Language Model | 大语言模型 |
| **VLM** | Vision Language Model | 视觉语言模型 |
| **HFSM** | Hierarchical Finite State Machine | 层次化有限状态机 |
| **SOP** | Standard Operating Procedure | 标准作业程序 |
| **ROS2** | Robot Operating System 2 | 机器人操作系统 |
| **SSE** | Server-Sent Events | 服务端推送事件 |

---

## ⚡ 快速链接

### 系统架构文档
- [系统全景图](./01-system-architecture.md#11-系统全景图)
- [四层架构映射](./01-system-architecture.md#12-四层架构映射图)
- [业务流程序列图](./01-system-architecture.md#14-关键业务流程序列图)
- [核心组件清单](./01-system-architecture.md#2-核心组件清单)

### 差距分析报告
- [总体完成度](./02-implementation-gap-analysis.md#总体完成度)
- [L4层差距分析](./02-implementation-gap-analysis.md#14-l4层-物理重规划层)
- [P0待办清单](./02-implementation-gap-analysis.md#51-p0-阻塞核心功能必须立即完成)
- [改进路线图](./02-implementation-gap-analysis.md#9-改进路线图建议)

### 重构指南
- [SharedStore并发控制](./03-refactoring-guide.md#21-sharedstore并发安全改进)
- [RAG实现补全](./03-refactoring-guide.md#22-rag接口实现补全)
- [L4层集成](./03-refactoring-guide.md#23-l4层完整集成)
- [重构路线图](./03-refactoring-guide.md#7-重构实施路线图)

---

## 📝 变更日志

### v1.0 (2026-01-26)
- ✅ 创建系统架构文档 (含20个可视化图表)
- ✅ 创建实现差距分析报告
- ✅ 创建重构指南
- ✅ 创建导航README

---

## 📮 联系方式

**文档维护团队**: alice_ws开发团队

**问题反馈**:
- Issue Tracker: [GitHub Issues](https://github.com/alice_ws/issues)
- Email: dev@alice-ws.example.com

---

**最后更新**: 2026-01-26
**下次审查**: 2026-02-09 (2周后)
