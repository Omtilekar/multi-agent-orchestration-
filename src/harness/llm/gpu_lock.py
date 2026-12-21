"""One model call at a time, across every event loop and thread in this process."""

from __future__ import annotations

import asyncio
import threading
from collections import deque
from types import TracebackType


class _Waiter:
    def __init__(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.turn: asyncio.Future[None] = self.loop.create_future()
        self.owns_lock = False

    def wake(self) -> None:
        if not self.turn.done():
            self.turn.set_result(None)


class GpuLock:
    """First-come, first-served async lock. Not re-entrant.

    `asyncio.Lock` is tied to one event loop, but ADK's synchronous runner starts its own loop in a
    thread, so each waiter is woken through its own loop instead.
    """

    def __init__(self) -> None:
        # Guards everything below, never held across an await. Re-entrant because garbage collection
        # can close a dropped waiter, which takes the mutex again, on a thread already holding it.
        self._mutex = threading.RLock()
        self._held = False
        self._waiters: deque[_Waiter] = deque()

    @property
    def locked(self) -> bool:
        return self._held

    async def acquire(self) -> None:
        with self._mutex:
            if not self._held:
                self._held = True
                return
            waiter = _Waiter()
            self._waiters.append(waiter)
        try:
            await waiter.turn
        except BaseException:  # cancelled, or dropped together with its event loop
            with self._mutex:
                handed_over = waiter.owns_lock
                if not handed_over and waiter in self._waiters:
                    self._waiters.remove(waiter)
            if handed_over:
                self.release()
            raise

    def release(self) -> None:
        with self._mutex:
            if not self._held:
                raise RuntimeError("GPU lock released while not held")
            while self._waiters:
                waiter = self._waiters.popleft()
                try:
                    waiter.loop.call_soon_threadsafe(waiter.wake)
                except RuntimeError:  # its event loop is closed, so it can never run
                    continue
                waiter.owns_lock = True
                return
            self._held = False

    async def __aenter__(self) -> None:
        await self.acquire()

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()


GPU_LOCK = GpuLock()
"""The process-wide lock. Every model call goes through it."""
