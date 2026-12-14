"""Running per-head work on every core: a process pool shared by the steps.

Each step hands `pmap` a top-level function and a list of picklable items; results come back in the items' order, so
nothing a step writes depends on the number of workers or on which worker finished first. With one worker (or one
item) everything runs in this process, which is also what the tests use.
"""
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

from .i18n import tr


BLAS_THREADS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")


def default_workers():
    """Every logical CPU but two, so the system stays responsive; at least one."""
    return max(1, (os.cpu_count() or 4) - 2)


def pmap(fn, items, workers=None, init=None, initargs=(), progress=None, chunksize=None):
    """[fn(item) for item in items], spread over `workers` processes (default_workers() when None). `init(*initargs)`
    runs once in each worker first (in this process too when it runs alone). `progress` is a short label: the count is
    printed now and then as items finish. A worker that raises stops the step, as a plain loop would."""
    return list(pimap(fn, items, workers, init, initargs, progress, chunksize))


def pimap(fn, items, workers=None, init=None, initargs=(), progress=None, chunksize=None):
    """pmap, yielding each result in the items' order as soon as it and those before it are done."""
    items = list(items)
    workers = default_workers() if workers is None else max(1, int(workers))
    workers = min(workers, len(items)) or 1
    ticker = _Ticker(len(items), progress)
    if workers == 1:
        if init:
            init(*initargs)
        for it in items:
            yield fn(it)
            ticker.step()
        ticker.done()
        return
    chunksize = chunksize or max(1, min(16, len(items) // (workers * 8)))
    # One maths thread per worker: the workers already fill the cores, and a BLAS pool in each of them as well
    # would put dozens of threads on every core. Set while the workers start (they copy the environment).
    saved = {k: os.environ.get(k) for k in BLAS_THREADS}
    os.environ.update({k: "1" for k in BLAS_THREADS})
    try:
        ex = ProcessPoolExecutor(workers, initializer=init, initargs=initargs)
        results = ex.map(fn, items, chunksize=chunksize)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    with ex:
        for r in results:
            yield r
            ticker.step()
    ticker.done()


class _Ticker:
    """'<label>: n of N' on one line, at most every two seconds."""

    def __init__(self, total, label):
        self.total, self.label, self.n, self.last = total, label, 0, 0.0

    def step(self):
        self.n += 1
        now = time.monotonic()
        if self.label and now - self.last >= 2:
            self.last = now
            print("\r" + tr("{step}: {n} of {total}").format(step=self.label, n=self.n, total=self.total),
                  end="", file=sys.stderr, flush=True)

    def done(self):
        if self.label and self.last:
            print("\r" + tr("{step}: {n} of {total}").format(step=self.label, n=self.n, total=self.total),
                  file=sys.stderr, flush=True)
