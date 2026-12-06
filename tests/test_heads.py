"""heads.py helpers that need no game files or PyNifly.

    python -I tests/test_heads.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import heads  # noqa: E402


def test_eye_uv_weights_are_full_in_the_eyes_and_fade_out():
    (cx, cz), (hx, hz) = heads.EYE_UV_ZONE
    verts = np.array([
        (-cx, 6.0, cz),                                     # left eye: full
        (cx, 6.0, cz),                                      # right eye: full (the rule is the same on both sides)
        (-(cx + hx + heads.EYE_UV_FADE / 2), 6.0, cz),      # halfway through the fade
        (-(cx + hx + heads.EYE_UV_FADE * 2), 6.0, cz),      # past it
        (-cx, 6.0, cz + hz + heads.EYE_UV_FADE * 2),        # well above the eye
        (-cx, 2.0, cz),                                     # the back of the head
        (-cx, 6.0, cz),                                     # off HPH's surface
        (-cx, 6.0, cz),                                     # another UV island
    ])
    uvs = np.full((len(verts), 2), 0.5)
    ref = uvs + (0.006, 0.0)
    ref[-1] = uvs[-1] + (0.05, 0.0)
    dist = np.zeros(len(verts))
    dist[-2] = 0.1
    w = heads.eye_uv_weights(verts, uvs, ref, dist)
    assert np.allclose(w, [1, 1, 0.5, 0, 0, 0, 0, 0])


def test_uv_area_sign_shows_a_turned_triangle():
    tris = np.array([[0, 1, 2]])
    uvs = np.array([(0, 0), (1, 0), (0, 1)], float)
    assert heads._uv_area(uvs, tris)[0] > 0
    assert heads._uv_area(uvs[[0, 2, 1]], tris)[0] < 0


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
