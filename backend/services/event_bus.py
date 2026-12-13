"""In-memory asyncio event bus for real-time Server-Sent Events (SSE) per task."""

import asyncio
from collections import OrderedDict, defaultdict
from typing import Any, Dict, Optional, Set


class TaskEventBus:
    """Broadcasts JSON-serializable execution events to subscribed SSE streams."""

    def __init__(self, max_sticky_tasks: int = 128) -> None:
        self._subscribers: Dict[str, Set[asyncio.Queue[Dict[str, Any]]]] = defaultdict(set)
        self._sticky: OrderedDict[str, Dict[str, Dict[str, Any]]] = OrderedDict()
        self._max_sticky_tasks = max_sticky_tasks

    def subscribe(self, task_id: str) -> asyncio.Queue[Dict[str, Any]]:
        queue: asyncio.Queue[Dict[str, Any]] = asyncio.Queue(maxsize=256)
        self._subscribers[task_id].add(queue)
        return queue

    def subscribe_with_sticky(
        self, task_id: str
    ) -> tuple[asyncio.Queue[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
        """Atomically subscribe and capture prior sticky lifecycle events without race gaps."""
        queue: asyncio.Queue[Dict[str, Any]] = asyncio.Queue(maxsize=256)
        sticky_snapshot = dict(self._sticky.get(task_id, {}))
        self._subscribers[task_id].add(queue)
        return queue, sticky_snapshot

    def unsubscribe(self, task_id: str, queue: asyncio.Queue[Dict[str, Any]]) -> None:
        subs = self._subscribers.get(task_id)
        if not subs:
            return
        subs.discard(queue)
        if not subs:
            self._subscribers.pop(task_id, None)

    async def publish(self, task_id: str, event_type: str, data: Dict[str, Any]) -> None:
        if event_type == "tool_discovered":
            task_sticky = self._sticky.setdefault(task_id, {})
            task_sticky[event_type] = data
            self._sticky.move_to_end(task_id)
            while len(self._sticky) > self._max_sticky_tasks:
                self._sticky.popitem(last=False)

        subs = list(self._subscribers.get(task_id, ()))
        if not subs:
            return
        payload = {"event": event_type, "data": data}
        for queue in subs:
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            await queue.put(payload)


event_bus = TaskEventBus()
