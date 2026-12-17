"""bake.pin_neck: a generated head's neck edge goes back on the source head's, where the body joins.

    python -I tests/test_integrum_neck.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from integrum.bake import neck_edge, pin_neck   # noqa: E402


def tube(rings=8, around=16, dup_seam=True):
    """An open tube from z=0 (the neck edge) to z=7 (a second, higher open edge), with a UV seam: the first
    column's vertices are copied, as a head mesh's seam copies are."""
    V, idx = [], {}
    for r in range(rings):
        for a in range(around + (1 if dup_seam else 0)):
            th = 2 * np.pi * (a % around) / around
            idx[r, a] = len(V)
            V.append((np.cos(th) * 5, np.sin(th) * 5, float(r)))
    T = []
    for r in range(rings - 1):
        for a in range(around):
            b = a + 1 if dup_seam else (a + 1) % around
            T += [(idx[r, a], idx[r, b], idx[r + 1, a]), (idx[r, b], idx[r + 1, b], idx[r + 1, a])]
    return np.array(V), np.array(T)


def test_neck_edge_is_the_lowest_open_loop_with_every_seam_copy():
    V, T = tube()
    ring = neck_edge(V, T)
    assert set(ring) == set(np.flatnonzero(V[:, 2] == 0))     # 17 vertices: 16 points and the seam copy
    assert len(ring) == 17


def test_pin_neck_puts_the_edge_back_and_fades_out():
    V, T = tube()
    new = V.copy()
    new[:, :2] *= 0.99                                         # the generated neck comes out a little thinner
    out, fix = pin_neck(V, new, T, radius=2.0)
    edge = V[:, 2] == 0
    assert np.allclose(out[edge], V[edge])                     # on the body again
    assert np.allclose(out[V[:, 2] >= 2], new[V[:, 2] >= 2])  # the face above the band is the generated one
    mid = V[:, 2] == 1                                         # half way: smoothstep(0.5) = 0.5
    assert np.allclose(out[mid], (V[mid] + new[mid]) / 2)
    assert abs(fix - 0.05) < 1e-9


def test_pin_neck_without_an_open_edge_changes_nothing():
    V = np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)], float)
    T = np.array([(0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2)])
    new = V + 0.1
    out, fix = pin_neck(V, new, T)
    assert np.allclose(out, new) and fix == 0.0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
