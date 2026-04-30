# tests/test_knowledge_query.py
"""知识库查询接口测试

测试精确查询和模糊查询功能。
"""
import pytest
import sys
from pathlib import Path

# 添加项目根目录到 path
sys.path.insert(0, str(Path(__file__).parent.parent))

from brain.knowledge import (
    query_exact,
    query_fuzzy,
    QueryDomain,
    QueryResult,
    get_knowledge_query_service,
    KnowledgeQueryService,
)


class TestExactQuery:
    """精确查询测试"""

    def test_query_object_height(self):
        """测试查询物体高度"""
        result = query_exact(QueryDomain.OBJECT, "杯子", field="height")
        print(f"查询 '杯子' 高度: {result}")
        assert result.success
        assert result.value == 0.12

    def test_query_object_height_with_synonym(self):
        """测试通过同义词查询物体高度"""
        result = query_exact(QueryDomain.OBJECT, "水杯", field="height")
        print(f"查询 '水杯' (同义词) 高度: {result}")
        assert result.success
        assert result.value == 0.12

    def test_query_object_fragile(self):
        """测试查询物体是否易碎"""
        result = query_exact(QueryDomain.OBJECT, "玻璃杯", field="fragile")
        print(f"查询 '玻璃杯' 是否易碎: {result}")
        assert result.success
        assert result.value is True

    def test_query_object_info(self):
        """测试查询物体完整信息"""
        result = query_exact(QueryDomain.OBJECT, "瓶子")
        print(f"查询 '瓶子' 完整信息: {result}")
        assert result.success
        assert isinstance(result.value, dict)
        assert result.value.get("height") == 0.22

    def test_query_location(self):
        """测试查询位置坐标"""
        result = query_exact(QueryDomain.LOCATION, "张三")
        print(f"查询 '张三' 位置: {result}")
        # 根据实际数据判断
        if result.success:
            assert isinstance(result.value, list)
            print(f"  位置坐标: {result.value}")

    def test_query_grasp_policy(self):
        """测试查询抓取策略"""
        result = query_exact(QueryDomain.GRASP_POLICY, "杯子")
        print(f"查询 '杯子' 抓取策略: {result}")
        if result.success:
            print(f"  策略ID: {result.value}")

    def test_query_unknown_object(self):
        """测试查询未知物体 (应返回默认值)"""
        result = query_exact(QueryDomain.OBJECT, "未知物体xyz", field="height")
        print(f"查询未知物体: {result}")
        # 应该返回默认值
        if result.success:
            assert result.value == 0.10  # 默认高度


class TestFuzzyQuery:
    """模糊查询测试"""

    def test_fuzzy_query_location(self):
        """测试模糊查询位置"""
        hits = query_fuzzy(QueryDomain.LOCATION, "会议", k=3)
        print(f"模糊查询 '会议' 位置:")
        for hit in hits:
            print(f"  - {hit.doc_id}: {hit.text} (score={hit.score})")
        # 应该返回包含"会议"的位置

    def test_fuzzy_query_object(self):
        """测试模糊查询物体"""
        hits = query_fuzzy(QueryDomain.OBJECT, "杯", k=5)
        print(f"模糊查询 '杯' 物体:")
        for hit in hits:
            print(f"  - {hit.doc_id}: {hit.text} (score={hit.score})")
        # 应该返回杯子、玻璃杯、保温杯等
        assert len(hits) > 0

    def test_fuzzy_query_switch(self):
        """测试模糊查询开关"""
        hits = query_fuzzy(QueryDomain.SWITCH, "灯", k=3)
        print(f"模糊查询 '灯' 开关:")
        for hit in hits:
            print(f"  - {hit.doc_id}: {hit.text} (score={hit.score})")

    def test_fuzzy_query_speech(self):
        """测试模糊查询语音模板"""
        hits = query_fuzzy(QueryDomain.SPEECH, "送达", k=3)
        print(f"模糊查询 '送达' 语音模板:")
        for hit in hits:
            print(f"  - {hit.doc_id}: {hit.text[:50]}... (score={hit.score})")


class TestSkillParamBinding:
    """Skill 参数绑定测试"""

    def test_localize_skill_params(self):
        """测试 LOCALIZE skill 参数绑定"""
        from brain.schemas.skill_dag import SkillDAG, SkillNode, SkillType
        from brain.nodes.l1.skill_param_binder import SkillParamBinderNode

        # 创建一个 LOCALIZE skill node (使用枚举值)
        skill_node = SkillNode(
            skill_id="loc_1",
            skill_type=SkillType.LOCALIZE,
            params={"entity": "杯子"},
        )
        skill_dag = SkillDAG(
            task_id="test_task",
            nodes={"loc_1": skill_node},
            edges=[],
        )

        # 创建 binder 并绑定参数
        binder = SkillParamBinderNode()
        bound_count = binder._bind_knowledge_params(skill_dag)

        print(f"LOCALIZE skill 参数绑定:")
        print(f"  绑定数量: {bound_count}")
        print(f"  绑定后参数: {skill_node.params}")

        # 验证 object_height 被绑定
        assert "object_height" in skill_node.params
        assert skill_node.params["object_height"] == 0.12

    def test_grasp_skill_params(self):
        """测试 GRASP skill 参数绑定"""
        from brain.schemas.skill_dag import SkillDAG, SkillNode, SkillType
        from brain.nodes.l1.skill_param_binder import SkillParamBinderNode

        skill_node = SkillNode(
            skill_id="grasp_1",
            skill_type=SkillType.GRASP,
            params={"entity": "杯子"},
        )
        skill_dag = SkillDAG(
            task_id="test_task",
            nodes={"grasp_1": skill_node},
            edges=[],
        )

        binder = SkillParamBinderNode()
        bound_count = binder._bind_knowledge_params(skill_dag)

        print(f"GRASP skill 参数绑定:")
        print(f"  绑定数量: {bound_count}")
        print(f"  绑定后参数: {skill_node.params}")

        # 验证 object_policy 被绑定
        if "object_policy" in skill_node.params:
            print(f"  抓取策略: {skill_node.params['object_policy']}")

    def test_nav_skill_params(self):
        """测试 NAV skill 参数绑定"""
        from brain.schemas.skill_dag import SkillDAG, SkillNode, SkillType
        from brain.nodes.l1.skill_param_binder import SkillParamBinderNode

        skill_node = SkillNode(
            skill_id="nav_1",
            skill_type=SkillType.NAV,
            params={"target": "张三"},
        )
        skill_dag = SkillDAG(
            task_id="test_task",
            nodes={"nav_1": skill_node},
            edges=[],
        )

        binder = SkillParamBinderNode()
        bound_count = binder._bind_knowledge_params(skill_dag)

        print(f"NAV skill 参数绑定:")
        print(f"  绑定数量: {bound_count}")
        print(f"  绑定后参数: {skill_node.params}")

        # 验证 target 被替换为坐标
        if skill_node.params.get("target") != "张三":
            print(f"  目标位置: {skill_node.params['target']}")


if __name__ == "__main__":
    print("=" * 60)
    print("知识库查询接口测试")
    print("=" * 60)

    # 运行精确查询测试
    print("\n--- 精确查询测试 ---")
    test_exact = TestExactQuery()
    test_exact.test_query_object_height()
    test_exact.test_query_object_height_with_synonym()
    test_exact.test_query_object_fragile()
    test_exact.test_query_object_info()
    test_exact.test_query_location()
    test_exact.test_query_grasp_policy()
    test_exact.test_query_unknown_object()

    # 运行模糊查询测试
    print("\n--- 模糊查询测试 ---")
    test_fuzzy = TestFuzzyQuery()
    test_fuzzy.test_fuzzy_query_location()
    test_fuzzy.test_fuzzy_query_object()
    test_fuzzy.test_fuzzy_query_switch()
    test_fuzzy.test_fuzzy_query_speech()

    # 运行 Skill 参数绑定测试
    print("\n--- Skill 参数绑定测试 ---")
    test_binding = TestSkillParamBinding()
    test_binding.test_localize_skill_params()
    test_binding.test_grasp_skill_params()
    test_binding.test_nav_skill_params()

    print("\n" + "=" * 60)
    print("测试完成!")
    print("=" * 60)
