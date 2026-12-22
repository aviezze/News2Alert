import asyncio
import threading
import time

from news2alert import turns


async def test_heavy_work_waits_while_a_page_is_being_answered():
    steps, done = [], threading.Event()

    def heavy():
        for n in range(3):
            turns.after_pages()
            steps.append(n)
        done.set()

    with turns.answering():
        work = asyncio.create_task(asyncio.to_thread(heavy))
        await asyncio.sleep(0.2)
        assert steps == []
    await asyncio.wait_for(work, 2)
    assert steps == [0, 1, 2] and done.is_set()


async def test_heavy_work_is_not_put_off_for_ever():
    with turns.answering():
        began = time.monotonic()
        await asyncio.to_thread(turns.after_pages, 0.2)
        assert 0.15 < time.monotonic() - began < 1
