"""The vectorized rasterizer draws exactly what the triangle-by-triangle z-buffer did.

    python -I tests/test_render.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from integrum.render import rasterize, render  # noqa: E402


def loop_rasterize(sx, sy, depth, shade, T, size):
    """The renderer as it was before 2026-12-12: one triangle at a time into a z-buffer."""
    zbuf = np.full((size, size), -np.inf)
    img = np.zeros((size, size))
    # the 2-D cross product written out: NumPy 2 no longer takes 2-D vectors in np.cross
    ax, ay = sx[T[:, 1]] - sx[T[:, 0]], sy[T[:, 1]] - sy[T[:, 0]]
    bx, by = sx[T[:, 2]] - sx[T[:, 0]], sy[T[:, 2]] - sy[T[:, 0]]
    facing = ax * by - ay * bx
    for t, area in zip(T, facing):
        if abs(area) < 1e-9:
            continue
        xs, ys = sx[t], sy[t]
        x0, x1 = max(int(xs.min()), 0), min(int(np.ceil(xs.max())), size - 1)
        y0, y1 = max(int(ys.min()), 0), min(int(np.ceil(ys.max())), size - 1)
        if x0 > x1 or y0 > y1:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
        d = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
        a = ((ys[1] - ys[2]) * (gx - xs[2]) + (xs[2] - xs[1]) * (gy - ys[2])) / d
        b = ((ys[2] - ys[0]) * (gx - xs[2]) + (xs[0] - xs[2]) * (gy - ys[2])) / d
        g = 1 - a - b
        inside = (a >= -1e-6) & (b >= -1e-6) & (g >= -1e-6)
        if not inside.any():
            continue
        z = a * depth[t[0]] + b * depth[t[1]] + g * depth[t[2]]
        s = a * shade[t[0]] + b * shade[t[1]] + g * shade[t[2]]
        sub = zbuf[y0:y1 + 1, x0:x1 + 1]
        win = inside & (z > sub)
        sub[win] = z[win]
        img[y0:y1 + 1, x0:x1 + 1][win] = s[win]
    return img, ~np.isinf(zbuf)


def _scene(seed, n_tris, size):
    rng = np.random.default_rng(seed)
    n = n_tris * 3
    sx = rng.uniform(-20, size + 20, n)
    sy = rng.uniform(-20, size + 20, n)
    # small triangles mostly, some large ones, some degenerate, and shared depths so ties happen
    scale = np.where(rng.random(n_tris) < 0.9, 3.0, 60.0).repeat(3)
    cx, cy = rng.uniform(0, size, n_tris).repeat(3), rng.uniform(0, size, n_tris).repeat(3)
    sx, sy = cx + (sx - size / 2) / size * scale, cy + (sy - size / 2) / size * scale
    sx[:9] = sx[0]                                     # three degenerate triangles
    depth = np.round(rng.uniform(-5, 5, n), 1)
    shade = rng.uniform(0.1, 0.95, n)
    return sx, sy, depth, shade, np.arange(n).reshape(-1, 3), size


def test_same_pixels_as_the_loop():
    for seed in range(4):
        args = _scene(seed, 3000, 120)
        img, hit = rasterize(*args)
        ref, ref_hit = loop_rasterize(*args)
        assert (hit == ref_hit).all(), seed
        assert np.array_equal(img, ref), (seed, np.abs(img - ref).max())


def test_a_head_renders_the_same():
    # a closed, sphere-like mesh, front and side, as check.py draws heads
    u, v = np.meshgrid(np.linspace(0, np.pi, 40), np.linspace(0, 2 * np.pi, 60))
    V = np.c_[(np.sin(u) * np.cos(v)).ravel() * 6, (np.sin(u) * np.sin(v)).ravel() * 7, np.cos(u).ravel() * 9 + 120]
    idx = np.arange(40 * 60).reshape(60, 40)
    T = np.r_[np.c_[idx[:-1, :-1].ravel(), idx[1:, :-1].ravel(), idx[:-1, 1:].ravel()],
              np.c_[idx[1:, :-1].ravel(), idx[1:, 1:].ravel(), idx[:-1, 1:].ravel()]]
    import integrum.render as R
    for view in ("front", "side"):
        new = np.asarray(render(V, T, view, 200))
        real = R.rasterize
        R.rasterize = loop_rasterize
        try:
            old = np.asarray(render(V, T, view, 200))
        finally:
            R.rasterize = real
        assert np.array_equal(new, old), view


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
