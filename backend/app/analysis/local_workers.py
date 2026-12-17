"""Small bounded pool for cancellation-safe local analysis work."""

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor


_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="briefready-analysis")
_permits = threading.BoundedSemaphore(4)


class LocalWorkerBusy(RuntimeError):
    pass


async def run_local(function, *args):
    if not _permits.acquire(blocking=False):
        raise LocalWorkerBusy("Local analysis workers are busy")
    try:
        future = _executor.submit(function, *args)
    except Exception:
        _permits.release()
        raise
    future.add_done_callback(lambda _: _permits.release())
    return await asyncio.wrap_future(future)
