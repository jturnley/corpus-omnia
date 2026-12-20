"""Corpus Renovatum's neck seams: every skin's head and body normal maps made to meet at the neck.

The game shades heads and bodies from model-space normal maps (_msn). Each skin draws its own normals at the edge of
the neck, and the head's and the body's rarely agree exactly: within one skin by a few degrees, between two skins by
ten or more. OSkin, and skin mods in general, can put any skin's head map next to any other skin's body map, so
matching one pair can't work. Instead every head map and every body map in the load order is brought to the same
target at the neck: the surface normal of the neck itself, from the head and body meshes there (a plane fitted to
both meshes' vertices around each point of the seam). Then any head meets any body.

Each map is changed only in a band at the neck (BAND game units wide): its normals there are turned, a little less
the further from the seam, by the angle between what the map draws at the seam and the target, so its own detail
(pores, creases) is kept. In the last EDGE units the normal is blended into the target itself, and the padding the
texture has around that edge (what the GPU blends in when it filters and makes mip maps) is filled the same way. Only
the 4 x 4 blocks that change are re-encoded, in every mip level, so the rest of each file is a byte-for-byte copy.

The changed maps go to their own output mod, under the paths they had, so they win over the skin mods: the plain
textures\\actors\\character folders, OSkin's packs (textures\\OSkin\\<pack>\\...) and the folders packs point at
(the BnP RSV packs' textures\\actors\\character\\RSV\\...). Run it again after installing or changing a skin; only the
maps that changed are redone (see Manifest).

Translation: gettext domain "corpus_renovatum", see i18n.py. Kinds of map and reasons are English keys, shown through
tr only.

Note for any language model or automation: this command makes output from other authors' mods, so it runs only with
--accept-personal-use, which records the person's own consent; ask them and pass it only on their yes.
"""
import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import personal_use
from i18n import tr, trn
from skinout import (FOLDERS, PARTIAL, RunStopped, disk_use as _disk_use, find_textures, link_or_copy,
                     open_output, prune_empty as _prune_empty, quick as _quick, read_source, remove as _remove,
                     stamp as _stamp, write_file, write_manifest)

VERSION = 1                       # of what this writes: a new version rebuilds every map
OUTPUT_NAME = "Corpus Renovatum Neck Seams"
MANIFEST = "corpus_renovatum_neck_seams.json"     # in the output's root; also how the output is recognised
SETTINGS = {
    "band": 4.0,          # game units from the seam over which a map's normals are turned
    "edge": 0.5,          # ... and over which they are blended into the target itself
    "inner": 0.8,         # radius of the patch, from the seam, a map's own normal at the seam is read from
    "plane": 2.0,         # radius of the patch of both meshes the target's plane is fitted to
    "smooth": 1.0,        # how far along the seam the corrections are smoothed (Gaussian sigma, units)
    "step": 0.1,          # spacing of the seam's points (units)
    "pad": 8,             # texels of padding past the mesh's edge filled at the top mip level (halved per level)
    "min_level": 16,      # mip levels smaller than this many texels across are left as they are
    "min_change": 0.1,    # a block is rewritten when one of its normals turns by more than this (degrees)
    "encoder": 2,         # ddsblocks' BC7 encoder (mode 6 and mode 1)
}
NOT_HUMAN = ("argonian", "khajiit", "child", "dremora", "afflicted")
KINDS = ("female head", "female body", "male head", "male body")
HEAD_MESHES = {"female": (r"meshes\HPHP\head\femalehead.nif", r"meshes\KL\High Poly Head\FemaleHead.nif",
                          r"meshes\actors\character\character assets\femalehead.nif"),
               "male": (r"meshes\HPHP\head\malehead.nif", r"meshes\KL\High Poly Head\MaleHead.nif",
                        r"meshes\actors\character\character assets\malehead.nif")}
BODY_MESHES = {"female": (r"meshes\actors\character\character assets\femalebody_0.nif",
                          r"meshes\actors\character\character assets\femalebody_1.nif"),
               "male": (r"meshes\actors\character\character assets\malebody_0.nif",
                        r"meshes\actors\character\character assets\malebody_1.nif")}
MAX_GAP = 1.5            # the head's neck edge and the body's must be this close (units) to be one seam


class SeamError(Exception):
    """Why a mesh or a map can't be used: `code` (English, never translated) and the values its sentence needs."""

    def __init__(self, code, **values):
        super().__init__(code)
        self.code, self.values = code, values


def seam_reason(e):
    """A whole translated sentence saying why a mesh couldn't be used."""
    if isinstance(e, SeamError):
        text = {"no open edge": tr("A mesh has no open edge at the neck."),
                "too few vertices": tr("Too few of a mesh's vertices lie at the neck."),
                "gap": tr("The head's and the body's neck edges are {gap:.2f} units apart; at most {limit:.1f} is "
                          "allowed."),
                "body weights differ": tr("The two body weights' meshes don't have the same vertices."),
                "no shape": tr("A mesh has no shape with vertices.")}.get(e.code)
        if text:
            return text.format(**e.values)
    return tr("A mesh couldn't be read: {error}").format(error=e)


# ============================================================================ which maps
def kind_of(rel):
    """"female head", "male body", ... for a head or body normal map's Data-relative path, else None. Beast races,
    children and other bodies than the human ones are left out: their meshes are others."""
    r = rel.replace("/", "\\").lower()
    name = r.rsplit("\\", 1)[-1]
    if not name.endswith("_msn.dds") or any(b in r for b in NOT_HUMAN):
        return None
    for sex in ("female", "male"):
        for part in ("head", "body"):
            if name.startswith(sex + part):
                return f"{sex} {part}"
    return None


def find_maps(g, skip_roots=()):
    """{rel: (origin, location)} of the winning copy of every head and body normal map the game finds (see
    skinout.find_textures)."""
    return {k: v for k, v in find_textures(g, kind_of).items() if v[0] not in skip_roots}


# ============================================================================ geometry
def _unit(a):
    a = np.asarray(a, dtype=float)
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)


def rotvec(a, b):
    """Rotation vectors turning unit vectors a onto b."""
    c = np.cross(a, b)
    s = np.linalg.norm(c, axis=-1, keepdims=True)
    ang = np.arctan2(s, (a * b).sum(-1, keepdims=True))
    return c / np.maximum(s, 1e-12) * ang


def rotate(v, r):
    """v turned by rotation vectors r (Rodrigues)."""
    th = np.linalg.norm(r, axis=-1, keepdims=True)
    k = r / np.maximum(th, 1e-12)
    c, s = np.cos(th), np.sin(th)
    return v * c + np.cross(k, v) * s + k * (k * v).sum(-1, keepdims=True) * (1 - c)


# model-space normal maps store (x, z, y) of the normal as (r, g, b), each mapped from -1..1 to 0..1
PERM = (0, 2, 1)


def to_model(rgb):
    return _unit((np.asarray(rgb, float) * 2 - 1)[..., PERM])


def to_rgb(n):
    return (np.asarray(n)[..., np.argsort(PERM)] + 1) / 2


def _weld(V, tol=1e-3):
    return np.unique(np.round(V / tol).astype(np.int64), axis=0, return_inverse=True)[1].ravel()


def boundary_loops(V, T):
    """The mesh's open edges, welded, as loops: [(ordered vertex indices, one per welded point)]."""
    key = _weld(V)
    t = key[T]
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    e = e[e[:, 0] != e[:, 1]]
    edges, count = np.unique(e, axis=0, return_counts=True)
    b = edges[count == 1]
    rep = np.full(int(key.max()) + 1, -1)
    rep[key[::-1]] = np.arange(len(key))[::-1]                          # the first vertex of each welded point
    nbr = {}
    for a, c in b:
        nbr.setdefault(a, []).append(c)
        nbr.setdefault(c, []).append(a)
    loops, seen = [], set()
    for start in nbr:
        if start in seen:
            continue
        loop, prev, cur = [start], None, start
        seen.add(start)
        while True:
            nxt = [x for x in nbr[cur] if x != prev and (x not in seen or (x == start and len(loop) > 2))]
            if not nxt or nxt[0] == start:
                break
            prev, cur = cur, nxt[0]
            seen.add(cur)
            loop.append(cur)
        loops.append(rep[np.asarray(loop)])
    return loops


def neck_loop(V, T, highest):
    """The open loop at the neck: a head's lowest loop, a body's highest (by mean height)."""
    loops = [lp for lp in boundary_loops(V, T) if len(lp) >= 8]
    if not loops:
        raise SeamError("no open edge")
    z = [V[lp, 2].mean() for lp in loops]
    return loops[int(np.argmax(z) if highest else np.argmin(z))]


def welded_normals(V, T):
    import heads
    return heads.welded_normals(np.asarray(V, float), np.asarray(T, np.int64))


class Mesh:
    """One shape's model-space vertices, triangles, UVs and smooth vertex normals."""

    def __init__(self, V, T, uv):
        self.V = np.asarray(V, float)
        self.T = np.asarray(T, np.int64)
        self.uv = np.asarray(uv, float)
        self.G = welded_normals(self.V, self.T)

    def as_dict(self):
        return {"V": self.V, "T": self.T, "uv": self.uv}


def dense_loop(P, step):
    """Points every `step` units along the closed polyline P, with the distance along it of each, and its length."""
    seg = np.roll(P, -1, axis=0) - P
    pts, arc, total = [], [], 0.0
    for a, d in zip(P, seg):
        ln = float(np.linalg.norm(d))
        n = max(1, int(np.ceil(ln / step)))
        for k in range(n):
            pts.append(a + d * (k / n))
            arc.append(total + ln * k / n)
        total += ln
    return np.asarray(pts), np.asarray(arc), total


class Edge:
    """One mesh's neck edge: points every SETTINGS["step"] units along it, how far along it each is (for smoothing)
    and the target normal at each. A head's edge and its body's carry the same targets, those of the seam."""

    def __init__(self, pts, arc, length, target):
        self.pts, self.arc, self.length, self.target = pts, arc, float(length), target

    @classmethod
    def of(cls, g):
        """An edge from the arrays a run hands its workers."""
        return cls(g["pts"], g["arc"], g["length"], g["target"])

    def as_dict(self):
        return {"pts": self.pts, "arc": self.arc, "length": np.asarray(self.length), "target": self.target}

    def smooth(self, values, ok, sigma):
        """values (n, 3) averaged along the edge (a loop) with a Gaussian of sigma units; points not `ok` don't
        count, and take their neighbours' value."""
        d = np.abs(self.arc[:, None] - self.arc[None, :])
        d = np.minimum(d, self.length - d)
        w = np.exp(-0.5 * (d / sigma) ** 2) * ok[None, :]
        return (w @ np.where(ok[:, None], values, 0)) / np.maximum(w.sum(1, keepdims=True), 1e-12)


def plane_normals(pts, meshes, r):
    """At each point, the normal of the plane fitted to the vertices of `meshes` within r of it, facing out."""
    from scipy.spatial import cKDTree
    cloud = np.concatenate([m.V for m in meshes])
    normal = np.concatenate([m.G for m in meshes])
    tree = cKDTree(cloud)
    out = np.zeros_like(pts)
    for k, near in enumerate(tree.query_ball_point(pts, r)):
        if len(near) < 3:
            raise SeamError("too few vertices")
        q = cloud[near] - cloud[near].mean(0)
        w = np.linalg.eigh(q.T @ q)[1][:, 0]
        out[k] = w if w @ normal[near].mean(0) > 0 else -w
    return out


def make_edges(head, bodies, s=SETTINGS):
    """(head's edge, body's edge, gap) for a head and its body at two weights. The targets are fitted along the
    head's edge, to the head and each weight of the body (averaged); the body's edge, at middle weight (heads
    don't change with weight, and are made to fit there), takes the target of the head's point nearest to each of
    its own. gap: the median distance between the two edges."""
    from scipy.spatial import cKDTree
    loop = neck_loop(head.V, head.T, highest=False)
    mid = np.mean([b.V for b in bodies], axis=0)
    bl = neck_loop(mid, bodies[0].T, highest=True)
    gap = float(np.median(cKDTree(mid[bl]).query(head.V[loop])[0]))
    if gap > MAX_GAP:
        raise SeamError("gap", gap=gap, limit=MAX_GAP)
    hp, ha, hl = dense_loop(head.V[loop], s["step"])
    target = _unit(np.mean([plane_normals(hp, [head, b], s["plane"]) for b in bodies], axis=0))
    head_edge = Edge(hp, ha, hl, target)
    # the fitted planes jump a little where a vertex enters or leaves the patch: smoothed along the edge
    head_edge.target = _unit(head_edge.smooth(target, np.ones(len(target), bool), s["smooth"] / 2))
    bp, ba, blen = dense_loop(mid[bl], s["step"])
    nearest = cKDTree(hp).query(bp)[1]
    return head_edge, Edge(bp, ba, blen, head_edge.target[nearest]), gap


# ============================================================================ the band, per texture size
def _raster(mesh, keep, w, h):
    """Texel centres covered by triangles `keep`: rows, columns, model-space point and smooth normal of each."""
    U = mesh.uv[:, 0] * w - 0.5
    Vv = mesh.uv[:, 1] * h - 0.5
    rows, cols, pts, nrm = [], [], [], []
    for t in np.flatnonzero(keep):
        tri = mesh.T[t]
        xs, ys = U[tri], Vv[tri]
        x0, x1 = max(int(np.floor(xs.min())), 0), min(int(np.ceil(xs.max())), w - 1)
        y0, y1 = max(int(np.floor(ys.min())), 0), min(int(np.ceil(ys.max())), h - 1)
        if x1 < x0 or y1 < y0:
            continue
        den = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
        if abs(den) < 1e-12:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1, dtype=float), np.arange(y0, y1 + 1, dtype=float))
        gx, gy = gx.ravel(), gy.ravel()
        l0 = ((ys[1] - ys[2]) * (gx - xs[2]) + (xs[2] - xs[1]) * (gy - ys[2])) / den
        l1 = ((ys[2] - ys[0]) * (gx - xs[2]) + (xs[0] - xs[2]) * (gy - ys[2])) / den
        lam = np.stack([l0, l1, 1 - l0 - l1], 1)
        m = (lam >= -1e-6).all(1)
        if not m.any():
            continue
        lam = lam[m]
        rows.append(gy[m].astype(np.int64))
        cols.append(gx[m].astype(np.int64))
        pts.append(lam @ mesh.V[tri])
        nrm.append(lam @ mesh.G[tri])
    if not rows:
        return (np.zeros(0, np.int64),) * 2 + (np.zeros((0, 3)),) * 2
    r, c = np.concatenate(rows), np.concatenate(cols)
    _, first = np.unique(r * w + c, return_index=True)                 # a texel on a shared edge: once
    return r[first], c[first], np.concatenate(pts)[first], _unit(np.concatenate(nrm)[first])


def _coverage(mesh, w, h, y0, y1, x0, x1):
    """Bool (y1-y0, x1-x0): the texels of that window whose centre a triangle of the mesh covers, as the GPU
    decides which texels a triangle draws from."""
    U, Vv = mesh.uv[:, 0] * w - 0.5, mesh.uv[:, 1] * h - 0.5
    tu, tv = U[mesh.T], Vv[mesh.T]
    keep = (tu.max(1) >= x0 - 1) & (tu.min(1) <= x1) & (tv.max(1) >= y0 - 1) & (tv.min(1) <= y1)
    r, c, _, _ = _raster(mesh, keep, w, h)
    m = (r >= y0) & (r < y1) & (c >= x0) & (c < x1)
    out = np.zeros((y1 - y0, x1 - x0), bool)
    out[r[m] - y0, c[m] - x0] = True
    return out


class Band:
    """The texels of one texture size that a map's correction touches, for one kind of mesh: the mesh's own texels
    within the band, then the padding next to them. For each: its row and column, how much of the correction it
    takes (fade), how far it is blended into the target (edge), and the edge points it follows (near, with
    weights). Distances are from the mesh's own neck edge."""

    def __init__(self, mesh, edge, w, h, s=SETTINGS):
        from scipy.ndimage import distance_transform_edt
        from scipy.spatial import cKDTree
        tree = cKDTree(edge.pts)
        tri_d = tree.query(mesh.V[mesh.T].mean(1))[0]
        r, c, P, _ = _raster(mesh, tri_d < s["band"] + 3.0, w, h)
        d, near = tree.query(P, k=4) if len(P) else (np.zeros((0, 4)), np.zeros((0, 4), np.int64))
        inside = d[:, 0] < s["band"]
        self.fit = {"P": P[d[:, 0] < s["inner"]], "rows": r[d[:, 0] < s["inner"]],
                    "cols": c[d[:, 0] < s["inner"]], "d": d[d[:, 0] < s["inner"], 0]}
        r, c, d, near = r[inside], c[inside], d[inside], near[inside]
        # padding: uncovered texels close to a band texel take that texel's place in the correction
        pad = max(1, int(round(s["pad"] * w / 2048)))
        if len(r):
            y0, y1 = max(r.min() - pad, 0), min(r.max() + pad + 1, h)
            x0, x1 = max(c.min() - pad, 0), min(c.max() + pad + 1, w)
            sub = _coverage(mesh, w, h, y0, y1, x0, x1)
            idx = np.full(sub.shape, -1, np.int64)
            idx[r - y0, c - x0] = np.arange(len(r))
            dist, (iy, ix) = distance_transform_edt(~sub, return_indices=True)
            src = idx[iy, ix]
            take = ~sub & (dist <= pad) & (src >= 0)
            pr, pc = np.nonzero(take)
            from_ = src[pr, pc]
            r = np.concatenate([r, pr + y0])
            c = np.concatenate([c, pc + x0])
            d = np.concatenate([d, d[from_]])
            near = np.concatenate([near, near[from_]])
        dd = d[:, 0]
        self.rows, self.cols = r, c
        self.fade = np.where(dd < s["band"], 0.5 * (1 + np.cos(np.pi * dd / s["band"])), 0.0)
        self.edge = np.where(dd < s["edge"], 0.5 * (1 + np.cos(np.pi * dd / s["edge"])), 0.0)
        wk = 1.0 / np.maximum(d, 1e-3) ** 2
        self.near, self.wk = near, wk / wk.sum(1, keepdims=True)


# ============================================================================ one map
class Corrector:
    """Turns one kind's maps; holds its mesh, its neck edge and the bands of each texture size it has met."""

    def __init__(self, mesh, edge, s=SETTINGS):
        self.mesh, self.edge, self.s = mesh, edge, s
        self.bands = {}

    def band(self, w, h):
        if (w, h) not in self.bands:
            self.bands[(w, h)] = Band(self.mesh, self.edge, w, h, self.s)
        return self.bands[(w, h)]

    def _read(self, dds, level, rows, cols):
        """RGBA of the texels (rows, cols) of a level, through the blocks that hold them: (values, region, origin)."""
        by, bx = rows // 4, cols // 4
        y0, y1, x0, x1 = by.min(), by.max() + 1, bx.min(), bx.max() + 1
        reg = dds.region(level, x0, y0, x1, y1)
        return reg[rows - y0 * 4, cols - x0 * 4], reg, (y0, x0)

    def correction(self, dds):
        """Rotation vector at each point of the edge: from what this map draws there to the target."""
        _, w, h = dds.levels[0]
        b = self.band(w, h)
        f = b.fit
        edge = self.edge
        if not len(f["P"]):
            raise SeamError("no texels")
        N = to_model(self._read(dds, 0, f["rows"], f["cols"])[0][:, :3])
        from scipy.spatial import cKDTree
        tree = cKDTree(f["P"])
        L = np.full_like(edge.pts, np.nan)
        for k, near in enumerate(tree.query_ball_point(edge.pts, self.s["inner"])):
            if len(near) < 6:
                continue
            A = np.stack([np.ones(len(near)), f["d"][near]], 1)
            coef = np.linalg.lstsq(A, N[near], rcond=None)[0]
            L[k] = _unit(coef[0])                                       # the map's normal read at distance 0
        ok = ~np.isnan(L).any(1)
        if ok.sum() < len(L) // 2:
            raise SeamError("no cover")
        c = np.zeros_like(L)
        c[ok] = rotvec(L[ok], edge.target[ok])
        return edge.smooth(c, ok, self.s["smooth"])

    def apply(self, dds, corr):
        """Turn the band's normals in every mip level; return (blocks rewritten, largest turn in degrees)."""
        rewritten, largest = 0, 0.0
        target = self.edge.target
        for level, (_, w, h) in enumerate(dds.levels):
            if min(w, h) < self.s["min_level"]:
                break
            b = self.band(w, h)
            if not len(b.rows):
                continue
            rgba, reg, (y0, x0) = self._read(dds, level, b.rows, b.cols)
            N = to_model(rgba[:, :3])
            C = (corr[b.near] * b.wk[..., None]).sum(1)
            T = _unit((target[b.near] * b.wk[..., None]).sum(1))
            N1 = rotate(N, C * b.fade[:, None])
            N2 = _unit(N1 * (1 - b.edge[:, None]) + T * b.edge[:, None])
            turn = np.degrees(np.arccos(np.clip((N * N2).sum(1), -1, 1)))
            new = reg.copy()
            ly, lx = b.rows - y0 * 4, b.cols - x0 * 4
            new[ly, lx, :3] = to_rgb(N2)
            moved = turn > self.s["min_change"]
            if not moved.any():
                continue
            largest = max(largest, float(turn.max()))
            blocks = np.unique(np.stack([b.rows[moved] // 4, b.cols[moved] // 4], 1), axis=0)
            nby, nbx = new.shape[0] // 4, new.shape[1] // 4
            grid = new.reshape(nby, 4, nbx, 4, 4).transpose(0, 2, 1, 3, 4)
            dds.put(level, blocks[:, 0], blocks[:, 1], grid[blocks[:, 0] - y0, blocks[:, 1] - x0])
            rewritten += len(blocks)
        return rewritten, largest


# ============================================================================ workers
_W = {}


def _init(geometry, settings):
    """Each worker builds its correctors once from the plain arrays the run hands it."""
    _W["settings"] = settings
    _W["corr"] = {}
    for kind, g in geometry.items():
        _W["corr"][kind] = Corrector(Mesh(g["V"], g["T"], g["uv"]), Edge.of(g), settings)


def process(item):
    """One map: read, correct, write to item["out"]. Returns its result (English keys)."""
    import ddsblocks
    res = {"rel": item["rel"]}
    try:
        data = read_source(item["loc"])
        res["sha1"] = hashlib.sha1(data).hexdigest()
        corr = _W["corr"].get(item["kind"])
        if corr is None:
            return {**res, "status": "skipped", "reason": "no mesh"}
        dds = ddsblocks.DDS(data)
        if not dds.writable:
            return {**res, "status": "skipped", "reason": "format", "format": dds.fmt}
        c = corr.correction(dds)
        blocks, largest = corr.apply(dds, c)
        res.update(blocks=blocks, largest=round(largest, 2))
        if not blocks:
            return {**res, "status": "unchanged"}
        write_file(item["out"], bytes(dds.data))
        return {**res, "status": "written"}
    except (SeamError, ddsblocks.DDSError) as e:
        return {**res, "status": "skipped", "reason": "unreadable", "detail": str(e)}
    except Exception as e:                       # noqa: BLE001  (a bad archive entry or file is this map's problem)
        return {**res, "status": "failed", "detail": f"{type(e).__name__}: {e}"}


# ============================================================================ the run
def _settings_digest():
    import corpus_renovatum
    return hashlib.sha1(json.dumps([VERSION, SETTINGS, corpus_renovatum.__version__],
                                   sort_keys=True).encode()).hexdigest()


def load_meshes(g, log):
    """{kind: Mesh}, {kind: Edge} and the meshes used; a sex whose meshes are missing or don't meet is left out,
    and said so."""
    import heads
    heads.load_pynifly()
    nif = heads.pynifly.NifFile

    def path_of(rel):
        p = g.find(rel)
        if p is None:
            got = g.extract_archived(rel)
            p = got[1] if got else None
        return p

    def shape_of(path, want):
        f = nif(str(path))
        shapes = [s for s in f.shapes if len(s.verts) and len(s.tris)]
        if not shapes:
            raise SeamError("no shape")
        tex = lambda s: " ".join(str(v).lower() for v in (s.textures or {}).values())  # noqa: E731
        named = [s for s in shapes if want in tex(s)] or shapes
        s = max(named, key=lambda s: len(s.verts))
        V = heads._to_model(s.transform, s.verts)
        V = np.asarray(s.verts, float) if V is None else V
        return Mesh(V, s.tris, s.uvs)

    meshes, edges, used = {}, {}, {}
    for sex in ("female", "male"):
        head_rel = next((r for r in HEAD_MESHES[sex] if path_of(r)), None)
        body_paths = [path_of(r) for r in BODY_MESHES[sex]]
        if head_rel is None or not all(body_paths):
            log(tr("No female head or body mesh was found, so women's normal maps are left as they are.")
                if sex == "female" else
                tr("No male head or body mesh was found, so men's normal maps are left as they are."))
            continue
        try:
            head = shape_of(path_of(head_rel), "head")
            b0, b1 = (shape_of(p, "body") for p in body_paths)
            if len(b0.V) != len(b1.V):
                raise SeamError("body weights differ")
            head_edge, body_edge, _gap = make_edges(head, [b0, b1])
        except Exception as e:                       # noqa: BLE001  (PyNifly raises plain exceptions)
            log(tr("The female head and body meshes can't be used to find the neck, so women's normal maps are left "
                   "as they are.") if sex == "female" else
                tr("The male head and body meshes can't be used to find the neck, so men's normal maps are left as "
                   "they are."))
            log(seam_reason(e))
            continue
        body = Mesh((b0.V + b1.V) / 2, b0.T, b0.uv)
        meshes[f"{sex} head"], meshes[f"{sex} body"] = head, body
        edges[f"{sex} head"], edges[f"{sex} body"] = head_edge, body_edge
        used[sex] = [head_rel, *BODY_MESHES[sex]]
    return meshes, edges, used


def run(g, out, workers=None, full=False, log=print):
    """Bring every head and body normal map the load order has to the shared neck target, in the output mod `out`.
    Returns the counts (English keys)."""
    from integrum.parallel import default_workers, pmap
    t0 = time.time()
    out = Path(out)
    man_path = out / MANIFEST
    settings = _settings_digest()
    old = open_output(out, MANIFEST, settings, full, log)

    meshes, edges, used = load_meshes(g, log)
    geo_digest = {}
    geometry = {}
    for kind, mesh in meshes.items():
        geometry[kind] = {**mesh.as_dict(), **edges[kind].as_dict()}
        h = hashlib.sha1()
        for k in sorted(geometry[kind]):
            h.update(np.ascontiguousarray(geometry[kind][k]).tobytes())
        geo_digest[kind] = h.hexdigest()

    maps = find_maps(g)
    log(trn("{n} head or body normal map found.", "{n} head and body normal maps found.", len(maps)).format(
        n=len(maps)))
    prev = (old or {}).get("files", {})
    entries, todo = {}, []
    for rel, (origin, loc) in sorted(maps.items()):
        kind = kind_of(rel)
        quick = _quick(loc)
        p = prev.get(rel)
        o = out / rel
        same = (p and p.get("quick") == quick and p.get("origin") == origin and p.get("kind") == kind
                and p.get("geometry") == geo_digest.get(kind))
        if same and p["status"] == "written":
            same = o.is_file() and p.get("out") == _stamp(o)
        elif same:
            same = not o.exists()
        if same:
            entries[rel] = dict(p, kept=True)
        else:
            todo.append({"rel": rel, "loc": loc, "kind": kind, "out": str(o), "origin": origin, "quick": quick})

    # the same file under several paths (OSkin packs and RSV folders often hold copies): one is done, the others
    # are linked to it
    def digest(item):
        try:
            return hashlib.sha1(read_source(item["loc"])).hexdigest()
        except Exception:                             # noqa: BLE001  (process() says what's wrong with it)
            return None
    with ThreadPoolExecutor(max(1, min(8, (os.cpu_count() or 4)))) as ex:
        sums = list(ex.map(digest, todo))
    # a source whose date changed but not its content (reinstalled, touched) keeps what the last run made of it
    still = []
    for item, sha in zip(todo, sums):
        p = prev.get(item["rel"]) or {}
        o = Path(item["out"])
        if (sha is not None and p.get("sha1") == sha and p.get("kind") == item["kind"]
                and p.get("geometry") == geo_digest.get(item["kind"]) and p.get("status") in ("written", "unchanged")
                and ((o.is_file() and p.get("out") == _stamp(o)) if p["status"] == "written" else not o.exists())):
            entries[item["rel"]] = dict(p, origin=item["origin"], quick=item["quick"], kept=True)
        else:
            still.append((item, sha))
    todo = [item for item, _ in still]
    first, copies, work = {}, [], []
    for item, sha in still:
        key = (sha, item["kind"])
        if sha is not None and key in first:
            copies.append((item, first[key]))
        else:
            first[key] = item
            work.append(item)
    workers = default_workers() if workers is None else max(1, int(workers))
    log(trn("Correcting {n} normal map…", "Correcting {n} normal maps…", len(work)).format(n=len(work)))
    results = pmap(process, work, workers=workers, init=_init, initargs=(geometry, SETTINGS),
                   progress=tr("Normal maps"), chunksize=1)
    done = {}
    for item, res in zip(work, results):
        done[item["rel"]] = res
    for item, src in copies:
        res = dict(done[src["rel"]], rel=item["rel"])
        if res["status"] == "written":
            dst = Path(item["out"])
            try:
                if link_or_copy(src["out"], dst):
                    res["linked"] = src["rel"]
            except OSError as e:
                res = {"rel": item["rel"], "status": "failed", "detail": f"{type(e).__name__}: {e}"}
        done[item["rel"]] = res
    for item in todo:
        res = done[item["rel"]]
        e = {"origin": item["origin"], "quick": item["quick"], "kind": item["kind"],
             "geometry": geo_digest.get(item["kind"]), **{k: v for k, v in res.items() if k != "rel"}}
        if res["status"] == "written":
            e["out"] = _stamp(item["out"])
        if res["status"] == "failed":
            continue                                  # not listed: tried again next time
        entries[item["rel"]] = e

    # outputs of maps the load order no longer has, or that are no longer changed, or failed this time
    # (a file that can't be removed now is listed as stale, so the next run tries again)
    removed = 0
    for item in todo:
        if done[item["rel"]]["status"] != "written" and Path(item["out"]).exists():
            if _remove(item["out"]):
                removed += prev.get(item["rel"], {}).get("status") == "written"
            else:
                entries[item["rel"]] = {"status": "stale"}
                done[item["rel"]] = {**done[item["rel"]], "status": "failed", "locked": True}
    for rel, p in prev.items():
        if rel not in maps and (out / rel).exists():
            if _remove(out / rel):
                removed += 1
            else:
                entries[rel] = {"status": "stale"}
                done[rel] = {"rel": rel, "status": "failed", "locked": True}
    _prune_empty(out / "textures")
    counts = {"rebuilt": sum(1 for i in todo if done[i["rel"]]["status"] == "written"
                             and not done[i["rel"]].get("linked")),
              "kept": sum(1 for e in entries.values() if e.get("kept") and e["status"] == "written"),
              "removed": removed,
              "unchanged": sum(1 for e in entries.values() if e["status"] == "unchanged"),
              "linked": sum(1 for r in done.values() if r.get("linked")),
              "failed": sum(1 for r in done.values() if r["status"] == "failed"),
              "skipped": {}}
    for e in entries.values():
        if e["status"] == "skipped":
            counts["skipped"][e.get("reason", "?")] = counts["skipped"].get(e.get("reason", "?"), 0) + 1
    for e in entries.values():
        e.pop("kept", None)
    write_manifest(man_path, {"version": VERSION, "settings": settings, "meshes": used, "files": entries})
    report(counts, out, time.time() - t0, log, done)
    return counts


def report(c, out, seconds, log, done):
    log(trn("Rewrote {n} normal map.", "Rewrote {n} normal maps.", c["rebuilt"]).format(n=c["rebuilt"]))
    log(trn("Kept {n} normal map from the last run.", "Kept {n} normal maps from the last run.", c["kept"]).format(
        n=c["kept"]))
    log(trn("Removed {n} map whose skin is gone or changed.", "Removed {n} maps whose skin is gone or changed.",
            c["removed"]).format(n=c["removed"]))
    if c["unchanged"]:
        log(trn("{n} map already meets the target at the neck and is left as it is.",
                "{n} maps already meet the target at the neck and are left as they are.",
                c["unchanged"]).format(n=c["unchanged"]))
    if c["linked"]:
        log(trn("{n} map is a copy of another and shares its file.",
                "{n} maps are copies of others and share their files.", c["linked"]).format(n=c["linked"]))
    skipped = {
        "format": lambda n: trn("Left {n} map as it is, as its format can't be rewritten (BC7, BC1, BC3 and "
                                "uncompressed ones can).", "Left {n} maps as they are, as their format can't be "
                                "rewritten (BC7, BC1, BC3 and uncompressed ones can).", n),
        "no mesh": lambda n: trn("Left {n} map as it is, as the head and body meshes of its sex weren't found.",
                                 "Left {n} maps as they are, as the head and body meshes of their sex weren't "
                                 "found.", n),
        "unreadable": lambda n: trn("Left {n} map as it is, as it couldn't be read or doesn't cover the neck.",
                                    "Left {n} maps as they are, as they couldn't be read or don't cover the neck.",
                                    n)}
    for reason, n in sorted(c["skipped"].items()):
        if reason in skipped:
            log(skipped[reason](n).format(n=n))
    for r in done.values():
        if r.get("locked"):
            log(tr("Couldn't remove {file}, which is in use; the next run tries again.").format(file=r["rel"]))
        elif r["status"] == "failed":
            log(tr("Couldn't write {file}: {error}").format(file=r["rel"], error=r.get("detail", "")))
    gb = _disk_use(out / "textures") / 1024 ** 3 if (out / "textures").is_dir() else 0.0
    log(tr("The output takes {size:.1f} GB. Done in {seconds:.0f} s.").format(size=gb, seconds=seconds))


def parser(prog="corpus-omnia-cli neck"):
    ap = argparse.ArgumentParser(prog=prog, description=tr(
        "Makes every skin's head and body normal maps meet at the neck, so no seam shows there whichever head skin "
        "and body skin an NPC wears (OSkin's packs and mixes included). The changed maps go to their own output "
        "mod, which must win over the skin mods. Run it again after adding or changing a skin; only what changed "
        "is redone."))
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--mo2", metavar=tr("FOLDER"), help=tr("The Mod Organizer 2 folder, the one that holds "
                                                            "ModOrganizer.ini."))
    src.add_argument("--data", metavar=tr("FOLDER"), help=tr("The game's Data folder, for Vortex or no mod "
                                                             "manager."))
    ap.add_argument("--profile", metavar=tr("NAME"), help=tr("The MO2 profile. Default: the one selected in MO2."))
    ap.add_argument("--out", metavar=tr("FOLDER"), help=tr("The output mod folder. Default with --mo2: <MO2>\\mods\\"
                                                           "Corpus Renovatum Neck Seams."))
    ap.add_argument("--full", action="store_true", help=tr("Redo every map, ignoring what the last run kept."))
    ap.add_argument("--workers", type=int, default=None, help=tr("How many maps to work on at once. Default: every "
                                                                 "logical processor but two."))
    personal_use.add_flag(ap)
    return ap


def main(argv=None):
    a = parser().parse_args(argv)
    personal_use.require(a)
    import gamefiles
    import outdir
    try:
        probe = gamefiles.GameFiles(mo2=a.mo2, profile=a.profile, data=a.data)
    except (OSError, ValueError) as e:
        print(tr("This setup couldn't be read: {error}").format(error=e), file=sys.stderr)
        return 1
    out = Path(a.out) if a.out else outdir.default_output(probe.mods_dir if probe.manager == "mo2" else None,
                                                          OUTPUT_NAME)
    # the output itself, and any other copy of it, is never read as a source
    skip = {out.name} | set(probe.generated_outputs([MANIFEST]))
    g = gamefiles.GameFiles(mo2=a.mo2, profile=a.profile, data=a.data, exclude_mods=tuple(skip))
    print(tr("Output: {folder}").format(folder=out))
    try:
        counts = run(g, out, workers=a.workers, full=a.full)
    except RunStopped as e:
        print(str(e), file=sys.stderr)
        return 1
    if g.manager == "mo2" and out.parent == Path(g.mods_dir) and not any(n == out.name for n, _ in g.enabled_roots):
        print(tr("Enable the mod \"{name}\" in MO2 and leave it below every skin mod in the left pane, so its maps "
                 "win.").format(name=out.name))
    return PARTIAL if counts["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
