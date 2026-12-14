"""Only redo what changed: each side keeps the FaceGen heads from its last run whose inputs haven't changed.

A head's inputs are its FaceGen file (which mod or archive it comes from, its size and time) and what it was converted
with: the action, the head part's base vertices, and for a vanilla head its new head part and the shapes conformed to
it. Everything the whole run shares (the tool itself, the mode, the reference meshes) is the run's settings; when they
change, every head is redone. Head part files, morphs.ini, the SMP XML and the NPC plugins are always rebuilt, as they
are quick.

The cache sits in the output next to each side's manifest. It is removed when a run starts and written when it ends,
so after a failed run the next one redoes everything rather than trusting files it can't vouch for. Last run's heads are
moved aside (hold()) before the output is cleared for the new run, moved back as they are reused (take()), and what is
left over is removed (release()).

Nothing here is shown to the user; the sides print the counts.
"""
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

VERSION = 1
import outdir  # noqa: E402
from outdir import CACHES  # noqa: E402  (corpus_renovatum_cache.json and hph_male_plus_cache.json)
HOLDS = {"women": "_reuse_women", "men": "_reuse_men"}


def _feed(h, obj):
    """Hash `obj` (nested dicts, lists, tuples, numpy arrays, Paths, strings, numbers, None) into `h`."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        h.update(f"{type(obj).__name__}:{obj!r};".encode("utf-8"))
    elif isinstance(obj, Path):
        _feed(h, str(obj))
    elif isinstance(obj, dict):
        h.update(b"{")
        for k in sorted(obj, key=str):
            _feed(h, str(k))
            _feed(h, obj[k])
        h.update(b"}")
    elif isinstance(obj, (list, tuple, set, frozenset)):
        h.update(b"[")
        for x in (sorted(obj, key=repr) if isinstance(obj, (set, frozenset)) else obj):
            _feed(h, x)
        h.update(b"]")
    elif hasattr(obj, "dtype") and hasattr(obj, "tobytes"):          # numpy array
        import numpy as np
        a = np.ascontiguousarray(obj)
        h.update(f"nd:{a.dtype.str}:{a.shape};".encode("ascii"))
        h.update(a.tobytes())
    else:
        raise TypeError(f"can't fingerprint {type(obj).__name__}")


def digest(*objs):
    h = hashlib.sha1()
    for o in objs:
        _feed(h, o)
    return h.hexdigest()


def file_digest(path):
    """The content of a file (None for no file)."""
    if not path:
        return None
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def npz_digest(path):
    """The arrays of a .npz file (the file itself holds the time it was written)."""
    if not path:
        return None
    import numpy as np
    with np.load(path) as d:
        return digest({k: d[k] for k in d.files})


def code_fingerprint():
    """The tool's own code: the exe when frozen, else every .py file of the tool and the men's side."""
    if getattr(sys, "frozen", False):
        st = os.stat(sys.executable)
        return f"exe:{st.st_size}:{st.st_mtime_ns}"
    here = Path(__file__).resolve().parent
    files = sorted([*here.glob("*.py"), *(here / "hph_male_plus").glob("*.py")])
    return digest([(p.name, file_digest(p)) for p in files])


def loose_stamp(path, origin):
    st = os.stat(path)
    return f"loose|{origin}|{str(path).lower()}|{st.st_size}|{st.st_mtime_ns}"


def archive_stamp(bsa, key):
    st = os.stat(bsa)
    return f"bsa|{str(bsa).lower()}|{st.st_size}|{st.st_mtime_ns}|{key}"


def task_fingerprint(stamp, action, base, extra=None):
    """What a head's output depends on beyond the run's settings."""
    return digest(stamp, action, base, extra)


def hold(out, side):
    """Before the output is cleared for `side`: move last run's reusable heads aside. Returns the hold folder, or
    None when there is nothing to reuse."""
    out = Path(out)
    h = out / HOLDS[side]
    shutil.rmtree(h, ignore_errors=True)            # left over from a run that stopped
    data = _read(out, side)
    keys = [k for k, e in data.get("heads", {}).items() if e.get("task") and (out / k).is_file()]
    if not keys:
        return None
    for k in keys:
        dst = h / k
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.replace(out / k, dst)
    return h


def release(out, side):
    """Remove whatever wasn't reused."""
    shutil.rmtree(Path(out) / HOLDS[side], ignore_errors=True)


def _read(out, side):
    if Path(out).is_dir():
        outdir.migrate(out)                 # a 2.x output's cache under its old name
    p = Path(out) / CACHES[side]
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class Reuse:
    """One side's cache for one run. With `enabled` False (--full, or a dry run) nothing is reused, but a real run
    still writes the cache for the next one."""

    def __init__(self, out, side, settings, enabled=True, write=True):
        self.out, self.side, self.settings, self.write = Path(out), side, settings, write
        data = _read(out, side)
        valid = enabled and data.get("version") == VERSION and data.get("settings") == settings
        self.old = data.get("heads", {}) if valid else {}
        self.new = {}
        self.kept = 0
        if write:
            (self.out / CACHES[side]).unlink(missing_ok=True)

    def info(self, key, stamp):
        """Last run's classification of an unchanged file, or None."""
        e = self.old.get(key)
        return e["info"] if e and e.get("stamp") == stamp and "info" in e else None

    def note_info(self, key, stamp, info):
        self.new[key] = {"stamp": stamp, "info": info}

    def take(self, key, task):
        """Put last run's head back if it was made from the same inputs; True when it was."""
        e = self.old.get(key)
        if not e or e.get("task") != task:
            return False
        src = self.out / HOLDS[self.side] / key
        if not src.is_file():
            return False
        dst = self.out / key
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, dst)
        self.kept += 1
        return True

    def note_done(self, key, task):
        """A head that is in the output now, made from `task`'s inputs."""
        self.new.setdefault(key, {})["task"] = task

    def forget(self, key):
        """A head that was taken back out (its head part group fell back)."""
        if key in self.new:
            self.new[key].pop("task", None)

    def save(self):
        if not self.write:
            return
        p = self.out / CACHES[self.side]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"version": VERSION, "settings": self.settings, "heads": self.new},
                                separators=(",", ":")), encoding="utf-8")
