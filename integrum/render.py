"""Small software renderer for review images: a head mesh, shaded, from the front or the side. No GPU, no textures.

Skyrim's head model space: +x is the head's left, +y is forward (the face looks along +y), +z is up.
"""
import numpy as np
from PIL import Image, ImageDraw

VIEWS = {
    "front": (np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0]), np.array([0.0, 1.0, 0.0])),
    "side": (np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0]), np.array([-1.0, 0.0, 0.0])),
}


def _normals(V, T):
    fn = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    vn = np.zeros_like(V)
    for i in range(3):
        np.add.at(vn, T[:, i], fn)
    return vn / np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)


def render(verts, tris, view="front", size=320, frame=None):
    """A greyscale PIL image of the mesh. `frame` = (centre, half_width) keeps several renders at the same scale."""
    V, T = np.asarray(verts, dtype=float), np.asarray(tris, dtype=np.int64)
    right, up, toward = VIEWS[view]
    if frame is None:
        c = (V.max(0) + V.min(0)) / 2
        half = max(np.ptp(V @ right), np.ptp(V @ up)) / 2 * 1.05
    else:
        c, half = frame
    sx = ((V - c) @ right / half * 0.5 + 0.5) * (size - 1)
    sy = (0.5 - (V - c) @ up / half * 0.5) * (size - 1)
    depth = (V - c) @ toward
    light = np.array([0.35, 0.45, 0.8]) @ np.array([right, toward, up])
    shade = np.clip(_normals(V, T) @ (light / np.linalg.norm(light)), 0, 1) * 0.85 + 0.1

    img, hit = rasterize(sx, sy, depth, shade, T, size)
    out = (img * 255).astype(np.uint8)
    out[~hit] = 40
    return Image.fromarray(out, "L")


def rasterize(sx, sy, depth, shade, T, size):
    """(shade image, covered mask): every triangle's pixels, the nearest one (largest depth) winning, and an earlier
    triangle winning a tie, as a z-buffer filled triangle by triangle would. Vectorized: triangles are grouped by the
    size of their screen box and each group is rasterized at once, so the work is a few large array operations
    (which NumPy runs with AVX2 where the CPU has it) instead of a Python loop over thousands of triangles. The
    arithmetic per pixel is the loop's, so the image is the same."""
    T = np.asarray(T, dtype=np.int64)
    xs, ys = sx[T], sy[T]                                   # (n, 3)
    area = ((xs[:, 1] - xs[:, 0]) * (ys[:, 2] - ys[:, 0]) - (ys[:, 1] - ys[:, 0]) * (xs[:, 2] - xs[:, 0]))
    x0 = np.maximum(xs.min(1).astype(np.int64), 0)
    x1 = np.minimum(np.ceil(xs.max(1)).astype(np.int64), size - 1)
    y0 = np.maximum(ys.min(1).astype(np.int64), 0)
    y1 = np.minimum(np.ceil(ys.max(1)).astype(np.int64), size - 1)
    keep = (np.abs(area) >= 1e-9) & (x0 <= x1) & (y0 <= y1)
    ext = np.maximum(x1 - x0, y1 - y0) + 1
    pix, tri, zs, ss = [], [], [], []
    k = 1
    while keep.any():
        sel = np.flatnonzero(keep & (ext <= k))
        keep[sel] = False
        if len(sel):
            for start in range(0, len(sel), max(1, 2_000_000 // (k * k))):
                part = sel[start:start + max(1, 2_000_000 // (k * k))]
                off = np.arange(k)
                gx = x0[part, None, None] + off[None, None, :]
                gy = y0[part, None, None] + off[None, :, None]
                gx, gy = np.broadcast_arrays(gx, gy)
                X, Y = xs[part][:, :, None, None], ys[part][:, :, None, None]
                d = (Y[:, 1] - Y[:, 2]) * (X[:, 0] - X[:, 2]) + (X[:, 2] - X[:, 1]) * (Y[:, 0] - Y[:, 2])
                a = ((Y[:, 1] - Y[:, 2]) * (gx - X[:, 2]) + (X[:, 2] - X[:, 1]) * (gy - Y[:, 2])) / d
                b = ((Y[:, 2] - Y[:, 0]) * (gx - X[:, 2]) + (X[:, 0] - X[:, 2]) * (gy - Y[:, 2])) / d
                g = 1 - a - b
                inside = ((a >= -1e-6) & (b >= -1e-6) & (g >= -1e-6)
                          & (gx <= x1[part, None, None]) & (gy <= y1[part, None, None]))
                t3 = T[part][:, :, None, None]
                z = a * depth[t3[:, 0]] + b * depth[t3[:, 1]] + g * depth[t3[:, 2]]
                sh = a * shade[t3[:, 0]] + b * shade[t3[:, 1]] + g * shade[t3[:, 2]]
                w = np.nonzero(inside)
                pix.append(gy[w[0], w[1], w[2]] * size + gx[w[0], w[1], w[2]])
                tri.append(part[w[0]])
                zs.append(z[w])
                ss.append(sh[w])
        k *= 2
    img, hit = np.zeros(size * size), np.zeros(size * size, dtype=bool)
    if pix:
        pix, tri, zs, ss = map(np.concatenate, (pix, tri, zs, ss))
        order = np.lexsort((tri, -zs, pix))                 # by pixel, nearest first, earliest triangle first
        pix, ss = pix[order], ss[order]
        first = np.ones(len(pix), dtype=bool)
        first[1:] = pix[1:] != pix[:-1]
        img[pix[first]] = ss[first]
        hit[pix[first]] = True
    return img.reshape(size, size), hit.reshape(size, size)


def sheet(images, labels, cols):
    """Images in a grid with a label under each."""
    w, h = images[0].size
    rows = -(-len(images) // cols)
    out = Image.new("L", (cols * w, rows * (h + 18)), 25)
    draw = ImageDraw.Draw(out)
    for i, (im, text) in enumerate(zip(images, labels)):
        x, y = (i % cols) * w, (i // cols) * (h + 18)
        out.paste(im, (x, y))
        draw.text((x + 4, y + h + 3), text, fill=220)
    return out
