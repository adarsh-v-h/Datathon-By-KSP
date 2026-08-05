"""
Asynchronous Prioritized Event Bus & Domain Event Definitions
Provides non-blocking async queue-based event dispatching with:
- Priority levels (HIGH: Case status/accused/evidence, MEDIUM: officer assignment, LOW: station metadata)
- Event deduplication & idempotency
- Graceful worker processing
"""

import asyncio
import sys
import os
import uuid
import time
from enum import IntEnum

backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)


class EventPriority(IntEnum):
    HIGH = 1
    MEDIUM = 2
    LOW = 3


class EventType:
    CASE_CREATED = "CaseCreated"
    CASE_UPDATED = "CaseUpdated"
    EVIDENCE_ADDED = "EvidenceAdded"
    EVIDENCE_REMOVED = "EvidenceRemoved"
    OFFICER_ASSIGNED = "OfficerAssigned"
    ACCUSED_UPDATED = "AccusedUpdated"
    STATION_UPDATED = "StationUpdated"


# Priority mapping table
DEFAULT_EVENT_PRIORITIES = {
    EventType.CASE_CREATED: EventPriority.HIGH,
    EventType.CASE_UPDATED: EventPriority.HIGH,
    EventType.EVIDENCE_ADDED: EventPriority.HIGH,
    EventType.ACCUSED_UPDATED: EventPriority.HIGH,
    EventType.OFFICER_ASSIGNED: EventPriority.MEDIUM,
    EventType.STATION_UPDATED: EventPriority.LOW,
}


class DomainEvent:
    def __init__(
        self,
        event_type: str,
        entity_id: str,
        station_id: int,
        payload: dict | None = None,
        priority: EventPriority | None = None,
        event_id: str | None = None,
        timestamp: float | None = None,
    ):
        self.event_id = event_id or str(uuid.uuid4())
        self.event_type = event_type
        self.entity_id = entity_id
        self.station_id = station_id
        self.payload = payload or {}
        self.priority = priority or DEFAULT_EVENT_PRIORITIES.get(event_type, EventPriority.MEDIUM)
        self.timestamp = timestamp or time.time()

    def deduplication_key(self) -> str:
        return f"{self.event_type}:{self.entity_id}"

    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "entity_id": self.entity_id,
            "station_id": self.station_id,
            "priority": int(self.priority),
            "payload": self.payload,
            "timestamp": self.timestamp,
        }


class AsyncEventBus:
    """
    In-memory asynchronous prioritized event bus.
    Uses asyncio.PriorityQueue to prioritize high-urgency events.
    Enforces idempotency by deduplicating pending duplicate events for the same entity.
    """

    def __init__(self):
        self._handlers: dict[str, list] = {}
        self._queue: asyncio.PriorityQueue = asyncio.PriorityQueue()
        self._pending_keys: set[str] = set()
        self._worker_task: asyncio.Task | None = None
        self._processed_count: int = 0
        self._deduped_count: int = 0

    def subscribe(self, event_type: str, handler_func):
        """Register an async or sync handler for a given event_type."""
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        self._handlers[event_type].append(handler_func)

    def publish(self, event: DomainEvent) -> bool:
        """
        Non-blocking prioritized publish.
        Deduplicates if an event for the same entity_type:entity_id is already queued.
        """
        key = event.deduplication_key()
        if key in self._pending_keys:
            self._deduped_count += 1
            return False  # Idempotent skip for duplicate in-flight event

        try:
            self._pending_keys.add(key)
            # PriorityQueue sorts by tuple: (priority, timestamp, event_id, event)
            self._queue.put_nowait((int(event.priority), event.timestamp, event.event_id, event))
            return True
        except Exception as e:
            self._pending_keys.discard(key)
            print(f"[EventBus] Error publishing event {event.event_id}: {e}", file=sys.stderr)
            return False

    async def _process_queue(self):
        """Background worker loop processing prioritized queued events."""
        while True:
            try:
                item = await self._queue.get()
                _, _, _, event = item
                key = event.deduplication_key()

                try:
                    handlers = self._handlers.get(event.event_type, [])
                    for handler in handlers:
                        try:
                            if asyncio.iscoroutinefunction(handler):
                                await handler(event)
                            else:
                                handler(event)
                        except Exception as he:
                            print(
                                f"[EventBus] Exception in handler {handler.__name__} for event {event.event_type}: {he}",
                                file=sys.stderr,
                            )
                    self._processed_count += 1
                finally:
                    self._pending_keys.discard(key)
                    self._queue.task_done()

            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"[EventBus] Worker error: {e}", file=sys.stderr)

    def start(self):
        """Start the background worker task."""
        if self._worker_task is None or self._worker_task.done():
            loop = asyncio.get_event_loop()
            self._worker_task = loop.create_task(self._process_queue())

    async def stop(self):
        """Gracefully drain queue and stop worker task."""
        if self._worker_task:
            await self._queue.join()
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass

    @property
    def queue_length(self) -> int:
        return self._queue.qsize()

    @property
    def processed_count(self) -> int:
        return self._processed_count

    @property
    def deduped_count(self) -> int:
        return self._deduped_count


# Global singleton instance
global_event_bus = AsyncEventBus()
