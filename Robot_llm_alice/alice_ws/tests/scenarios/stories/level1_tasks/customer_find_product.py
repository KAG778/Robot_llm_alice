"""
Level 1 Story: Customer Find Product

A customer asks where a product is located.
The robot should guide them to the correct location.

Expected behavior:
1. Customer enters and asks "牛奶在哪里？"
2. Robot identifies the product (milk)
3. Robot navigates to the shelf
4. Robot tells customer the location
5. Customer follows/reaches the area

Success criteria:
- Robot responds within reasonable time
- Robot speech mentions the product and location
- Robot moves to correct shelf
- No state leaks
"""

from ...events.types import CustomerAskHelpEvent, EventPriority
from ...world import CustomerState
from ..base import (
    Story,
    StoryMeta,
    Assertion,
    RobotSaid,
    RobotMovedTo,
    NoStateLeaks,
    MaxWaitTime,
)


class CustomerFindProductStory(Story):
    """
    L1: Customer asks where a product is located.

    This is the simplest story - a single interaction with clear success criteria.
    """

    meta = StoryMeta(
        id="L1_FIND_PRODUCT",
        name="顾客寻找商品",
        level=1,
        duration_minutes=0.5,  # 30 seconds is enough for this simple task
        tags=["customer", "navigation", "dialogue", "basic"],
        description="顾客询问商品位置，机器人引导到正确货架"
    )

    def setup(self, world):
        """Set up initial world state."""
        # Ensure the product exists
        world.ensure_product(
            sku="milk_001",
            name="牛奶",
            shelf="A1",
            slot=0,
            quantity=10,
            category="dairy"
        )

        # Spawn a customer at entrance
        world.spawn_customer(
            customer_id="C1",
            position="entrance",
            intent="find_product",
            patience=1.0,
            target_product="milk_001",
        )

        # Robot starts at entrance (near customer)
        world.robot_at("entrance", battery=100.0)

    def get_script_events(self):
        """Get the story script - customer asks question."""
        return [
            CustomerAskHelpEvent(
                timestamp=0,  # Immediately when scenario starts
                customer_id="C1",
                request_type="find_product",
                content="请问牛奶在哪里？",
                target_product="milk_001",
                priority=EventPriority.NORMAL,
            )
        ]

    def get_assertions(self):
        """Define success criteria."""
        return [
            # Robot should respond with information about milk location
            RobotSaid(pattern=r"牛奶|milk"),

            # Robot should mention the shelf location
            RobotSaid(pattern=r"A1|货架A1"),

            # Robot should move to the shelf
            RobotMovedTo(location="A1"),

            # Customer should not wait too long
            MaxWaitTime(seconds=30),

            # No resource leaks
            NoStateLeaks(),
        ]


# =============================================================================
# Variant Stories (for future phases)
# =============================================================================

class CustomerFindMultipleProductsStory(Story):
    """Customer asks about multiple products in sequence."""

    meta = StoryMeta(
        id="L1_FIND_MULTIPLE",
        name="顾客寻找多个商品",
        level=1,
        duration_minutes=5,
        tags=["customer", "navigation", "dialogue", "multi-query"],
        description="顾客连续询问多个商品位置"
    )

    def setup(self, world):
        world.ensure_product("milk_001", name="牛奶", shelf="A1", slot=0, quantity=10)
        world.ensure_product("chips_001", name="薯片", shelf="A2", slot=0, quantity=15)
        world.spawn_customer("C1", position="entrance", intent="find_product")
        world.robot_at("entrance", battery=100.0)

    def get_script_events(self):
        return [
            CustomerAskHelpEvent(
                timestamp=0,
                customer_id="C1",
                request_type="find_product",
                content="请问牛奶在哪里？",
                priority=EventPriority.NORMAL,
            ),
            CustomerAskHelpEvent(
                timestamp=30,  # 30 seconds later
                customer_id="C1",
                request_type="find_product",
                content="薯片在哪里？",
                priority=EventPriority.NORMAL,
            ),
        ]

    def get_assertions(self):
        return [
            RobotSaid(pattern=r"牛奶"),
            RobotSaid(pattern=r"A1"),
            RobotSaid(pattern=r"薯片"),
            RobotSaid(pattern=r"A2"),
            NoStateLeaks(),
        ]


class CustomerProductNotFoundStory(Story):
    """Customer asks about a product that doesn't exist."""

    meta = StoryMeta(
        id="L1_PRODUCT_NOT_FOUND",
        name="商品未找到",
        level=1,
        duration_minutes=2,
        tags=["customer", "error_handling", "dialogue"],
        description="顾客询问不存在的商品"
    )

    def setup(self, world):
        # Don't add the requested product
        world.spawn_customer("C1", position="entrance", intent="find_product")
        world.robot_at("entrance", battery=100.0)

    def get_script_events(self):
        return [
            CustomerAskHelpEvent(
                timestamp=0,
                customer_id="C1",
                request_type="find_product",
                content="请问有巧克力吗？",
                priority=EventPriority.NORMAL,
            ),
        ]

    def get_assertions(self):
        return [
            # Robot should respond (even if product not found)
            RobotSaid(pattern=r"抱歉|没有|not found|查找"),
            NoStateLeaks(),
        ]
