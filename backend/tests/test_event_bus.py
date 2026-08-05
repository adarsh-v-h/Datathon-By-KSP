"""
Unit tests for backend/pipeline/event_bus.py
"""

import asyncio
from pipeline.event_bus import AsyncEventBus, DomainEvent, EventType


def test_event_bus_publish_subscribe():
    async def _test():
        bus = AsyncEventBus()
        received_events = []

        async def handle_case_created(event: DomainEvent):
            received_events.append(event)

        bus.subscribe(EventType.CASE_CREATED, handle_case_created)
        bus.start()

        ev = DomainEvent(
            event_type=EventType.CASE_CREATED,
            entity_id="284",
            station_id=14,
            payload={"crime_type": "Robbery"}
        )
        bus.publish(ev)

        # Wait for queue to process
        await asyncio.sleep(0.1)

        assert len(received_events) == 1
        assert received_events[0].entity_id == "284"
        assert received_events[0].station_id == 14
        assert received_events[0].payload["crime_type"] == "Robbery"

        await bus.stop()

    asyncio.run(_test())
