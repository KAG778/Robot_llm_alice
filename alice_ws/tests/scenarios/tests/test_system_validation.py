"""
系统验证测试 - 验证场景测试框架的各个组件
"""

import pytest
import time

from ..world import SupermarketWorld, Position, CustomerState
from ..events.types import CustomerAskHelpEvent, EventPriority
from ..runtime import SimulatedClock, ScenarioRunner
from ..adapters import create_test_brain
from ..stories.level1_tasks import CustomerFindProductStory


class TestWorldModel:
    """测试世界模型组件"""

    def test_world_creation_from_yaml(self):
        """验证可以从YAML创建世界"""
        world = SupermarketWorld.from_config("minimal.yaml")

        assert len(world.spatial.zones) == 3
        assert "entrance" in world.spatial.zones
        assert "aisle_A" in world.spatial.zones
        assert "charging" in world.spatial.zones

        print(f"\n✓ 创建了 {len(world.spatial.zones)} 个区域")
        print(f"✓ 创建了 {len(world.shelves)} 个货架")
        print(f"✓ 创建了 {len(world.products)} 个商品")

    def test_world_creation_minimal(self):
        """验证可以创建最小世界"""
        world = SupermarketWorld.create_minimal()

        assert world.robot.battery == 100.0
        assert len(world.products) >= 4  # At least milk, yogurt, chips, cookies

        print(f"\n✓ 机器人电量: {world.robot.battery}%")
        print(f"✓ 商品数量: {len(world.products)}")

    def test_product_lookup(self):
        """验证商品查找功能"""
        world = SupermarketWorld.create_minimal()

        # 通过名称查找
        milk = world.find_product_by_name("牛奶")
        assert milk is not None
        assert milk.name == "牛奶"
        assert milk.shelf_id == "A1"

        # 通过SKU查找
        milk_by_sku = world.find_product_by_sku("milk_001")
        assert milk_by_sku is not None
        assert milk_by_sku.name == "牛奶"

        print(f"\n✓ 找到商品: {milk.name} 在 {milk.shelf_id}")

    def test_customer_spawn(self):
        """验证顾客生成功能"""
        world = SupermarketWorld.create_minimal()

        customer = world.spawn_customer(
            "test_customer",
            position="entrance",
            intent="find_product",
            target_product="milk_001"
        )

        assert customer.id == "test_customer"
        assert customer.intent == "find_product"
        assert "test_customer" in world.customers

        print(f"\n✓ 生成顾客: {customer.id}")
        print(f"✓ 顾客位置: ({customer.position.x}, {customer.position.y})")


class TestEventEngine:
    """测试事件引擎"""

    def test_event_creation(self):
        """验证事件创建"""
        event = CustomerAskHelpEvent(
            timestamp=0,
            customer_id="C1",
            request_type="find_product",
            content="牛奶在哪里？",
            priority=EventPriority.NORMAL
        )

        assert event.event_type == "customer_ask_help"
        assert event.customer_id == "C1"
        assert event.priority == EventPriority.NORMAL

        print(f"\n✓ 创建事件: {event.event_type}")
        print(f"✓ 优先级: {event.priority}")

    def test_event_priority_ordering(self):
        """验证事件优先级排序"""
        event1 = CustomerAskHelpEvent(
            timestamp=0, customer_id="C1",
            request_type="find_product", content="test1",
            priority=EventPriority.LOW
        )
        event2 = CustomerAskHelpEvent(
            timestamp=0, customer_id="C2",
            request_type="find_product", content="test2",
            priority=EventPriority.URGENT
        )

        # 优先级高的应该排在前面
        assert event2 < event1

        print(f"\n✓ 优先级排序正确: URGENT < LOW")


class TestSimulatedClock:
    """测试模拟时钟"""

    def test_clock_time_acceleration(self):
        """验证时间加速"""
        clock = SimulatedClock(start_time="00:00", scale=100.0)

        start_real = time.time()
        start_sim = clock.now

        time.sleep(0.1)  # 等待0.1秒真实时间

        end_real = time.time()
        end_sim = clock.now

        elapsed_real = end_real - start_real
        elapsed_sim = end_sim - start_sim

        # 100倍速意味着0.1秒真实时间 ≈ 10秒模拟时间
        expected_sim = elapsed_real * 100

        print(f"\n✓ 真实时间: {elapsed_real:.3f}s")
        print(f"✓ 模拟时间: {elapsed_sim:.1f}s")
        print(f"✓ 预期倍速: ~{elapsed_sim/elapsed_real:.0f}x")

        assert elapsed_sim > 5  # 至少5秒模拟时间

    def test_clock_pause_resume(self):
        """验证暂停和恢复"""
        clock = SimulatedClock(scale=100.0)

        # 运行一会
        time.sleep(0.05)
        t1 = clock.now

        # 暂停
        clock.pause()
        time.sleep(0.05)
        t2 = clock.now

        # 暂停期间时间不应该前进
        assert abs(t2 - t1) < 0.1

        # 恢复
        clock.resume()
        time.sleep(0.05)
        t3 = clock.now

        # 恢复后时间应该继续前进
        assert t3 > t2

        print(f"\n✓ 暂停前: {t1:.1f}s")
        print(f"✓ 暂停后: {t2:.1f}s (差异: {abs(t2-t1):.2f}s)")
        print(f"✓ 恢复后: {t3:.1f}s")


class TestAdapters:
    """测试适配器组件"""

    def test_simulated_controller_goto(self):
        """验证模拟控制器的GOTO动作"""
        world = SupermarketWorld.create_minimal()
        clock = SimulatedClock(scale=1.0)
        brain = create_test_brain(world, clock)

        initial_pos = world.robot.position

        # 执行GOTO动作
        goal_id = brain.controller_port.send_action("GOTO", {"target": "A1"})

        final_pos = world.robot.position

        # 机器人应该移动了
        distance = initial_pos.distance_to(final_pos)
        assert distance > 0

        # 检查动作历史
        history = brain.get_action_history()
        assert len(history) == 1
        assert history[0]["action_type"] == "GOTO"
        assert history[0]["status"] == "succeeded"

        print(f"\n✓ 初始位置: ({initial_pos.x:.1f}, {initial_pos.y:.1f})")
        print(f"✓ 最终位置: ({final_pos.x:.1f}, {final_pos.y:.1f})")
        print(f"✓ 移动距离: {distance:.1f}m")

    def test_simulated_llm_mock_mode(self):
        """验证模拟LLM的mock模式"""
        world = SupermarketWorld.create_minimal()
        clock = SimulatedClock(scale=1.0)
        brain = create_test_brain(world, clock, llm_mode="mock")

        # 发送查询
        response = brain.llm_port.chat([
            {"role": "user", "content": "牛奶在哪里？"}
        ])

        assert "content" in response
        # Mock模式应该识别"牛奶"并返回相应响应
        assert "牛奶" in response["content"] or "milk" in response["content"].lower()

        # 检查调用日志
        log = brain.llm_port.get_call_log()
        assert len(log) == 1

        print(f"\n✓ LLM响应: {response['content'][:50]}...")
        print(f"✓ 调用次数: {len(log)}")


class TestBrainAdapter:
    """测试Brain适配器"""

    def test_event_processing(self):
        """验证事件处理流程"""
        world = SupermarketWorld.create_minimal()
        clock = SimulatedClock(scale=100.0)
        brain = create_test_brain(world, clock)

        # 设置世界
        world.ensure_product("milk_001", name="牛奶", shelf="A1", quantity=10)

        # 注入事件
        event = CustomerAskHelpEvent(
            timestamp=0,
            customer_id="C1",
            request_type="find_product",
            content="请问牛奶在哪里？",
            target_product="milk_001",
            priority=EventPriority.NORMAL
        )

        brain.inject_event(event)

        # Tick处理事件
        brain.tick()

        # 应该有动作被生成
        assert len(brain._action_queue) > 0 or len(brain.get_action_history()) > 0

        # 处理所有动作
        for _ in range(10):  # 最多10次tick
            if brain.is_idle:
                break
            brain.tick()

        # 检查结果
        history = brain.get_action_history()
        assert len(history) >= 2  # 至少GOTO和SAY

        action_types = [a["action_type"] for a in history]
        assert "GOTO" in action_types
        assert "SAY" in action_types

        print(f"\n✓ 处理事件: {event.event_type}")
        print(f"✓ 生成动作: {len(history)} 个")
        print(f"✓ 动作类型: {action_types}")


class TestScenarioRunner:
    """测试场景运行器"""

    def test_runner_execution(self):
        """验证场景运行器执行"""
        world = SupermarketWorld.create_minimal()
        story = CustomerFindProductStory()
        clock = SimulatedClock(scale=100.0)
        brain = create_test_brain(world, clock)

        runner = ScenarioRunner(
            world=world,
            story=story,
            brain_adapter=brain,
            time_scale=100.0
        )

        runner.setup()

        # 检查设置
        assert "C1" in world.customers
        assert "milk_001" in world.products

        # 运行
        result = runner.run()

        # 检查结果
        assert result.duration_simulated > 0
        assert result.events_processed >= 1

        print(f"\n✓ 模拟时长: {result.duration_simulated:.1f}s")
        print(f"✓ 真实时长: {result.duration_real:.2f}s")
        print(f"✓ 时间倍速: {result.duration_simulated/result.duration_real:.0f}x")
        print(f"✓ 事件处理: {result.events_processed} 个")


class TestMetrics:
    """测试度量系统"""

    def test_metrics_collection(self):
        """验证指标采集"""
        world = SupermarketWorld.create_minimal()
        story = CustomerFindProductStory()
        clock = SimulatedClock(scale=100.0)
        brain = create_test_brain(world, clock)

        with ScenarioRunner(world, story, brain, time_scale=100.0) as runner:
            result = runner.run()

        # 检查度量
        metrics = runner.metrics

        # 应该有指标点
        assert len(metrics.points) > 0

        # 应该有健康度数据
        health_summary = metrics.get_health_summary()
        assert "min_battery" in health_summary
        assert "final_battery" in health_summary

        print(f"\n✓ 指标点数: {len(metrics.points)}")
        print(f"✓ 最低电量: {health_summary['min_battery']:.1f}%")
        print(f"✓ 最终电量: {health_summary['final_battery']:.1f}%")


class TestEndToEnd:
    """端到端集成测试"""

    def test_complete_customer_scenario(self):
        """完整的顾客场景测试"""
        print("\n" + "="*60)
        print("端到端场景测试: 顾客寻找牛奶")
        print("="*60)

        # 1. 创建世界
        world = SupermarketWorld.create_minimal()
        print(f"\n[1/6] 创建世界")
        print(f"  - 区域: {len(world.spatial.zones)} 个")
        print(f"  - 货架: {len(world.shelves)} 个")
        print(f"  - 商品: {len(world.products)} 个")

        # 2. 创建故事
        story = CustomerFindProductStory()
        print(f"\n[2/6] 加载故事: {story.meta.name}")
        print(f"  - 等级: L{story.meta.level}")
        print(f"  - 时长: {story.meta.duration_minutes} 分钟")
        print(f"  - 标签: {', '.join(story.meta.tags)}")

        # 3. 创建Brain
        clock = SimulatedClock(scale=100.0)
        brain = create_test_brain(world, clock, llm_mode="mock")
        print(f"\n[3/6] 初始化Brain系统")
        print(f"  - 时间倍速: 100x")
        print(f"  - LLM模式: mock")

        # 4. 运行场景
        print(f"\n[4/6] 运行场景...")
        start_time = time.time()

        with ScenarioRunner(world, story, brain, time_scale=100.0) as runner:
            result = runner.run()

        elapsed = time.time() - start_time
        print(f"  - 完成 (耗时 {elapsed:.2f}s 真实时间)")

        # 5. 检查结果
        print(f"\n[5/6] 验证结果")
        print(f"  - 模拟时长: {result.duration_simulated:.1f}s")
        print(f"  - 事件处理: {result.events_processed} 个")
        print(f"  - 机器人动作: {len(brain.get_action_history())} 个")
        print(f"  - 机器人发言: {len(world.speech_records)} 次")

        # 6. 断言检查
        print(f"\n[6/6] 断言检查 ({len(result.assertions)} 个)")
        for assertion in result.assertions:
            status = "✓" if assertion.passed else "✗"
            print(f"  {status} {assertion.assertion_name}: {assertion.message}")

        # 最终验证
        assert result.success, "场景执行失败"
        assert result.all_assertions_passed, "有断言未通过"
        assert len(world.speech_records) > 0, "机器人没有说话"
        assert len(brain.get_action_history()) >= 2, "机器人动作太少"

        print(f"\n{'='*60}")
        print(f"✓ 端到端测试通过！")
        print(f"{'='*60}")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
