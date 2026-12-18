"""Fingerprints that tell the generate and bake steps whether a head's inputs changed since the last run, so an
unchanged head is kept instead of made again, and so bake can tell its own files from files changed since.

A fingerprint is a SHA-256 over a head's inputs: the numbers of the mapping or corpus face it comes from, the NPC's
record values, the options, and a stamp (size and modification time) of every file it is read from. Floating-point
arrays are hashed to about five significant digits, so a refit that differs only by rounding (the order threads add
numbers in) counts as unchanged; a change big enough to see on a face is far bigger than that.

GENERATE_VERSION and BAKE_VERSION are part of every fingerprint: raise one when the way that step makes a head
changes, and the next run makes every head again.
"""
import hashlib
import json
import os
from pathlib import Path

import numpy as np

GENERATE_VERSION = 2                    # 2: restyle mappings (the NPC's own face, redrawn)
BAKE_VERSION = 4

_KEEP_BITS = np.uint32(0xFFFFFF00)       # float32 with its 8 lowest mantissa bits cleared: about 1 part in 32000


def array_digest(arrays):
    """SHA-256 (hex) of named arrays ({name: array}), in name order; floating-point values to about five
    significant digits."""
    h = hashlib.sha256()
    for name in sorted(arrays):
        a = np.asarray(arrays[name])
        if a.dtype.kind == "f":
            a = (np.ascontiguousarray(a, dtype=np.float32).view(np.uint32) & _KEEP_BITS)
            a = np.where(a == np.uint32(0x80000000), np.uint32(0), a)          # -0.0 and 0.0 alike
        elif a.dtype.kind in "OU":
            a = np.asarray([str(x) for x in a.reshape(-1)], dtype=str)
        h.update(f"{name}|{a.dtype.str}|{a.shape}|".encode())
        h.update(np.ascontiguousarray(a).tobytes())
    return h.hexdigest()


def npz_digest(path):
    """array_digest of every array in an .npz file (the file's own bytes carry a time stamp, so they can't be
    compared)."""
    with np.load(path, allow_pickle=False) as d:
        return array_digest({k: d[k] for k in d.files})


def stamp(path):
    """[size, modification time in ns] of a file, or None when it doesn't exist."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [st.st_size, st.st_mtime_ns]


def digest(*parts):
    """SHA-256 (hex) of JSON-serialisable parts."""
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def same_file(path, recorded):
    """Whether `path` exists with the stamp recorded for it."""
    return recorded is not None and stamp(path) == list(recorded)


def norm(path):
    """A path compared case-insensitively, as Windows and the game compare them."""
    return os.path.normcase(os.path.normpath(str(Path(path))))
