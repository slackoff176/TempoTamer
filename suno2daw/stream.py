"""Show results step by step instead of all at the end.

A long job (lock BPM, mastering) reports each finished step through a ``partial(stage, data)``
callback. ``run_streaming`` runs the job in a worker thread and hands those steps to the UI as they
happen, so the interface can show the BPM and key while the audio is still being stretched, and
offer the WAV download before the comparison previews are ready.
"""
from __future__ import annotations

import contextvars
import queue
import threading
from typing import Callable, Iterator

_END = object()


def run_streaming(job: Callable) -> Iterator[tuple]:
    """``job(partial)`` does the work and returns its result.

    Yields ``(stage, data)`` for every ``partial(stage, data)`` call, in order, then
    ``("done", result)``. An exception raised by the job is raised here, after the steps that came
    before it. The worker runs in a copy of the caller's context, so a Gradio progress bar keeps
    working from inside it.
    """
    q: queue.Queue = queue.Queue()
    box: dict = {}

    def work():
        try:
            box["result"] = job(lambda stage, data: q.put((stage, data)))
        except BaseException as e:  # noqa: BLE001  handed back to the caller below
            box["error"] = e
        finally:
            q.put(_END)

    ctx = contextvars.copy_context()
    threading.Thread(target=ctx.run, args=(work,), daemon=True).start()
    while True:
        item = q.get()
        if item is _END:
            break
        yield item
    if "error" in box:
        raise box["error"]
    yield "done", box["result"]
