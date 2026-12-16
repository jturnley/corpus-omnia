"""Surface queries and lifting a skin-tight decal clear of a rounder surface, on made-up meshes.

    python -I tests/test_geometry.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from integrum.geometry import Surface, below_share, lift_clear   # noqa: E402


def sphere(n, radius=8.0):
    """A UV sphere: (verts, tris), outward-facing."""
    th = np.linspace(0, np.pi, n + 1)[1:-1]
    ph = np.linspace(0, 2 * np.pi, 2 * n, endpoint=False)
    V = [[0, 0, radius]] + [[radius * np.sin(t) * np.cos(p), radius * np.sin(t) * np.sin(p), radius * np.cos(t)]
                            for t in th for p in ph] + [[0, 0, -radius]]
    m, rows = 2 * n, len(th)
    F = [[0, 1 + j, 1 + (j + 1) % m] for j in range(m)]
    for i in range(rows - 1):
        for j in range(m):
            a, b = 1 + i * m + j, 1 + i * m + (j + 1) % m
            F += [[a, a + m, b], [b, a + m, b + m]]
    last = 1 + (rows - 1) * m
    F += [[last + j, len(V) - 1, last + (j + 1) % m] for j in range(m)]
    return np.asarray(V, float), np.asarray(F, int)


def test_closest_signed():
    V, F = sphere(24)
    s = Surface(V, F)
    P = np.array([[0, 0, 9.0], [0, 0, 7.0], [8.5, 0, 0]])
    _, _, _, d = s.closest(P)
    assert d[0] > 0.9 and d[1] < -0.9 and 0.45 < d[2] < 0.55, d


def test_lift_clears_a_coarse_decal():
    fine = Surface(*sphere(48))
    cap_v, cap_f = sphere(12, radius=8.04)            # a coarse shell 0.04 above the fine head, like vanilla stubble
    keep = cap_v[:, 2] > 3.0                         # just the top: a "shaved head" decal
    idx = -np.ones(len(cap_v), int)
    idx[keep] = np.arange(keep.sum())
    tris = idx[cap_f[keep[cap_f].all(axis=1)]]
    P = cap_v[keep]
    before = below_share(P, tris, fine)
    lifted, lift = lift_clear(P, tris, fine, clearance=0.01)
    top = lift.max()
    after = below_share(lifted, tris, fine)
    assert before > 0.2, before                      # flat triangles cut into the round head
    assert after == 0.0, after
    assert 0 < top < 0.6, top                        # a small lift, not a blown-up shell
    assert lifted.shape == P.shape                   # same layout


def test_far_points_stay():
    fine = Surface(*sphere(32))
    P = np.array([[0, 0, 12.0], [0, 1, 12.0], [1, 0, 12.0]])
    out, lift = lift_clear(P, [[0, 1, 2]], fine)
    assert lift.max() == 0.0 and np.allclose(out, P)


def test_lift_is_capped():
    fine = Surface(*sphere(32))
    P = np.array([[0, 0, 7.9], [0.5, 0, 7.9], [0, 0.5, 7.9]])     # under the skin: needs ~0.1 + clearance
    _, lift = lift_clear(P, [[0, 1, 2]], fine, max_lift=0.05)
    assert np.all(lift <= 0.05 + 1e-9) and lift.max() > 0.04


def _ball_head(n=60):
    """A ball of radius 10 facing +y (x across, z up), as a closed triangle mesh, outward winding."""
    th, ph = np.linspace(0, np.pi, n), np.linspace(0, 2 * np.pi, n, endpoint=False)
    V = np.array([[10 * np.sin(a) * np.cos(b), 10 * np.sin(a) * np.sin(b), 120 + 10 * np.cos(a)]
                  for a in th for b in ph])
    T = []
    for i in range(n - 1):
        for j in range(n):
            a, b, c, d = i * n + j, i * n + (j + 1) % n, (i + 1) * n + j, (i + 1) * n + (j + 1) % n
            T += [(a, c, b), (b, c, d)]
    return V, np.array(T)


def test_face_regions_cover_the_head_once_and_sit_on_the_face():
    from integrum.regions import FACE, face_regions, facegen_marks, region_errors, face_error
    V, T = _ball_head()
    marks = facegen_marks([("FemaleEyesHumanBrown", np.array([[-2.3, 9.6, 123.0], [-2.2, 9.6, 123.1],
                                                              [2.3, 9.6, 123.0], [2.2, 9.6, 123.1]])),
                           ("FemaleBrowsHuman01", np.array([[0.0, 9.0, 125.0]])),
                           ("FemaleMouthHumanoidDefault", np.array([[-1.0, 9.4, 117.0], [1.0, 9.8, 117.0]]))])
    assert np.allclose(marks[0], [-2.25, 9.6, 123.05]) and np.allclose(marks[2], [0.0, 9.8, 117.0])
    R = face_regions(V, T, marks)
    idx = np.concatenate(list(R.values()))
    assert len(idx) == len(V) and len(np.unique(idx)) == len(V)            # every vertex in one region
    for r in FACE:
        assert len(R[r]) and (V[R[r], 1] > 0).all(), r                     # on the front of the head
    assert V[R["forehead"], 2].min() > V[R["mouth"], 2].max()
    assert face_regions(V, T, np.full((3, 3), np.nan)) is None
    moved = V.copy()
    moved[R["eyes"]] += [0.0, 0.0, 0.5]                                      # the eyes placed 0.5 too high
    e = region_errors(moved, V, R)
    assert abs(e["eyes"][0] - 0.5) < 1e-9 and abs(e["eyes"][1] - 0.5) < 1e-9 and e["eyes"][2] < 1e-9
    assert e["eyes"][3] < 1e-6                                              # same shape, only moved
    assert np.allclose(e["nose"], 0, atol=1e-9)
    assert abs(face_error(e) - 0.5 / 6) < 1e-9
    big = V.copy()
    c = V[R["mouth"]].mean(axis=0)
    big[R["mouth"]] = c + (V[R["mouth"]] - c) * 1.2                          # the mouth 20% too big
    assert abs(region_errors(big, V, R)["mouth"][2] - 0.2) < 1e-9
    assert region_errors(big, V, R)["mouth"][3] < 1e-6                     # bigger, not another shape
    lips = V.copy()
    lips[R["mouth"], 2] += 0.3 * np.sign(V[R["mouth"], 2] - c[2])        # fuller lips: another shape
    assert region_errors(lips, V, R)["mouth"][3] > 0.05


if __name__ == "__main__":
    for t in (test_closest_signed, test_lift_clears_a_coarse_decal, test_far_points_stay, test_lift_is_capped,
              test_face_regions_cover_the_head_once_and_sit_on_the_face):
        t()
    print("ok")
