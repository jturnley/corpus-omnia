"""incremental.py: what is reused between runs, and what isn't.

    python -I tests/test_incremental.py
"""
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import incremental  # noqa: E402
import outdir  # noqa: E402

KEY = r"meshes\actors\character\facegendata\facegeom\skyrim.esm\00013bbd.nif"


def _run(out, settings, heads, full=False):
    """One run of a side: `heads` is {key: (stamp, base)}; returns (kept keys, converted keys)."""
    held = None if full else incremental.hold(out, "women")
    before = outdir.claim(out, "women")
    reuse = incremental.Reuse(out, "women", settings, enabled=not full)
    kept, made = [], []
    try:
        for k, (stamp, base) in heads.items():
            if reuse.info(k, stamp) is None:
                reuse.note_info(k, stamp, {"key": k})
            else:
                reuse.note_info(k, stamp, reuse.info(k, stamp))
            fp = incremental.task_fingerprint(stamp, "hphp", base)
            if reuse.take(k, fp):
                kept.append(k)
            else:
                (out / k).parent.mkdir(parents=True, exist_ok=True)
                (out / k).write_text(f"{stamp} {settings}")
                made.append(k)
            reuse.note_done(k, fp)
        reuse.save()
    finally:
        incremental.release(out, "women")
        outdir.record(out, "women", before)
    assert held is None or not held.exists()
    return kept, made


def test_unchanged_heads_are_kept_and_changed_ones_redone():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "out"
        k2 = KEY.replace("00013bbd", "00013bbe")
        base = np.arange(9, dtype=float).reshape(3, 3)
        assert _run(out, "s1", {KEY: ("a", base), k2: ("b", base)}) == ([], [KEY, k2])
        assert _run(out, "s1", {KEY: ("a", base), k2: ("b", base)}) == ([KEY, k2], [])
        assert (out / KEY).read_text() == "a s1"            # put back, not rewritten
        # the file changed, then the head part's base
        assert _run(out, "s1", {KEY: ("a2", base), k2: ("b", base)}) == ([k2], [KEY])
        assert _run(out, "s1", {KEY: ("a2", base), k2: ("b", base + 1)}) == ([KEY], [k2])
        # other settings, or a full run, redo everything
        assert _run(out, "s2", {KEY: ("a2", base), k2: ("b", base + 1)}) == ([], [KEY, k2])
        assert _run(out, "s2", {KEY: ("a2", base), k2: ("b", base + 1)}, full=True) == ([], [KEY, k2])
        assert _run(out, "s2", {KEY: ("a2", base), k2: ("b", base + 1)}) == ([KEY, k2], [])
        # a head no longer in the load order is gone, and listed nowhere
        assert _run(out, "s2", {KEY: ("a2", base)}) == ([KEY], [])
        assert not (out / k2).exists()
        listed = (out / outdir.MANIFESTS["women"]).read_text().split()
        assert listed == [KEY]                              # the cache isn't in the manifest


def test_a_run_that_stops_leaves_no_cache():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "out"
        _run(out, "s1", {KEY: ("a", None)})
        incremental.hold(out, "women")
        outdir.claim(out, "women")
        incremental.Reuse(out, "women", "s1")                # the run starts, then stops before save()
        assert not (out / incremental.CACHES["women"]).exists()
        assert _run(out, "s1", {KEY: ("a", None)}) == ([], [KEY])


def test_a_dry_run_keeps_the_cache():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "out"
        _run(out, "s1", {KEY: ("a", None)})
        r = incremental.Reuse(out, "women", "s1", write=False)
        assert r.info(KEY, "a") == {"key": KEY}
        assert r.info(KEY, "other") is None
        assert (out / incremental.CACHES["women"]).exists()


def test_digest_tells_arrays_and_types_apart():
    a = np.zeros(3)
    assert incremental.digest(a) == incremental.digest(np.zeros(3))
    assert incremental.digest(a) != incremental.digest(np.zeros(3, dtype=np.float32))
    assert incremental.digest(a) != incremental.digest(np.zeros((3, 1)))
    assert incremental.digest("1") != incremental.digest(1)
    assert incremental.digest({"b": 1, "a": 2}) == incremental.digest({"a": 2, "b": 1})
    assert incremental.digest(None, ["x"]) != incremental.digest(["x"], None)


def test_npz_digest_ignores_when_the_file_was_written():
    with tempfile.TemporaryDirectory() as d:
        p1, p2 = Path(d) / "1.npz", Path(d) / "2.npz"
        np.savez(p1, verts=np.ones((4, 3)))
        np.savez(p2, verts=np.ones((4, 3)))
        os.utime(p2, (0, 0))
        assert incremental.npz_digest(p1) == incremental.npz_digest(p2)


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
