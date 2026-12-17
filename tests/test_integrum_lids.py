"""bake.pin_lids: the skin around each eye moves with that eye, so the lid opening keeps the source head's shape.

    python -I tests/test_integrum_lids.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from integrum.bake import pin_lids   # noqa: E402


def face():
    """A flat face (x, z grid at y = 0) and two eyes: a few points each, at x = -3 and x = +3."""
    xs = np.linspace(-8, 8, 81)
    V = np.array([(x, 0.0, z) for x in xs for z in np.linspace(-4, 4, 41)])
    eye = np.array([(0, 0.3, 0), (0.5, 0.3, 0), (-0.5, 0.3, 0), (0, 0.3, 0.3), (0, 0.3, -0.3)])
    return V, [eye + (-3, 0, 0), eye + (3, 0, 0)]


def test_lids_follow_their_eye_and_fade_out():
    V, sides = face()
    rng = np.random.default_rng(1)
    new = V + rng.normal(0, 0.1, V.shape)                       # a ragged generated face
    shifts = [np.array([-0.4, 0.6, 0.4]), np.array([0.4, 0.65, 0.4])]
    out, fix = pin_lids(V, new, sides, shifts, inner=0.8, blend=1.5)
    for pts, shift in zip(sides, shifts):
        d = np.min(np.linalg.norm(V[:, None] - pts[None], axis=2), axis=1)
        lid = d <= 0.8
        assert lid.any() and np.allclose(out[lid], V[lid] + shift)          # the source lid, moved with its eye
    both = np.min([np.min(np.linalg.norm(V[:, None] - p[None], axis=2), axis=1) for p in sides], axis=0)
    far = both >= 2.3
    assert far.any() and np.allclose(out[far], new[far])                    # the generated face beyond the band
    for pts, shift in zip(sides, shifts):
        d = np.min(np.linalg.norm(V[:, None] - pts[None], axis=2), axis=1)
        f = np.clip(1 - (d - 0.8) / 1.5, 0, 1)
        f = f * f * (3 - 2 * f)                                             # smoothstep across the band
        mine = (d > 0.8) & (d < 2.3) & (d <= both)                          # in this eye's band, nearer to it
        assert mine.any() and np.allclose(out[mine], new[mine] + f[mine, None] * (V[mine] + shift - new[mine]))
    mid = np.abs(V[:, 0]) < 0.3                                             # between the eyes, beyond both bands
    assert np.allclose(out[mid], new[mid])
    assert fix > 0


def test_a_vertex_near_both_eyes_follows_the_nearer():
    V = np.array([(-0.2, 0, 0), (0.2, 0, 0)])
    sides = [np.array([(-0.5, 0, 0)]), np.array([(0.5, 0, 0)])]
    out, _ = pin_lids(V, V.copy(), sides, [np.array([-1.0, 0, 0]), np.array([1.0, 0, 0])], inner=0.8)
    assert np.allclose(out, [(-1.2, 0, 0), (1.2, 0, 0)])


def test_no_eyes_changes_nothing():
    V, _ = face()
    new = V + 0.1
    out, fix = pin_lids(V, new, [np.zeros((0, 3)), np.zeros((0, 3))], [np.zeros(3), np.zeros(3)])
    assert np.allclose(out, new) and fix == 0.0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
