"""Small geometry helpers that need no game files."""
import numpy as np


def rigid_align(verts, target, weights=None):
    """`verts` (n, 3) rotated and moved to best match `target` (n, 3) on the same layout (Kabsch, no scaling: head
    size is part of a face). `weights` (n,) lets a stable region, such as the skull and ears, decide the fit."""
    P, Q = np.asarray(verts, dtype=np.float64), np.asarray(target, dtype=np.float64)
    w = np.ones(len(P)) if weights is None else np.asarray(weights, dtype=np.float64)
    w = w / w.sum()
    pc, qc = w @ P, w @ Q
    H = ((P - pc) * w[:, None]).T @ (Q - qc)
    U, _, Vt = np.linalg.svd(H)
    d = np.sign(np.linalg.det(Vt.T @ U.T))
    R = Vt.T @ np.diag([1.0, 1.0, d]) @ U.T
    return (P - pc) @ R.T + qc


def flatten(verts):
    return np.asarray(verts, dtype=np.float64).reshape(-1)


def unflatten(row):
    return np.asarray(row, dtype=np.float64).reshape(-1, 3)


class Surface:
    """A triangle mesh for closest-point queries: for each point, the nearest point on the surface, the triangle it lies
    on, its barycentric weights and the signed distance (positive outside, along the triangle's normal)."""

    def __init__(self, verts, tris, candidates=24):
        from scipy.spatial import cKDTree
        self.V = np.asarray(verts, dtype=np.float64)
        self.T = np.asarray(tris, dtype=np.int64)
        tri = self.V[self.T]
        self._centres = cKDTree(tri.mean(axis=1))
        n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        self.normals = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        self.k = min(candidates, len(self.T))

    def closest(self, points):
        """(closest points (n, 3), triangle index (n,), barycentric (n, 3), signed distance (n,))."""
        from trimesh.triangles import closest_point, points_to_barycentric
        P = np.asarray(points, dtype=np.float64).reshape(-1, 3)
        _, cand = self._centres.query(P, k=self.k)
        cand = cand.reshape(len(P), -1)
        tri = self.V[self.T[cand.reshape(-1)]]
        cp = closest_point(tri, np.repeat(P, cand.shape[1], axis=0)).reshape(len(P), cand.shape[1], 3)
        d = np.linalg.norm(cp - P[:, None, :], axis=2)
        j = d.argmin(axis=1)
        rows = np.arange(len(P))
        face = cand[rows, j]
        best = cp[rows, j]
        bary = points_to_barycentric(self.V[self.T[face]], best)
        sign = np.sign(((P - best) * self.normals[face]).sum(axis=1))
        sign[sign == 0] = 1.0
        return best, face, bary, d[rows, j] * sign

    def at(self, face, bary, verts=None):
        """Points at (triangle, barycentric) on this layout, optionally with other vertex positions `verts`; with the
        normal there, for an offset along it."""
        V = self.V if verts is None else np.asarray(verts, dtype=np.float64)
        tri = V[self.T[face]]
        p = np.einsum("nk,nkd->nd", bary, tri)
        n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        return p, n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def _bary_grid(order):
    """Barycentric sample points covering a triangle: every (i, j, k) / order with i + j + k = order."""
    pts = [(i, j, order - i - j) for i in range(order + 1) for j in range(order + 1 - i)]
    return np.asarray(pts, dtype=np.float64) / order


def lift_clear(points, tris, surface, *, clearance=0.01, reach=0.3, max_lift=0.15, order=4, rounds=8):
    """Lift a skin-tight part (stubble, a shaved head, a hairline, brows) just enough that its triangles clear `surface`.

    A low-poly decal on a rounder, high-poly head keeps its vertices above the skin but its flat triangles cut into it
    (they z-fight in game). Only vertices within `reach` of the skin move, along the skin normal under them, and only
    triangles whose three vertices are that close are tested, at an `order` barycentric grid; the vertex and triangle
    layout stays as it is (head-part TRI morphs need it). No vertex moves more than `max_lift`: where the skin folds
    (the top of an ear) the nearest skin can face the other way, and lifting there would never end.
    Returns (new points, each vertex's lift)."""
    P = np.asarray(points, dtype=np.float64).copy()
    F = np.asarray(tris, dtype=np.int64)
    _, face, bary, sd = surface.closest(P)
    tight = np.abs(sd) < reach
    if not tight.any() or not len(F):
        return P, np.zeros(len(P))
    _, normal = surface.at(face, bary)
    F = F[tight[F].all(axis=1)]
    if not len(F):
        return P, np.zeros(len(P))
    W = _bary_grid(order)
    weight = W / W.max(axis=1, keepdims=True)              # the nearest corner takes the whole deficit
    lift = np.zeros(len(P))
    for _ in range(rounds):
        S = np.einsum("sk,fkd->fsd", W, P[F]).reshape(-1, 3)
        deficit = (clearance - surface.closest(S)[3]).reshape(len(F), len(W))
        if deficit.max() <= 1e-4:
            break
        need = np.zeros(len(P))
        per_corner = np.clip(deficit, 0, None)[:, :, None] * weight[None]          # (faces, samples, 3)
        np.maximum.at(need, F.reshape(-1), per_corner.max(axis=1).reshape(-1))
        need[~tight] = 0.0
        need = np.minimum(need, max_lift - lift)
        if need.max() <= 1e-6:
            break
        P += normal * need[:, None]
        lift += need
    return P, lift


def below_share(points, tris, surface, *, reach=0.3, order=4):
    """Share of sample points on a part's skin-tight triangles that sit below `surface` (0 when none are tight)."""
    P = np.asarray(points, dtype=np.float64)
    F = np.asarray(tris, dtype=np.int64)
    tight = np.abs(surface.closest(P)[3]) < reach
    F = F[tight[F].all(axis=1)] if len(F) else F
    if not len(F):
        return 0.0
    S = np.einsum("sk,fkd->fsd", _bary_grid(order), P[F]).reshape(-1, 3)
    return float((surface.closest(S)[3] < 0).mean())
