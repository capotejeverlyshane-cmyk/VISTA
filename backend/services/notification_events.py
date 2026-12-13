import asyncio

# Each SSE connection gets a signal after a local commit. Streams also reconcile
# with the database to pick up changes committed by another server worker.
listeners: set[asyncio.Event] = set()


def notify_dashboards():
    for listener in listeners:
        listener.set()
