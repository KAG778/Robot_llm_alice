import pytest
import asyncio
import time
from brain.store.shared_store import SharedStore


def test_basic_get_set():
    store = SharedStore()

    store.set("Global_State", "test_key", "test_value")
    assert store.get("Global_State", "test_key") == "test_value"
    assert store.get("Global_State", "missing", "default") == "default"


def test_versioning():
    store = SharedStore()

    v0 = store.get_version("Global_State")
    store.set("Global_State", "key1", "value1")
    v1 = store.get_version("Global_State")
    store.set("Global_State", "key2", "value2")
    v2 = store.get_version("Global_State")

    assert v1 == v0 + 1
    assert v2 == v1 + 1


def test_timestamps():
    store = SharedStore()

    t0 = store.get_timestamp("Session_Context")
    time.sleep(0.01)
    store.set("Session_Context", "key", "value")
    t1 = store.get_timestamp("Session_Context")

    assert t1 > t0


def test_snapshot():
    store = SharedStore()
    store.set("Global_State", "key", "value")

    snap = store.snapshot()
    assert snap["store"]["Global_State"]["key"] == "value"
    assert "versions" in snap
    assert "timestamps" in snap


@pytest.mark.asyncio
async def test_concurrent_access():
    store = SharedStore()

    async def writer(key: str, count: int):
        for i in range(count):
            store.set("Global_State", key, i)
            await asyncio.sleep(0.001)

    await asyncio.gather(
        writer("key1", 10),
        writer("key2", 10),
        writer("key3", 10)
    )

    # All writes should succeed without race conditions
    assert store.get("Global_State", "key1") is not None
    assert store.get("Global_State", "key2") is not None
    assert store.get("Global_State", "key3") is not None
