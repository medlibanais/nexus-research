"""Standalone research worker: ``python -m app.workers``.

Runs independently of the API so long research jobs never depend on an HTTP request. Handles
SIGTERM/SIGINT gracefully: stops claiming, gives active runs a grace period, then releases their
leases so another worker resumes them.
"""

from __future__ import annotations

import asyncio
import contextlib
import signal

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.main import build_container, build_runner

log = get_logger("worker")


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    container = build_container(settings)
    runner = build_runner(container)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):  # not available on Windows event loops
            loop.add_signal_handler(sig, stop.set)
    task = asyncio.create_task(runner.run_forever())
    try:
        await stop.wait()
    finally:
        log.info("worker_stopping")
        await runner.shutdown(grace_seconds=25)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        await container.engine.dispose()


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main())
