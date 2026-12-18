"""The check step's test that a baked head is its generated face: bake's neck and lid pinning are allowed, any other
change is not.

    python -I tests/test_integrum_check.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from integrum import bake, check  # noqa: E402


def _grid(n=21):
    """An open square sheet in x/z, its lowest row the open edge (the "neck")."""
    xs, zs = np.meshgrid(np.linspace(-10, 10, n), np.linspace(0, 20, n))
    v = np.stack([xs.ravel(), np.zeros(n * n), zs.ravel()], axis=1)
    t = []
    for r in range(n - 1):
        for c in range(n - 1):
            i = r * n + c
            t += [(i, i + 1, i + n), (i + 1, i + n + 1, i + n)]
    return v, np.array(t, dtype=np.int64)


def test_pinning_is_allowed_other_changes_are_not():
    src, tris = _grid()
    gen = src + np.array([0.0, 0.3, 0.0])                     # the generated face, everywhere off the source
    eye = np.array([[3.0, 0.0, 12.0], [3.5, 0.0, 12.0]])
    baked, _ = bake.pin_neck(src, gen, tris)
    baked, lid_fix = bake.pin_lids(src, baked, [eye[:0], eye], [np.zeros(3), np.array([0.0, 0.6, 0.0])])
    assert lid_fix > 0.1
    assert check.head_drift(src, eye, gen, gen, tris) == 0                         # unchanged
    assert check.head_drift(src, eye, baked, gen, tris, lid_fix) == 0               # bake's own changes
    assert check.head_drift(src, eye, baked, gen, tris, 0.0) > 0                    # lids moved past what bake said
    far = baked.copy()
    far[np.argmin(np.linalg.norm(src - (-6, 0, 16), axis=1))] += (0, 0.1, 0)        # away from the eye and the edge
    assert check.head_drift(src, eye, far, gen, tris, lid_fix) == 1
    assert check.head_drift(src, eye, baked[:-1], gen, tris, lid_fix) == len(baked) - 1


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
