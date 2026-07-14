# Skill Manager 路由优化方案

## 当前问题

### 现状
所有技能都通过单一的 `/skill/execute` Action 执行:
```
skill_manager → /skill/execute → skill_server (根据skill_name路由)
```

### 问题
1. 单点瓶颈,所有技能必须通过同一个服务器
2. 无法分布式部署
3. 下层需要实现复杂的路由逻辑

---

## 优化方案: 多 Action 路由

### 架构设计

```
skill_manager
    ↓ (根据skill_type_id选择Action)
    ├─→ /skill/move_to_point    (MoveToPointSkill)
    ├─→ /skill/detect_object    (DetectObjectSkill)
    ├─→ /skill/grasp_object     (GraspObjectSkill)
    ├─→ /skill/rotate           (RotateSkill)
    └─→ /skill/release_object   (ReleaseObjectSkill)
```

### 实现步骤

#### 1. 在 rules.py 中添加 Action 路由配置

```python
# skill_manager/utils/rules.py

@dataclass
class SkillDefinition:
    """技能定义"""
    skill_id: int
    skill_name: str
    description: str
    action_topic: str  # 新增: Action话题名称
    required_params: list[str] = field(default_factory=list)
    optional_params: list[str] = field(default_factory=list)
    replan_strategies: list[ReplanStrategy] = field(default_factory=list)


# 更新技能定义
SKILL_DEFINITIONS = {
    1: SkillDefinition(
        skill_id=1,
        skill_name="MoveToPointSkill",
        description="移动到指定位置",
        action_topic="/skill/move_to_point",  # 专用Action
        required_params=["target"],
        # ...
    ),
    2: SkillDefinition(
        skill_id=2,
        skill_name="DetectObjectSkill",
        description="检测物体位置",
        action_topic="/skill/detect_object",  # 专用Action
        required_params=["entity"],
        # ...
    ),
    # ... 其他技能
}
```

#### 2. 修改 skill_manager_node.py 支持多 Action Client

```python
class SkillManagerNode(Node):
    def __init__(self):
        super().__init__('skill_manager_node')

        # 创建技能管理器
        self.skill_manager = SkillManager(...)

        # 多个Action客户端字典 (按action_topic缓存)
        self.action_clients: dict[str, ActionClient] = {}

        # ... 其他初始化

    def _get_or_create_action_client(self, action_topic: str) -> ActionClient:
        """获取或创建Action客户端"""
        if action_topic not in self.action_clients:
            self.get_logger().info(f'Creating action client for {action_topic}')
            self.action_clients[action_topic] = ActionClient(
                self,
                ExecuteSkill,
                action_topic
            )
        return self.action_clients[action_topic]

    def _create_skill_executor(self, skill_name: str, skill_type_id: int):
        """创建技能执行函数"""
        # 获取技能定义
        skill_def = get_skill_definition(skill_type_id)
        if not skill_def:
            self.get_logger().error(f'Unknown skill_type_id: {skill_type_id}')
            return None

        action_topic = skill_def.action_topic

        def executor(**params):
            return self._execute_skill_via_action(
                skill_name,
                action_topic,
                params
            )
        return executor

    def _execute_skill_via_action(
        self,
        skill_name: str,
        action_topic: str,
        params: dict
    ) -> tuple[SkillStatus, Any]:
        """通过指定的Action执行技能"""
        self.get_logger().info(
            f'Executing {skill_name} via {action_topic}'
        )

        # 获取或创建对应的Action客户端
        client = self._get_or_create_action_client(action_topic)

        # 等待服务器
        if not client.wait_for_server(timeout_sec=5.0):
            self.get_logger().error(
                f'Action server {action_topic} not available'
            )
            return (SkillStatus.ERROR, None)

        # 执行技能 (与之前相同)
        # ...
```

#### 3. 更新技能绑定逻辑

```python
# 在 process_http_message() 中
for skill_id, skill in self.skill_manager.skills.items():
    if not skill.execute_fn:
        skill.execute_fn = self._create_skill_executor(
            skill.skill_name,
            skill.skill_type_id  # 传入skill_type_id
        )
```

---

## 优点

### 1. 清晰的路由
每个技能有独立的Action话题,路由关系一目了然。

### 2. 分布式部署
可以在不同节点上启动不同的技能服务器:
```bash
# 节点1: 运动控制
ros2 run motion_skills move_to_point_server
ros2 run motion_skills rotate_server

# 节点2: 视觉检测
ros2 run vision_skills detect_object_server

# 节点3: 操作控制
ros2 run manipulation_skills grasp_server
ros2 run manipulation_skills release_server
```

### 3. 易于扩展
添加新技能只需要:
1. 在 `SKILL_DEFINITIONS` 中添加定义
2. 启动对应的Action服务器

### 4. 更好的错误处理
可以针对不同技能类型设置不同的超时和重试策略。

---

## 配置示例

### 在 rules.py 中的完整定义

```python
SKILL_DEFINITIONS = {
    1: SkillDefinition(
        skill_id=1,
        skill_name="MoveToPointSkill",
        description="移动到指定位置",
        action_topic="/skill/navigation/move_to_point",
        required_params=["target"],
    ),
    2: SkillDefinition(
        skill_id=2,
        skill_name="DetectObjectSkill",
        description="检测物体位置",
        action_topic="/skill/vision/detect_object",
        required_params=["entity"],
    ),
    3: SkillDefinition(
        skill_id=3,
        skill_name="GraspObjectSkill",
        description="抓取物体",
        action_topic="/skill/manipulation/grasp",
        required_params=["object_policy"],
    ),
    4: SkillDefinition(
        skill_id=4,
        skill_name="RotateSkill",
        description="旋转机器人",
        action_topic="/skill/navigation/rotate",
        required_params=["template_id"],
    ),
    5: SkillDefinition(
        skill_id=5,
        skill_name="ReleaseObjectSkill",
        description="释放物体",
        action_topic="/skill/manipulation/release",
        required_params=[],
    ),
}
```

---

## 向后兼容

如果想保持向后兼容,可以设置默认值:

```python
action_topic: str = "/skill/execute"  # 默认值
```

这样没有设置 `action_topic` 的技能仍然使用统一的 Action。

---

## 进一步优化: 命名空间

可以使用命名空间组织技能:

```
/skill/
  ├─ navigation/
  │  ├─ move_to_point
  │  └─ rotate
  ├─ vision/
  │  └─ detect_object
  └─ manipulation/
     ├─ grasp
     └─ release
```

---

## 实施建议

### 阶段1: 添加配置
在 `SkillDefinition` 中添加 `action_topic` 字段

### 阶段2: 修改路由逻辑
在 `skill_manager_node.py` 中实现多 Action Client

### 阶段3: 更新下层服务器
让每个技能服务器监听自己的 Action 话题

### 阶段4: 测试验证
确保新旧方式都能正常工作

---

## 总结

通过这个优化:
- ✅ 路由更清晰
- ✅ 支持分布式
- ✅ 易于扩展
- ✅ 更好的性能
- ✅ 更灵活的部署

是否需要我帮你实现这个优化方案?
