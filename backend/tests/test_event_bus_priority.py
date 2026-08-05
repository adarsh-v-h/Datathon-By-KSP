"""
Unit tests for backend/pipeline/event_bus.py (Priority & Deduplication)
"""

import asyncio
from pipeline.event_bus import AsyncEventBus, DomainEvent, EventType, EventPriority


def test_event_bus_deduplication():
    async def _test():
        bus = AsyncEventBus()
        ev1 = DomainEvent(event_type=EventType.CASE_UPDATED, entity_id="284", station_id=14)
        ev2 = DomainEvent(event_type=EventType.CASE_UPDATED, entity_id="284", station_id=14)

        pub1 = bus.publish(ev1)
        pub2 = bus.publish(ev2)

        assert pub1 is True
        assert pub2 is False  # Deduplicated duplicate pending event
        assert bus.deduped_count == 1
        assert bus.queue_length == 1

    asyncio.run(_test())


def test_event_bus_priority_ordering():
    async def _test():
        bus = AsyncEventBus()
        processed = []

        async def handler(event: DomainEvent):
            processed.append(event.entity_id)

        bus.subscribe(EventType.STATION_UPDATED, handler)
        bus.subscribe(EventType.CASE_CREATED, handler)

        low_ev = DomainEvent(
            event_type=EventType.STATION_UPDATED,
            entity_id="STATION_LOW",
            station_id=14,
            priority=EventPriority.LOW
        )
        high_ev = DomainEvent(
            event_type=EventType.CASE_CREATED,
            entity_id="CASE_HIGH",
            station_id=14,
            priority=EventPriority.HIGH
        )

        bus.publish(low_ev)
        bus.publish(high_ev)

        bus.start()
        await bus.stop()

        assert len(processed) == 2
        assert processed[0] == "CASE_HIGH"  # HIGH priority processed before LOW
        assert processed[1] == "STATION_LOW"

    asyncio.run(_test())
