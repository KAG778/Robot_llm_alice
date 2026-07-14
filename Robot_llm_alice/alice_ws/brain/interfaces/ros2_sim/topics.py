from collections import defaultdict
from typing import Callable, Any, Dict, List, Optional
from .scheduler import SimScheduler
from .qos import QoSProfile


class TopicBus:
    """Simulated topic pub/sub bus"""

    def __init__(self, scheduler: SimScheduler):
        self._scheduler = scheduler
        self._subscribers: Dict[str, List[tuple]] = defaultdict(list)
        self._queues: Dict[str, List[Any]] = defaultdict(list)

    def publish(self, topic: str, msg: Any, qos: QoSProfile = None) -> None:
        """Publish message to topic"""
        qos = qos or QoSProfile()

        # Store in a simple in-memory queue for polling-style consumers.
        self._queues[topic].append(msg)
        if len(self._queues[topic]) > qos.depth:
            # Drop oldest for simplicity.
            self._queues[topic] = self._queues[topic][-qos.depth :]

        for callback, sub_qos in self._subscribers[topic]:
            # Schedule delivery with 1ms latency
            self._scheduler.schedule_after(0.001, callback, msg)

    def subscribe(self, topic: str, callback: Callable[[Any], None], qos: QoSProfile = None) -> int:
        """Subscribe to topic"""
        qos = qos or QoSProfile()
        self._subscribers[topic].append((callback, qos))
        return len(self._subscribers[topic]) - 1

    def take(self, topic: str) -> Optional[Any]:
        """Pop oldest queued message for topic, or None."""
        q = self._queues.get(topic)
        if not q:
            return None
        return q.pop(0)
