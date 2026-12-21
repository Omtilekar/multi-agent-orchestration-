"""The GPU lock is ordered, survives cancellation and works across event loops."""

from __future__ import annotations

import asyncio
import threading

import pytest

from harness.llm.gpu_lock import GpuLock


async def settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


def test_waiters_run_in_order_without_overlap() -> None:
    async def scenario() -> list[str]:
        lock = GpuLock()
        events: list[str] = []

        async def work(name: str) -> None:
            async with lock:
                events.append(f"{name}+")
                await settle()
                events.append(f"{name}-")

        await asyncio.gather(*(work(n) for n in "abc"))
        assert not lock.locked
        return events

    assert asyncio.run(scenario()) == ["a+", "a-", "b+", "b-", "c+", "c-"]


def test_released_on_error() -> None:
    async def scenario() -> None:
        lock = GpuLock()
        with pytest.raises(KeyError):
            async with lock:
                raise KeyError
        assert not lock.locked

    asyncio.run(scenario())


def test_cancelled_waiter_is_skipped() -> None:
    async def scenario() -> None:
        lock = GpuLock()
        await lock.acquire()
        first = asyncio.create_task(lock.acquire())
        second = asyncio.create_task(lock.acquire())
        await settle()
        first.cancel()
        await settle()
        lock.release()
        await asyncio.wait_for(second, 1)
        lock.release()
        assert not lock.locked

    asyncio.run(scenario())


def test_cancel_during_handover_does_not_leak_the_lock() -> None:
    async def scenario() -> None:
        lock = GpuLock()
        await lock.acquire()
        waiter = asyncio.create_task(lock.acquire())
        await settle()
        lock.release()  # hands the lock to the waiter, which has not resumed yet
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        assert not lock.locked

    asyncio.run(scenario())


def test_waiter_on_a_closed_loop_does_not_keep_the_lock() -> None:
    lock = GpuLock()
    asyncio.run(lock.acquire())
    dead_loop = asyncio.new_event_loop()
    waiter = dead_loop.create_task(lock.acquire())
    dead_loop.run_until_complete(asyncio.sleep(0.01))
    dead_loop.close()  # without cancelling the waiter
    assert not waiter.done()
    lock.release()
    assert not lock.locked


def test_no_overlap_across_event_loops() -> None:
    lock = GpuLock()
    active, peak, done = 0, 0, 0

    async def work() -> None:
        nonlocal active, peak, done
        for _ in range(20):
            async with lock:
                active += 1
                peak = max(peak, active)
                await asyncio.sleep(0.001)
                active -= 1
                done += 1

    threads = [threading.Thread(target=lambda: asyncio.run(work()), daemon=True) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert (peak, done, lock.locked) == (1, 60, False)


def test_release_without_acquire_is_an_error() -> None:
    with pytest.raises(RuntimeError):
        GpuLock().release()
