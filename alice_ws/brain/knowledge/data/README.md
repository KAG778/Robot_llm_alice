# 知识库数据目录

本目录包含机器人系统所需的所有知识库数据文件，供 Brain 层查询和使用。

## 目录结构

```
brain/knowledge/data/
├── README.md              # 本文件
├── locations.yaml         # 位置知识库
├── objects.yaml           # 物体属性知识库
├── grasp_policies.yaml    # 抓取策略知识库
├── speech_templates.yaml  # 语音模板知识库
├── switches.yaml          # 开关知识库
└── vlm_prompts.yaml       # VLM Prompt 模板库
```

## 知识库说明

### 1. locations.yaml - 位置知识库

**用途**: NAV skill 的 `target` 参数

**内容**:
- 工位区域 (workstations): 员工工位坐标
- 功能区域 (areas): 会议室、茶水间等
- 特殊位置 (special): 充电桩、入口等
- 别名映射 (aliases): 自然语言到位置的映射

**示例查询**: "张三" → [10.5, 8.2]

---

### 2. objects.yaml - 物体属性知识库

**用途**: LOCALIZE skill 的 `object_height` 参数，安全检查

**内容**:
- 容器类 (containers): 杯子、瓶子等
- 办公用品 (office): 文件夹、书本等
- 盒子类 (boxes): 各种尺寸的盒子
- 食品类 (food): 水果、零食等
- 颜色修饰 (colors): 支持的颜色列表

**属性字段**:
- `height`: 物体高度 (米)
- `weight`: 物体重量 (千克)
- `fragile`: 是否易碎
- `graspable`: 是否可抓取
- `synonyms`: 同义词列表

---

### 3. grasp_policies.yaml - 抓取策略知识库

**用途**: GRASP skill 的 `object_policy` 参数

**内容**:
- 容器类策略 (container_policies)
- 办公用品策略 (office_policies)
- 盒子类策略 (box_policies)
- 食品类策略 (food_policies)
- 默认策略 (default_policy)

**配置字段**:
- `gripper_config`: 夹爪配置 (方向、力度、宽度)
- `motion_config`: 运动配置 (速度、高度)
- `safety`: 安全配置 (最大重量、易碎模式)

---

### 4. speech_templates.yaml - 语音模板知识库

**用途**: TALK skill 的 `template_id` 参数

**分类**:
- 交付类 (delivery): 1-4
- 通知类 (notification): 10-13
- 问候类 (greeting): 20-22
- 确认类 (confirmation): 30-32
- 异常类 (error): 40-44
- 安全类 (safety): 50-51

**示例**: template_id="1" → "您好，您的物品已送达，请接收。"

---

### 5. switches.yaml - 开关知识库

**用途**: TURN_OFF_LIGHT skill 的 `switch_id` 参数

**内容**:
- 灯光开关 (lights): 各区域灯光开关
- 空调开关 (air_conditioners): 空调控制面板
- 开关类型配置 (switch_types): 翘板、触摸、面板等

**配置字段**:
- `position`: 开关位置坐标
- `height`: 开关高度
- `switch_type`: 开关类型
- `tcp_config`: TCP 操作配置

---

### 6. vlm_prompts.yaml - VLM Prompt 模板库

**用途**: LOCALIZE skill 的 `vlm_config` 参数

**模板类型**:
- `locate_for_grasp`: 抓取定位
- `locate_for_release`: 放置定位
- `locate_for_verify`: 验证定位
- `locate_for_scan`: 扫描定位
- `locate_person`: 人员定位
- `locate_switch`: 开关定位
- `locate_generic`: 通用定位

**选择规则**:
- 根据后续 skill 类型自动选择
- 根据实体类型自动选择

---

## 维护指南

### 新增数据

1. 在对应的 YAML 文件中添加新条目
2. 确保 ID 唯一
3. 添加必要的别名映射
4. 更新相关的同义词列表

### 修改数据

1. 修改前备份原文件
2. 测试修改后的数据是否正确加载
3. 确保不破坏现有的引用关系

### 数据格式

- 所有坐标使用米 (m) 为单位
- 所有重量使用千克 (kg) 为单位
- 所有力度使用牛顿 (N) 为单位
- 所有速度使用米/秒 (m/s) 为单位

---

## 使用示例

```python
from brain.knowledge.data_loader import KnowledgeLoader

# 加载知识库
loader = KnowledgeLoader()

# 查询位置
position = loader.get_location("张三")  # [10.5, 8.2]

# 查询物体属性
height = loader.get_object_height("杯子")  # 0.12

# 查询抓取策略
policy = loader.get_grasp_policy("杯子")  # "cup_grasp_v1"

# 查询语音模板
text = loader.get_speech_template("1")  # "您好，您的物品已送达..."
```
