"""Head mesh operations: match topology, add HP_Head SMP skinning, retrofit HPH+.

Needs PyNifly (https://github.com/BadDogSkyrim/PyNifly); call load_pynifly() first."""
import ctypes
import glob
import os
import sys

import numpy as np
from scipy.spatial import cKDTree

SMP_NAME = "HDT Skinned Mesh Physics Object"
XML_REL = r"SKSE\Plugins\hdtSkinnedMeshConfigs\HP_Head SMP\HP_Head.xml"
PREDATOR_REF_REL = r"CalienteTools\BodySlide\ShapeData\[Predator] High Poly Head (SMP)\femaleHead.nif"
HPHP_NIF_REL = r"meshes\HPHP\head\femalehead.nif"
VANILLA_NIF_REL = r"meshes\actors\character\character assets\femalehead.nif"
# UBE 2.0's head as [Predator] ships it (over UBE's own): the lip, cheek, nose and throat bones authored on UBE's mesh,
# and a config of its own for them
UBE_REF_REL = r"meshes\!UBE\Head\FemaleHead_tangent.nif"
UBE_XML_REL = r"SKSE\Plugins\hdtSkinnedMeshConfigs\UBE_Head_SMP\UBE_Head_SMP.xml"
UBE_SHAPE = "00UBE_FemaleHead"         # the head shape UBE_Head_SMP.xml configures
UBE_MOUTH_REL = r"meshes\!UBE\Mouth\MouthHumanF_tangent.nif"
UBE_MOUTH_SHAPE = "00UBE_FemaleMouth"   # UBE's mouth head part
HPHP_TRIS_REL = {"tri": r"meshes\HPHP\head\femalehead.tri",
                 "chargen": r"meshes\HPHP\head\femaleheadchargen.tri",
                 "race": r"meshes\HPHP\head\femaleheadraces.tri"}
MAX_BONES_PER_VERT = 4
HIDDEN = 0x1          # NiAVObject flag: not drawn

pynifly = nifly = _pynifly_dir = None


def load_pynifly(path=None):
    """Import PyNifly from `path` (the io_scene_nifly folder) or a Blender install."""
    global pynifly, nifly, _pynifly_dir
    if pynifly:
        return _pynifly_dir
    cands = [path] if path else []
    # the copy bundled with the tool (third_party/pynifly, GPLv3), then Blender's add-on
    here = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    cands.append(os.path.join(here, "third_party", "pynifly"))
    appdata = os.environ.get("APPDATA", "")
    cands += sorted(glob.glob(os.path.join(appdata, r"Blender Foundation\Blender\*\scripts\addons\io_scene_nifly")), reverse=True)
    cands += sorted(glob.glob(os.path.join(appdata, r"Blender Foundation\Blender\*\extensions\*\io_scene_nifly")), reverse=True)
    for c in cands:
        if c and os.path.isfile(os.path.join(c, "NiflyDLL.dll")):
            sys.path.insert(0, c)
            from pyn import pynifly as p
            from pyn.niflydll import nifly as n
            pynifly, nifly, _pynifly_dir = p, n, c
            return c
    raise FileNotFoundError("PyNifly wasn't found. Install it as a Blender add-on, or extract its release zip "
                            "and set the PyNifly folder option to the io_scene_nifly folder inside.")


def _canon_tris(tris):
    return frozenset(tuple(sorted(t)) for t in tris)


# ---------------------------------------------------------------- references

class Topology:
    """A head mesh layout that FaceGen heads can be matched against, plus the SMP
    skinning to give such a head."""

    def __init__(self, name, verts, tris, uvs, weights=None, s2b=None, nodes=None, smp_string=None):
        self.name = name
        self.verts = np.asarray(verts, dtype=float)
        self.tris = tris
        self.tri_set = _canon_tris(tris)
        self.uvs = np.asarray(uvs, dtype=float) if uvs is not None else None
        self.weights, self.s2b, self.nodes, self.smp_string = weights, s2b, nodes, smp_string
        self.bones = list(weights) if weights else []

    def matches(self, shape):
        """None if the shape has this topology, else a reason. UV differences are allowed
        (UV-stretch-fix heads keep the vertex order); the caller can report them."""
        if len(shape.verts) != len(self.verts):
            return f"{len(shape.verts)} verts, not {len(self.verts)}"
        if _canon_tris(shape.tris) != self.tri_set:
            return "triangle set differs"
        return None

    def uv_diff(self, shape):
        if self.uvs is None:          # a layout read from a .tri base, whose UVs are indexed per face
            return 0.0
        return float(np.abs(np.asarray(shape.uvs) - self.uvs).sum(axis=1).max())


def load_predator(path, xml_rel=XML_REL, name="HPH"):
    """The [Predator] SMP head: HPH topology with SMP helper bones and weights (or, as `name` "UBE", UBE's head and
    its config)."""
    nif = pynifly.NifFile(str(path))
    s = nif.shapes[0]
    weights = s.bone_weights
    s2b = {b: s.get_shape_skin_to_bone(b) for b in weights}
    ed = nif.rootNode.get_extra_data(blockname="NiStringExtraData", name=SMP_NAME)
    nodes = [(n.name, n.parent.name, n.transform)
             for nid, n in sorted(nif.node_ids.items()) if nid and type(n) is pynifly.NiNode]
    return Topology(name, s.verts, s.tris, s.uvs, weights, s2b, nodes, ed.string_data if ed else xml_rel)


# ---------------------------------------------------------------- geometry

def closest_on_mesh(points, verts, tris, k=24, side=None, tie=1e-5):
    """(triangle index, barycentric weights, distance) of the closest surface point.

    `side`, one point per query point, breaks ties between triangles that are equally
    close: the one closest to the side point wins. Without it, a point on a seam where two
    surfaces touch (the closed lips of a head) lands on either surface at random."""
    cen = verts[tris].mean(axis=1)
    _, cand = cKDTree(cen).query(points, k=k)
    a, b, c = (verts[tris[cand][..., i]] for i in range(3))
    p = points[:, None, :]
    bary = _closest_bary(p, a, b, c)
    q = bary[..., 0:1] * a + bary[..., 1:2] * b + bary[..., 2:3] * c
    d = np.linalg.norm(q - p, axis=2)
    if side is not None:
        s = side[:, None, :]
        sb = _closest_bary(s, a, b, c)
        ds = np.linalg.norm(sb[..., 0:1] * a + sb[..., 1:2] * b + sb[..., 2:3] * c - s, axis=2)
        near = d <= d.min(axis=1, keepdims=True) + tie
        best = np.where(near, ds, np.inf).argmin(axis=1)
    else:
        best = d.argmin(axis=1)
    rows = np.arange(len(points))
    return cand[rows, best], bary[rows, best], d[rows, best]


def side_points(verts, tris, frac=0.25):
    """Each vertex moved a little way into its own triangles: a point that is unambiguously
    on the vertex's side of a seam, for closest_on_mesh's tie-break."""
    cen = verts[tris].mean(axis=1)
    acc = np.zeros_like(verts)
    cnt = np.zeros(len(verts))
    for i in range(3):
        np.add.at(acc, tris[:, i], cen)
        np.add.at(cnt, tris[:, i], 1)
    has = cnt > 0
    out = verts.copy()
    out[has] += frac * (acc[has] / cnt[has, None] - verts[has])
    return out


def _closest_bary(p, a, b, c):
    """Closest point on triangle abc to p as barycentrics (Ericson, RTCD 5.1.5), vectorised."""
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = (ab * ap).sum(-1), (ac * ap).sum(-1)
    bp = p - b
    d3, d4 = (ab * bp).sum(-1), (ac * bp).sum(-1)
    cp = p - c
    d5, d6 = (ab * cp).sum(-1), (ac * cp).sum(-1)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    out = np.empty(d1.shape + (3,))
    eps = 1e-12
    den = va + vb + vc
    den = np.where(np.abs(den) < eps, eps, den)
    v, w = vb / den, vc / den
    out[..., 0], out[..., 1], out[..., 2] = 1 - v - w, v, w

    def put(mask, u0, u1, u2):
        out[mask, 0], out[mask, 1], out[mask, 2] = u0[mask], u1[mask], u2[mask]

    z, o = np.zeros_like(d1), np.ones_like(d1)
    t = np.clip(d1 / np.where(np.abs(d1 - d3) < eps, eps, d1 - d3), 0, 1)
    put((vc <= 0) & (d1 >= 0) & (d3 <= 0), 1 - t, t, z)
    t = np.clip(d2 / np.where(np.abs(d2 - d6) < eps, eps, d2 - d6), 0, 1)
    put((vb <= 0) & (d2 >= 0) & (d6 <= 0), 1 - t, z, t)
    e1, e2 = d4 - d3, d5 - d6
    t = np.clip(e1 / np.where(np.abs(e1 + e2) < eps, eps, e1 + e2), 0, 1)
    put((va <= 0) & (e1 >= 0) & (e2 >= 0), z, 1 - t, t)
    put((d1 <= 0) & (d2 <= 0), o, z, z)                  # vertex regions win
    put((d3 >= 0) & (d4 <= d3), z, o, z)
    put((d6 >= 0) & (d5 <= d6), z, z, o)
    return out


def welded_normals(verts, tris):
    """Area-weighted vertex normals, averaged across verts sharing a position (UV seams)."""
    fn = np.cross(verts[tris[:, 1]] - verts[tris[:, 0]], verts[tris[:, 2]] - verts[tris[:, 0]])
    _, weld = np.unique(np.round(verts, 4), axis=0, return_inverse=True)
    weld = weld.ravel()
    acc = np.zeros((weld.max() + 1, 3))
    for i in range(3):
        np.add.at(acc, weld[tris[:, i]], fn)
    n = acc[weld]
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


# HPH+ around the eyes, where its UVs are put back on HPH's (eye_uv_weights): each eye's zone in model space (|x| and
# z centre, half-sizes), over which the correction fades out beyond it, how close to HPH's surface a vertex must be,
# and the largest UV difference corrected (from there up it is another UV island, such as a seam copy).
EYE_UV_ZONE = ((2.6, 123.6), (2.0, 1.1))
EYE_UV_FADE = 1.0
EYE_UV_ON_SURFACE = 0.01
EYE_UV_MAX_FIX = 0.01


def _uv_area(uvs, tris):
    """Signed UV area of each triangle (times two)."""
    a, b, c = uvs[tris[:, 0]], uvs[tris[:, 1]], uvs[tris[:, 2]]
    return (b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]


def eye_uv_weights(verts, uvs, ref_uvs, dist):
    """How much of the way to HPH's UV (`ref_uvs`, at the HPH point each vertex lies on, `dist` away) each vertex
    goes: (n,) in 0..1.

    HPH+ keeps HPH's eyes and UVs, except around its left eye, whose UVs are shifted by up to 0.009 (about 35 pixels
    on a 4K texture) while the shape is HPH's; its right eye matches HPH's to 0.003. Skin textures and FaceGen tints
    are painted for HPH's UVs, so the left tear duct's shading landed beside it. The shift fades out gradually
    around the eye, so the correction is full in each eye's zone and fades to nothing over EYE_UV_FADE beyond it
    (no step in the UVs). Only vertices on HPH's surface and a little off are corrected."""
    v = np.asarray(verts, dtype=float)
    (cx, cz), (hx, hz) = EYE_UV_ZONE
    dx = np.maximum(np.abs(np.abs(v[:, 0]) - cx) - hx, 0.0)
    dz = np.maximum(np.abs(v[:, 2] - cz) - hz, 0.0)
    w = np.clip(1.0 - np.hypot(dx, dz) / EYE_UV_FADE, 0.0, 1.0) * (v[:, 1] > 4.0)
    d = np.linalg.norm(np.asarray(uvs, dtype=float) - np.asarray(ref_uvs, dtype=float), axis=1)
    return w * ((np.asarray(dist) < EYE_UV_ON_SURFACE) & (d < EYE_UV_MAX_FIX))


class HPHPlus:
    """High Poly Head+ fitted to the HPH layout: each HPH+ vertex follows the closest
    point on the HPH surface, for both the NPC's sculpt and the SMP weights.

    `uvs` are HPH+'s UVs with the eyes put back on HPH's layout (eye_uv_weights; `uv_fixed` counts the verts
    that moved);
    `authored_uvs` are HPH+'s own."""

    def __init__(self, hphp_nif, hph: Topology):
        self._nif = pynifly.NifFile(str(hphp_nif))
        s = self.frame = self._nif.shapes[0]           # HPH+'s model-space frame (transform, global-to-skin)
        self.native_s2b = {b: s.get_shape_skin_to_bone(b) for b in s.bone_names}
        self.hph = hph
        self.P = np.asarray(s.verts, dtype=float)
        self.tris, self.uvs = s.tris, s.uvs
        self.partitions, self.partition_tris = s.partitions, s.partition_tris
        self.native_w = s.bone_weights
        self.N = np.asarray(s.normals, dtype=float) if s.normals else None
        self.base_normals = welded_normals(self.P, np.asarray(self.tris))
        T = np.asarray(hph.tris)
        # The lips meet along a seam of coincident verts (upper lip / bottom lip copies), so
        # tie-break by side, or lip-edge verts take the other lip's sculpt and weights.
        tri, self.bary, self.dist = closest_on_mesh(self.P, hph.verts, T,
                                                    side=side_points(self.P, np.asarray(self.tris)))
        self.corner = T[tri]
        self.authored_uvs = np.asarray(s.uvs, dtype=float)
        self.uv_fixed = 0
        if hph.uvs is not None:
            ref = (np.asarray(hph.uvs, dtype=float)[self.corner] * self.bary[..., None]).sum(axis=1)
            w = eye_uv_weights(self.P, self.authored_uvs, ref, self.dist)
            T3 = np.asarray(self.tris)
            a0 = _uv_area(self.authored_uvs, T3)
            for _ in range(30):
                u = self.authored_uvs + w[:, None] * (ref - self.authored_uvs)
                # deep in the eye pocket HPH+ splits HPH's coarse triangles into slivers, and the exact UVs can turn
                # one over; there the correction backs off (nobody sees it behind the eyeball)
                turned = (np.abs(a0) > 1e-12) & (np.sign(_uv_area(u, T3)) != np.sign(a0))
                if not turned.any():
                    break
                w[np.unique(T3[turned])] *= 0.5
            moved = np.linalg.norm(u - self.authored_uvs, axis=1) > 5e-4
            if moved.any():
                self.uvs, self.uv_fixed = [tuple(x) for x in u], int(moved.sum())
        # SMP weights interpolated from the HPH reference; where no helper bone reaches,
        # keep HPH+'s own Head/Spine2 weights.
        bones = hph.bones
        W = np.zeros((len(hph.verts), len(bones)))
        for j, b in enumerate(bones):
            for v, wt in hph.weights[b]:
                W[v, j] = wt
        Wn = (W[self.corner] * self.bary[..., None]).sum(axis=1)
        smp_cols = [j for j, b in enumerate(bones) if b not in self.native_w]
        native = Wn[:, smp_cols].sum(axis=1) < 1e-3
        nat = np.zeros_like(Wn)
        for b, vw in self.native_w.items():
            for v, wt in vw:
                nat[v, bones.index(b)] = wt
        Wn[native] = nat[native]
        order = np.argsort(-Wn, axis=1)
        Wn[np.arange(len(Wn))[:, None], order[:, MAX_BONES_PER_VERT:]] = 0
        Wn /= Wn.sum(axis=1, keepdims=True)
        self.smp_weights = {b: [(int(v), float(Wn[v, j])) for v in np.nonzero(Wn[:, j] > 1e-4)[0]]
                            for j, b in enumerate(bones)}
        self.topology = Topology("HPH+", self.P, self.tris, self.uvs, self.smp_weights, hph.s2b,
                                 hph.nodes, hph.smp_string)
        # as a destination head (convert_to_hphp): HPH+ takes [Predator]'s HPH nodes and config, keeps the FaceGen
        # head's own frame, textures and name, and leaves the mouth alone
        self.name = "HPH+"
        self.smp_nodes, self.smp_s2b, self.smp_string = hph.nodes, hph.s2b, hph.smp_string
        self.own_frame, self.textures, self.head_name, self.mouth = False, {}, None, None

    def sculpt(self, head_verts, base_verts):
        """HPH+ vertex positions carrying the NPC's sculpt (offsets from its HPH base)."""
        return self.P + self.transfer(np.asarray(head_verts, dtype=float) - np.asarray(base_verts, dtype=float))

    def transfer(self, deltas):
        """Per-vertex offsets on HPH (a sculpt, or a TRI morph) carried over to HPH+."""
        D = np.asarray(deltas, dtype=float)
        return (D[self.corner] * self.bary[..., None]).sum(axis=1)

    def normals(self, verts):
        """HPH+'s authored normals, bent by how much the sculpt changed the surface."""
        base = self.N if self.N is not None else self.base_normals
        n = base + welded_normals(verts, np.asarray(self.tris)) - self.base_normals
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


BODY_BONES = {"NPC Head [Head]", "NPC Spine2 [Spn2]", "NPC Neck [Neck]", "NPC L Clavicle [LClv]",
              "NPC R Clavicle [RClv]"}     # a head's skin bones that aren't physics helpers


class EarCarry:
    """Offsets on one head carried to the ears of UBE's (or back) as one smooth movement. Following the closest point
    tears UBE's ears open when they are pulled into a point (elves, orcs): its ear is modelled differently, so
    neighbouring vertices land on the front, the back or the skull behind, which move up to 2 units apart. Here each
    ear vertex takes a weighted affine fit of how the other head moves around it (moving least squares), which has no
    jumps and still follows the ear's surface as closely. Blended in over BLEND, from nothing on the cheeks."""

    BLEND = (4.6, 5.4)         # |x| in game units: the heads are 5 half wide in front of the ears, the ears 5.3-6.9
    RADIUS, RIDGE, POINTS = 0.7, 0.05, 220

    def __init__(self, src, dst):
        from scipy.spatial import cKDTree
        src, dst = np.asarray(src, dtype=float), np.asarray(dst, dtype=float)
        s = np.clip((np.abs(dst[:, 0]) - self.BLEND[0]) / (self.BLEND[1] - self.BLEND[0]), 0, 1)
        s = s * s * (3 - 2 * s)
        self.idx = np.flatnonzero(s > 0)
        self.blend = s[self.idx, None]
        self.near = np.zeros((len(self.idx), 1), dtype=int)
        self.w = np.zeros((len(self.idx), 1))
        if not len(self.idx):
            return
        _, first = np.unique(np.round(src, 4), axis=0, return_index=True)     # a seam's double vertices count once
        k = min(self.POINTS, len(first))
        d, near = cKDTree(src[first]).query(dst[self.idx], k=[*range(1, k + 1)])
        self.near = first[near]
        w = np.exp(-d ** 2 / (2 * np.maximum(self.RADIUS, d[:, :1]) ** 2))
        B = np.concatenate([np.ones((*w.shape, 1)), src[self.near] - dst[self.idx, None]], axis=2)
        Bw = np.swapaxes(B * w[..., None], 1, 2)
        A = Bw @ B
        A[:, [1, 2, 3], [1, 2, 3]] += self.RIDGE * w.sum(axis=1)[:, None]
        e = np.zeros((len(A), 4, 1))
        e[:, 0] = 1
        self.w = (np.swapaxes(np.linalg.solve(A, e), 1, 2) @ Bw)[:, 0]

    def apply(self, deltas, carried):
        """`carried` (`deltas`, by the closest point), with the ears' offsets replaced."""
        D = np.asarray(deltas, dtype=float)
        out = np.array(carried, dtype=float)
        ear = np.einsum("ij,ijk->ik", self.w, D[self.near])
        out[self.idx] += self.blend * (ear - out[self.idx])
        return out


class UBEHead:
    """UBE 2.0's head as the destination of a conversion, in place of HPH+ (convert_to_hphp): each UBE vertex follows
    the closest point on the HPH surface for the NPC's sculpt, as HPH+'s do (UBE lies within 0.1 units of HPH at the
    eyes and lips). Unlike HPH+ it keeps its own UVs, skin textures and skinning (its neck runs into the clavicles,
    made for UBE's body), its neck edge stays where UBE's body meets it, and the NPC's mouth is replaced by UBE's.

    `ube_nif`: UBE's head mesh as it wins in the load order. [Predator]'s copy carries the lip, cheek, nose and throat
    bones it simulates (`has_smp`); without physics those bones' weights are folded into the head bone, which they
    hang from. `mouth_nif`: UBE's mouth mesh. The FaceGen tint (slot 6) stays the NPC's."""

    name = "UBE"
    own_frame = True
    NECK_BLEND = 2.0       # the sculpt fades out over this distance up from UBE's neck edge

    def __init__(self, ube_nif, hph: Topology, mouth_nif=None, smp_string=UBE_XML_REL):
        self._nif = pynifly.NifFile(str(ube_nif))
        s = self.frame = self._nif.shapes[0]
        self.hph = hph
        self.P = np.asarray(s.verts, dtype=float)
        self.tris, self.uvs = s.tris, s.uvs
        self.partitions, self.partition_tris = s.partitions, s.partition_tris
        self.N = np.asarray(s.normals, dtype=float) if s.normals else None
        self.base_normals = welded_normals(self.P, np.asarray(self.tris))
        T = np.asarray(hph.tris)
        tri, self.bary, self.dist = closest_on_mesh(self.P, hph.verts, T,
                                                    side=side_points(self.P, np.asarray(self.tris)))
        self.corner = T[tri]
        self.ears = EarCarry(hph.verts, self.P)
        w = s.bone_weights
        self.smp_s2b = {b: s.get_shape_skin_to_bone(b) for b in w}
        helpers = [b for b in w if b not in BODY_BONES]
        self.has_smp = bool(helpers)
        native = {b: dict(vw) for b, vw in w.items() if b not in helpers}
        head = native.setdefault(HEAD_BONE, {})
        for b in helpers:
            for v, wt in w[b]:
                head[v] = head.get(v, 0.0) + wt
        self.native_w = {b: sorted(d.items()) for b, d in native.items()}
        self.native_s2b = {b: self.smp_s2b[b] for b in native}
        self.smp_weights = w if self.has_smp else None
        self.smp_nodes = [(n.name, n.parent.name, n.transform) for nid, n in sorted(self._nif.node_ids.items())
                          if nid and type(n) is pynifly.NiNode]
        ed = self._nif.rootNode.get_extra_data(blockname="NiStringExtraData", name=SMP_NAME)
        self.smp_string = ed.string_data if ed and ed.string_data else smp_string
        self.textures = {i: _read_slot(self._nif, s, i) for i in range(9) if i != 6}
        self.head_name = UBE_SHAPE
        self.topology = Topology(self.name, self.P, self.tris, self.uvs, w if self.has_smp else self.native_w,
                                 self.smp_s2b, self.smp_nodes, self.smp_string)
        from integrum.bake import neck_edge
        from scipy.spatial import cKDTree
        ring = neck_edge(self.P, np.asarray(self.tris))
        d = cKDTree(self.P[ring]).query(self.P)[0] if len(ring) else np.full(len(self.P), np.inf)
        f = np.clip(d / self.NECK_BLEND, 0, 1)
        self.keep = (f * f * (3 - 2 * f))[:, None]          # 0 at the neck edge, 1 from NECK_BLEND up
        self._mouth_nif = pynifly.NifFile(str(mouth_nif)) if mouth_nif else None
        self.mouth = self._mouth_nif.shapes[0] if self._mouth_nif else None
        self.mouth_name = UBE_MOUTH_SHAPE

    def sculpt(self, head_verts, base_verts):
        """UBE vertex positions carrying the NPC's sculpt (offsets from its HPH base), none at the neck edge."""
        D = np.asarray(head_verts, dtype=float) - np.asarray(base_verts, dtype=float)
        return self.P + self.keep * self.transfer(D)

    def transfer(self, deltas):
        D = np.asarray(deltas, dtype=float)
        return self.ears.apply(D, self.transfer_from(D, self.corner, self.bary))

    @staticmethod
    def transfer_from(D, corner, bary):
        return (D[corner] * bary[..., None]).sum(axis=1)

    def normals(self, verts):
        base = self.N if self.N is not None else self.base_normals
        n = base + welded_normals(verts, np.asarray(self.tris)) - self.base_normals
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)

    def mouth_verts(self, sculpted):
        """UBE's mouth moved by how far the UBE head surface nearest each of its vertices moved."""
        M = np.asarray(self.mouth.verts, dtype=float)
        T = np.asarray(self.tris)
        tri, bary, _ = closest_on_mesh(M, self.P, T)
        return M + self.transfer_from(np.asarray(sculpted, dtype=float) - self.P, T[tri], bary)


class VanillaFit:
    """High Poly Head+ fitted to the vanilla female head: each HPH+ vertex follows the
    closest point on the vanilla surface, for the NPC's sculpt. SMP weights still come
    from the HPH fit (HPHPlus), since they belong to HPH+'s own layout."""

    ears = None            # an EarCarry when the destination is UBE's head; other fits are made without __init__

    def __init__(self, vanilla_nif, hp: HPHPlus):
        s = pynifly.NifFile(str(vanilla_nif)).shapes[0]
        self.hp = hp
        # The game's own femalehead.nif (and Expressive Facegen Morphs' copy) keeps its vertices in the head bone's
        # space; some replacers (GT - Softbody's) keep them in model space, as HPH+ does. Either way the head is brought
        # into HPH+'s frame through the two shapes' skin-to-head-bone transforms, as convert_to_hphp does for vanilla
        # FaceGen heads. Taking the vertices as they were fitted HPH+ to a head 120 units below it whenever a
        # head-bone-space copy won, and every converted head came out 120 units too high.
        vx, rx = _bone_xf(s), _bone_xf(hp.frame)
        V = rx.from_bone(vx.to_bone(s.verts)) if vx is not None and rx is not None else s.verts
        self.topology = Topology("vanilla", V, s.tris, s.uvs)
        V, T = self.topology.verts, np.asarray(s.tris)
        self.T, self.HT = T, np.asarray(hp.tris)
        tri, self.bary, self.dist = closest_on_mesh(hp.P, V, T, side=side_points(hp.P, self.HT))
        self.corner = T[tri]
        if isinstance(hp, UBEHead):
            self.ears = EarCarry(V, hp.P)
        # the other way: where each vanilla vertex lands on HPH+, for parts that sit on the skin
        t2, self.back_bary, _ = closest_on_mesh(V, hp.P, self.HT, side=side_points(V, T))
        self.back_corner = self.HT[t2]

    def sculpt(self, head_verts, base_verts):
        D = np.asarray(head_verts, dtype=float) - np.asarray(base_verts, dtype=float)
        off = (D[self.corner] * self.bary[..., None]).sum(axis=1)
        if self.ears is not None:
            off = self.ears.apply(D, off)
        # UBE's head (UBEHead.keep) takes no sculpt at its neck edge, which meets UBE's body
        return self.hp.P + getattr(self.hp, "keep", 1.0) * off

    def conform(self, pts, head_verts, new_verts, radius=2.0):
        """Move points that sit on or near the vanilla head (brows, hairlines, hair at the
        scalp) by how far the head surface under them moved; the move fades out over
        `radius` units from the skin, so long hair hanging free stays put."""
        pts = np.asarray(pts, dtype=float)
        head_verts = np.asarray(head_verts, dtype=float)
        moved = (np.asarray(new_verts)[self.back_corner] * self.back_bary[..., None]).sum(axis=1) - head_verts
        tri, bary, d = closest_on_mesh(pts, head_verts, self.T)
        off = (moved[self.T[tri]] * bary[..., None]).sum(axis=1)
        w = np.clip(1 - d / radius, 0, 1)[:, None]
        return pts + w * off


class CotrFit:
    """A female head layout of its own (COtR, COtR HQ and the like) given [Predator]'s SMP
    weights without touching its mesh: each base vertex takes the weights at the closest
    point on the HPH reference surface. The head keeps its vertices, UVs, textures and
    expression TRIs; only bones and weights are added. The base comes from the head part's
    expression TRI, which has the same vertex order as every FaceGen head built on it."""

    # Gate on how well the layout lines up with HPH where the helper bones act (game units).
    MAX_MEDIAN, MAX_P95 = 0.15, 0.6

    def __init__(self, name, verts, tris, hph: Topology, limits=None):
        """`limits`: (median, 95th percentile) instead of MAX_MEDIAN, MAX_P95."""
        V = np.asarray(verts, dtype=float)
        tris = [tuple(int(i) for i in t) for t in tris]
        own = np.asarray(tris)
        T = np.asarray(hph.tris)
        tri, bary, dist = closest_on_mesh(V, hph.verts, T, side=side_points(V, own))
        corner = T[tri]
        self.bones = list(hph.bones)
        Wm = np.zeros((len(hph.verts), len(self.bones)))
        for j, b in enumerate(self.bones):
            for v, wt in hph.weights[b]:
                Wm[v, j] = wt
        self.W = (Wm[corner] * bary[..., None]).sum(axis=1)
        smp = [j for j, b in enumerate(self.bones) if b not in ("NPC Head [Head]", "NPC Spine2 [Spn2]", "NPC Neck [Neck]")]
        region = self.W[:, smp].sum(axis=1) > 0.05
        self.mask = region
        self.region = int(region.sum())
        self.median = float(np.median(dist[region])) if region.any() else float("inf")
        self.p95 = float(np.percentile(dist[region], 95)) if region.any() else float("inf")
        self.max_median, self.max_p95 = limits or (self.MAX_MEDIAN, self.MAX_P95)
        self.ok = self.median <= self.max_median and self.p95 <= self.max_p95
        self.topology = Topology(name, V, tris, None, None, hph.s2b, hph.nodes, hph.smp_string)
        self.topology.bones = self.bones
        self.topology.fit = self

    def summary(self):
        return (f"{self.topology.name}: {len(self.topology.verts)} verts, {self.region} take SMP weights, "
                f"gap to HPH median {self.median:.3f} / 95th pct {self.p95:.3f}"
                + ("" if self.ok else f" (over the {self.max_median}/{self.max_p95} limit, skipped)"))

    # A head whose lips, nose and throat sit further than this from the base it was fitted on
    # is left alone: a child's head sharing an adult layout (Refined Children sits ~120 units
    # off), or a head in another frame. Adult sculpts measured 0.2-1.3.
    MAX_HEAD_GAP = 3.0

    def head_gap(self, head):
        """Median distance (game units) between this head and the base, where the helper bones act."""
        d = np.linalg.norm(np.asarray(head.verts, dtype=float)[self.mask] - self.topology.verts[self.mask], axis=1)
        return float(np.median(d))

    def topology_for(self, head):
        """A copy of the layout carrying the SMP weights for one head: the fitted weights where
        a helper bone reaches, the head's own Head/Spine2 skinning elsewhere."""
        Wn = self.W.copy()
        own = head.bone_weights
        smp = [j for j, b in enumerate(self.bones) if b not in own]
        native = Wn[:, smp].sum(axis=1) < 1e-3
        nat = np.zeros_like(Wn)
        for b, vw in own.items():
            j = self.bones.index(b)
            for v, wt in vw:
                nat[v, j] = wt
        Wn[native] = nat[native]
        order = np.argsort(-Wn, axis=1)
        Wn[np.arange(len(Wn))[:, None], order[:, MAX_BONES_PER_VERT:]] = 0
        Wn /= np.maximum(Wn.sum(axis=1, keepdims=True), 1e-12)
        t = Topology(self.topology.name, self.topology.verts, self.topology.tris, None,
                     {b: [(int(v), float(Wn[v, j])) for v in np.nonzero(Wn[:, j] > 1e-4)[0]]
                      for j, b in enumerate(self.bones)},
                     self.topology.s2b, self.topology.nodes, self.topology.smp_string)
        t.tri_set = self.topology.tri_set
        return t


# ---------------------------------------------------------------- nif helpers

def smp_strings(nif):
    return [ed.string_data for ed in nif.rootNode.extra_data(blockname="NiStringExtraData", name=SMP_NAME)]


def find_head(nif, topologies):
    """(shape, topology) for the first shape matching one of the topologies, else (None, None)."""
    for s in nif.shapes:
        for t in topologies:
            if len(s.verts) == len(t.verts) and t.matches(s) is None:
                return s, t
    return None, None


def add_smp(nif, head, ref: Topology, smp_string=None):
    """In place: helper-bone nodes, SMP weights on the head, SMP config pointer on the root. `smp_string` (a merged
    config holding the head's hair config too, see smpxml.merge_hair) replaces the root's own SMP config pointer:
    HDT-SMP reads only one."""
    extra = set(head.bone_names) - set(ref.bones)
    if extra:
        raise ValueError(f"head skinned to non-reference bones {sorted(extra)}")
    existing = {n.name for n in nif.nodes.values()}
    for name, parent, xf in ref.nodes:
        if name not in existing:
            if parent not in existing:
                raise ValueError(f"parent node {parent!r} missing")
            nif.add_node(name, xf, parent)
            existing.add(name)
    for b in ref.bones:
        if b not in head.bone_names:
            head.add_bone(b)
    old = head.bone_weights
    head._bone_names = None
    for b in ref.bones:
        head.set_skin_to_bone_xform(b, ref.s2b[b])
        # setShapeWeights merges into what's there, so clear weights the reference doesn't have
        new = dict(ref.weights[b])
        stale = [(v, 0.0) for v, _ in old.get(b, []) if v not in new]
        head.setShapeWeights(b, list(new.items()) + stale)
    if smp_string:
        eds = nif.rootNode.extra_data(blockname="NiStringExtraData", name=SMP_NAME)
        for ed in eds:                  # HP_Head.xml's and the hair's pointers both become the merged one
            ed.string_data = smp_string
        if not eds:
            pynifly.NiStringExtraData.New(nif, name=SMP_NAME, string_value=smp_string, parent=nif.rootNode)
    elif ref.smp_string not in smp_strings(nif):
        pynifly.NiStringExtraData.New(nif, name=SMP_NAME, string_value=ref.smp_string, parent=nif.rootNode)


def _read_slot(nif, shape, layer):
    buf = ctypes.create_string_buffer(500)
    nifly.getShaderTextureSlot(nif._handle, shape._handle, layer, buf, 500)
    return buf.value.decode("utf-8")


def set_textures(nif, shape, textures):
    """Point texture slots of `shape` in `nif` at new files: `textures`, {slot: path}."""
    for layer, t in sorted((textures or {}).items()):
        nifly.setShaderTextureSlot(nif._handle, shape._handle, layer, t.encode("utf-8"))


def copy_shape(dst, src, parent, *, verts=None, tris=None, uvs=None, normals=None, weights=None, s2b=None,
               partitions=None, partition_tris=None, frame=None, textures=None):
    """Recreate shape `src` in `dst`, optionally with new geometry and skinning. Keeps block
    type, flags, shader, textures, alpha, skin instance type and partitions. `frame`, a
    shape whose transform and global-to-skin to use instead of src's. `textures`, {slot: path},
    replaces those texture slots ("" leaves a slot empty). A shape from a Skyrim LE file (NiTriShape) becomes the BSDynamicTriShape SE FaceGen
    heads use when `dst` is an SE file: SE misreads the old shape's skinning, which tears the head apart in game."""
    fr = frame or src
    none = pynifly.NODEID_NONE
    bare = src.properties.shaderPropertyID == none
    props = src.properties.copy()
    if bare:
        # A shape with no shader (eye dummies and the like) draws nothing. The rebuild can't
        # leave it without one, so it gets a default shader and the hidden flag instead.
        props.flags |= HIDDEN
    for f in ("shaderPropertyID", "alphaPropertyID", "skinInstanceID", "controllerID", "collisionID"):
        setattr(props, f, none)
    props.extraDataCount = 0
    props.propertyCount = 0
    if props.bufType == pynifly.PynBufferTypes.NiTriShapeBufType and dst.game == "SKYRIMSE" \
            and src.file.game != "SKYRIMSE":
        props.bufType = pynifly.PynBufferTypes.BSDynamicTriShapeBufType
    new = dst.createShapeFromData(
        src.name,
        verts if verts is not None else src.verts,
        tris if tris is not None else src.tris,
        uvs if uvs is not None else src.uvs,
        # Model-space-normal shapes (FaceGen heads) store no vertex normals; keep it that way.
        (normals if normals is not None else src.normals) if src.properties.hasNormals else None,
        props=props, parent=parent)
    new.transform = fr.transform
    if not bare:
        new.shader._properties = src.shader.properties.copy()
        new.shader.name = src.shader.name
        new.save_shader_attributes()
        for layer in range(9):
            t = textures[layer] if textures and layer in textures else _read_slot(src.file, src, layer)
            if t:
                nifly.setShaderTextureSlot(dst._handle, new._handle, layer, t.encode("utf-8"))
    if src.has_alpha_property:
        new._alpha = pynifly.NiAlphaProperty(file=dst, parent=new)
        new._alpha._properties = src.alpha_property.properties.copy()
        new.save_alpha_property()
    if src.has_skin_instance:
        if weights is None:
            sw = src.bone_weights
            weights = {b: sw.get(b, []) for b in src.bone_names}   # keep source bone order
        x = s2b or {}
        new.skin()
        if fr.has_global_to_skin:
            new.set_global_to_skin(fr.global_to_skin)
        for b in weights:
            new.add_bone(b)
        for b, vw in weights.items():
            new.set_skin_to_bone_xform(b, x.get(b) or src.get_shape_skin_to_bone(b))
            new.setShapeWeights(b, vw)
        if src.skin_instance_name == "NiSkinInstance":
            new.demote_skin_instance()        # eyes/mouth/brows use a plain skin instance
        else:
            new.set_partitions(partitions if partitions is not None else src.partitions,
                               partition_tris if partition_tris is not None else src.partition_tris)
    return new


def _xf(t):
    return np.array(list(t.translation) + [x for row in t.rotation for x in row] + [t.scale], dtype=float)


HEAD_BONE = "NPC Head [Head]"


class _BoneXf:
    """A shape's skin-to-bone transform for one bone: bone = s * R @ v + t."""

    def __init__(self, x):
        self.t, self.R, self.s = x[:3], x[3:12].reshape(3, 3), x[12]

    def to_bone(self, v):
        return self.s * (np.asarray(v, dtype=float) @ self.R.T) + self.t

    def from_bone(self, b):
        return ((np.asarray(b, dtype=float) - self.t) @ self.R) / self.s


def _bone_xf(shape, bone=HEAD_BONE):
    """The shape's skin-to-bone transform for `bone`, or None if it isn't skinned to it."""
    if not shape.has_skin_instance or bone not in shape.bone_names:
        return None
    return _BoneXf(_xf(shape.get_shape_skin_to_bone(bone)))


def _to_model(t, verts):
    """Shape-space vertices to model space, for a transform with no rotation (FaceGen
    shapes carry at most a translation and scale). None if the transform rotates."""
    x = _xf(t)
    if not np.allclose(x[3:12], np.eye(3).ravel(), atol=1e-4):
        return None
    return np.asarray(verts, dtype=float) * x[12] + x[:3]


def convert_to_hphp(src_path, dst_path, hp: HPHPlus, base_verts, smp: bool, vfit: "VanillaFit" = None,
                    rename=None, conform=(), smp_string=None, textures=None, mouths=()):
    """Write a copy of FaceGen nif `src_path` with its HPH head (or vanilla head, with
    `vfit`) replaced by HPH+ (sculpt carried over), with SMP skinning if `smp`. `hp` is the destination: HPH+
    (HPHPlus) or UBE's head (UBEHead), which brings its own frame, textures, head shape name and mouth; the shapes
    named in `mouths` (the NPC's mouth) are replaced by the destination's mouth when it has one.
    `textures`, {slot: path}, replaces those texture slots of the head (skintex.py).
    `rename` renames the head shape (it must match the NPC's head part editor ID);
    shapes named in `conform` are moved with the skin under them. A head whose hair has its own SMP config keeps it
    without `smp`; with `smp` it needs `smp_string`, a config holding both (see smpxml.merge_hair), which replaces the
    hair's on the root: HDT-SMP reads only one. Returns the head shape name."""
    src = pynifly.NifFile(str(src_path))
    head, topo = find_head(src, [vfit.topology if vfit else hp.hph])
    if head is None:
        raise ValueError("no vanilla head" if vfit else "no HPH head")
    root_extra = []
    for ed in src.rootNode.extra_data():
        if type(ed) is not pynifly.NiStringExtraData:
            raise ValueError(f"root has {type(ed).__name__} extra data; not rebuilt")
        root_extra.append((ed.name, ed.string_data))
    if hp.name != "HPH+":       # HP_Head.xml configures HPH and HPH+ heads only: another destination drops it
        root_extra = [(n, v) for n, v in root_extra if not (n == SMP_NAME and v.lower() == XML_REL.lower())]
    others = [s for n, s in root_extra if n == SMP_NAME and s != hp.smp_string]
    if smp and others and not smp_string:
        raise ValueError(f"already has another SMP config: {others[0]}")
    if smp and smp_string:
        root_extra = [(n, v) for n, v in root_extra if n != SMP_NAME] + [(SMP_NAME, smp_string)]
    dst = pynifly.NifFile()
    dst.initialize("SKYRIMSE", str(dst_path), root_type=type(src.rootNode).__name__, root_name=src.rootNode.name)
    dst.rootNode.flags = src.rootNode.flags
    made = {src.rootNode.name: dst.rootNode}
    for nid, n in sorted(src.node_ids.items()):
        if nid and type(n) is pynifly.NiNode:
            made[n.name] = dst.add_node(n.name, n.transform, made[n.parent.name])
    if smp:
        for name, parent, xf in hp.smp_nodes:
            if name not in made:
                made[name] = dst.add_node(name, xf, made[parent])
    head_verts, frame = head.verts, None
    if vfit:
        # Vanilla FaceGen shapes keep their vertices in the head bone's space, where HPH heads
        # and the SMP reference are in model space. Go through the skin-to-head-bone
        # transforms (what the game uses to place them), and write the head in HPH+'s frame.
        src_x, ref_x = _bone_xf(head), _bone_xf(hp.frame)
        if src_x is None or ref_x is None:
            raise ValueError(f"head isn't skinned to {HEAD_BONE}; not converted")
        head_verts = ref_x.from_bone(src_x.to_bone(head.verts))
        frame = hp.frame
    elif hp.own_frame:
        frame = hp.frame
    sculpted = (vfit or hp).sculpt(head_verts, base_verts)
    rename = rename or hp.head_name
    textures = {**(textures or {}), **hp.textures}
    mouths = {m.lower() for m in mouths} if hp.mouth is not None else set()
    mouth_done = False
    verts = [tuple(v) for v in sculpted]
    conform = {c.lower() for c in conform}
    normals = [tuple(v) for v in hp.normals(sculpted)] if head.properties.hasNormals else None

    def add_mouth(parent):
        # named for its head part, not its mesh: the game pairs a FaceGen head's shapes with head parts by name
        new = copy_shape(dst, hp.mouth, made[parent], verts=[tuple(v) for v in hp.mouth_verts(sculpted)])
        new.name = hp.mouth_name

    for s in src.shapes:
        if s.name == head.name:
            if smp:
                w, x = hp.smp_weights, hp.smp_s2b
            elif vfit or hp.own_frame:
                w, x = hp.native_w, hp.native_s2b
            else:
                w, x = hp.native_w, {b: head.get_shape_skin_to_bone(b) for b in hp.native_w}
            new = copy_shape(dst, s, made[s.parent.name], verts=verts, tris=hp.tris, uvs=hp.uvs, normals=normals,
                             weights=w, s2b=x, partitions=hp.partitions, partition_tris=hp.partition_tris,
                             frame=frame, textures=textures)
            if rename:
                new.name = rename
        elif s.name.lower() in mouths:
            if not mouth_done:          # the destination's mouth, moved with its lips
                add_mouth(s.parent.name)
                mouth_done = True
        elif vfit and s.name.lower() in conform and _bone_xf(s) is not None:
            sx = _bone_xf(s)
            pts = ref_x.from_bone(sx.to_bone(s.verts))                 # into the head's model space
            moved = vfit.conform(pts, head_verts, sculpted)
            copy_shape(dst, s, made[s.parent.name], verts=[tuple(v) for v in sx.from_bone(ref_x.to_bone(moved))])
        else:
            copy_shape(dst, s, made[s.parent.name])
    if hp.mouth is not None and not mouth_done and not any("mouth" in s.name.lower() for s in src.shapes):
        add_mouth(head.parent.name)     # a head without a mouth: its NPC's record gets UBE's all the same
    for name, value in root_extra:
        pynifly.NiStringExtraData.New(dst, name=name, string_value=value, parent=dst.rootNode)
    if smp and not smp_string and hp.smp_string not in [v for n, v in root_extra if n == SMP_NAME]:
        pynifly.NiStringExtraData.New(dst, name=SMP_NAME, string_value=hp.smp_string, parent=dst.rootNode)
    dst.save()
    return rename or head.name


LE_STREAM, SE_STREAM = 83, 100          # the Bethesda stream versions of Skyrim LE's and SE's NIF files


def nif_stream(head):
    """The Bethesda stream version of a NIF file from its first bytes (128 are enough), or None when the header isn't
    a Skyrim-era Gamebryo one."""
    import struct
    if not head.startswith(b"Gamebryo File Format"):
        return None
    i = head.find(b"\n")
    if i < 0 or len(head) < i + 18:
        return None
    version, _endian, user, _blocks = struct.unpack_from("<IBII", head, i + 1)
    if version != 0x14020007 or user < 10:
        return None
    return struct.unpack_from("<I", head, i + 14)[0]


def rewrite_se(src_path, dst_path):
    """Write a FaceGen NIF made for Skyrim LE as a Skyrim SE file, with the same nodes, shapes, vertices, triangles,
    UVs, skinning, partitions, shaders, textures, alpha and root strings: only the file format and the shapes' block
    type (BSDynamicTriShape, as SE's own FaceGen heads have) change. Returns the shapes' names. Raises ValueError for
    what can't be carried over as it is."""
    src = pynifly.NifFile(str(src_path))
    if not src.shapes:
        raise ValueError("no shapes")
    for s in src.shapes:
        if s.blockname != "NiTriShape":
            raise ValueError(f"{s.name} is a {s.blockname}, not a NiTriShape")
    root_extra = []
    for ed in src.rootNode.extra_data():
        if type(ed) is not pynifly.NiStringExtraData:
            raise ValueError(f"root has {type(ed).__name__} extra data; not rebuilt")
        root_extra.append((ed.name, ed.string_data))
    dst = pynifly.NifFile()
    dst.initialize("SKYRIMSE", str(dst_path), root_type=type(src.rootNode).__name__, root_name=src.rootNode.name)
    dst.rootNode.flags = src.rootNode.flags
    made = {src.rootNode.name: dst.rootNode}
    for nid, n in sorted(src.node_ids.items()):
        if nid and type(n) is pynifly.NiNode:
            made[n.name] = dst.add_node(n.name, n.transform, made[n.parent.name])
    for s in src.shapes:
        copy_shape(dst, s, made[s.parent.name])
    for name, value in root_extra:
        pynifly.NiStringExtraData.New(dst, name=name, string_value=value, parent=dst.rootNode)
    dst.save()
    return [s.name for s in src.shapes]


def same_shapes(a_path, b_path):
    """Problems found comparing two FaceGen NIFs' shapes: names, vertices, triangles (in any order), bones and
    texture slots. An empty list when they agree."""
    a, b = pynifly.NifFile(str(a_path)), pynifly.NifFile(str(b_path))
    probs = []
    if [s.name for s in a.shapes] != [s.name for s in b.shapes]:
        return ["shapes differ"]
    for x, y in zip(a.shapes, b.shapes):
        if len(x.verts) != len(y.verts) or np.abs(np.asarray(x.verts) - np.asarray(y.verts)).max(initial=0) > 1e-4:
            probs.append(f"{x.name}: vertices moved")
        if _canon_tris(x.tris) != _canon_tris(y.tris):
            probs.append(f"{x.name}: triangles differ")
        if x.bone_names != y.bone_names:
            probs.append(f"{x.name}: bones differ")
        if any(_read_slot(a, x, i) != _read_slot(b, y, i) for i in range(9)):
            probs.append(f"{x.name}: textures differ")
    return probs


def write_hphp_head(hp: HPHPlus, dst_path):
    """HPH+'s own head NIF, rebuilt with `hp.uvs` (the eyes on HPH's layout) and nothing else changed."""
    src = hp._nif
    dst = pynifly.NifFile()
    dst.initialize("SKYRIMSE", str(dst_path), root_type=type(src.rootNode).__name__, root_name=src.rootNode.name)
    dst.rootNode.flags = src.rootNode.flags
    made = {src.rootNode.name: dst.rootNode}
    for nid, n in sorted(src.node_ids.items()):
        if nid and type(n) is pynifly.NiNode:
            made[n.name] = dst.add_node(n.name, n.transform, made[n.parent.name])
    for s in src.shapes:
        copy_shape(dst, s, made[s.parent.name], uvs=hp.uvs if s.name == hp.frame.name else None)
    for ed in src.rootNode.extra_data():
        if type(ed) is not pynifly.NiStringExtraData:
            raise ValueError(f"root has {type(ed).__name__} extra data; not rebuilt")
        pynifly.NiStringExtraData.New(dst, name=ed.name, string_value=ed.string_data, parent=dst.rootNode)
    dst.save()


def verify(path, topo: Topology, smp: bool, smp_string=None):
    """Re-open an output and check the head round-tripped (with `smp_string` as its one SMP config pointer, when
    given). Returns a list of problems."""
    nif = pynifly.NifFile(str(path))
    head, _ = find_head(nif, [topo])
    if head is None:
        return ["head not found after save"]
    problems = []
    if topo.name in ("HPH+", "UBE"):
        # the head must sit where the destination sits, in the same frame as the skinning expects
        off = np.abs(np.asarray(head.verts).mean(axis=0) - topo.verts.mean(axis=0)).max()
        if off > 3 or (_to_model(head.transform, head.verts) is None
                       or np.abs(_xf(head.transform)[:3]).max() > 1e-2):
            problems.append(f"head out of HPH+'s frame (centre off by {off:.1f})")
    if smp:
        ptrs = smp_strings(nif)
        if smp_string and (not ptrs or set(ptrs) != {smp_string}):
            problems.append("merged SMP config pointer missing")
        elif not smp_string and topo.smp_string not in ptrs:
            problems.append("SMP extra data missing")
        if set(head.bone_names) != set(topo.bones):
            problems.append("bones differ")
        got = head.bone_weights
        worst = max((abs(dict(got.get(b, [])).get(v, 0.0) - w) for b, vw in topo.weights.items() for v, w in vw),
                    default=0.0)
        if worst > 1e-3:
            problems.append(f"weights off by {worst:.4f}")
        names = {n.name for n in nif.nodes.values()}
        if any(n not in names for n, _, _ in topo.nodes):
            problems.append("helper nodes missing")
    sums = np.zeros(len(head.verts))
    for vw in head.bone_weights.values():
        for v, w in vw:
            sums[v] += w
    if np.abs(sums - 1).max() > 1e-2:
        problems.append("vertex weights don't sum to 1")
    return problems
