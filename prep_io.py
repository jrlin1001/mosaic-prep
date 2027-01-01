"""Bounded prefetch for file-backed image blocks, preserving acquisition order."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from itertools import islice


def ordered_map(function, iterable, workers=2, depth=4):
    """Yield results in order with at most depth in flight, including completed reads.

    Read failures propagate to the consumer. Only workers with independent file
    handles may read in parallel. Keep writes on the consuming thread.
    """
    if type(workers) is not int or type(depth) is not int or min(workers, depth) < 1:
        raise ValueError("Use positive integer worker and prefetch counts.")
    if workers == 1 or depth == 1:
        yield from map(function, iterable)
        return
    source = iter(iterable)
    queue = deque()
    pool = ThreadPoolExecutor(
        max_workers=min(depth, workers), thread_name_prefix="prep-io"
    )
    try:
        for item in islice(source, depth):
            queue.append(pool.submit(function, item))
        while queue:
            result = queue.popleft().result()
            yield result
            del result
            try:
                item = next(source)
            except StopIteration:
                continue
            queue.append(pool.submit(function, item))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def read_workers(settings, maximum=4):
    """Cap parallel readers for each pipeline stage by the project's worker limit."""
    return max(1, min(maximum, int(settings.get("workers", 2))))
