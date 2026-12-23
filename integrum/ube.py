"""Corpus Integrum on UBE 2.0's head: the bridge between High Poly Head+, which every step works on, and UBE's head.

The corpus, the mappings and the new faces are all on HPH+'s mesh. An NPC that Corpus Renovatum moved to UBE wears
UBE's head instead, whose vertices are its own, so its face is carried across where a step meets the game's files:
  - read (the corpus step, and generate's own-face mappings): from_ube, the UBE head's sculpt carried onto HPH+;
  - written (bake) and compared (check): to_ube, the new face's sculpt carried onto UBE's head, none of it at UBE's
    neck edge, which meets UBE's body (heads.UBEHead, the fit Corpus Renovatum's UBE heads step uses).
Each vertex follows the closest point of the other head's surface (they lie a median of 0.08 units apart), the ears a
smooth fit of how the other's move (heads.EarCarry). A target on
UBE's head carries the meshes it is bridged through, "ube": [HPH+'s head, UBE's head, High Poly Head's head] (survey),
so every later step knows it and its fingerprint covers them.

Its face tint is made on the game's layout, as every tint is, then redrawn on UBE's (Warps, ube/ubetints.py).
"""
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from .shared import hph

BRIDGE_VERSION = 2     # part of a UBE target's fingerprints: raise when the way a face is carried across changes


def references(g, keep):
    """[HPH+'s head, UBE's head, High Poly Head's head] in the load order of `g`, as strings. One that is packed in a
    BSA, which `g` unpacks only for this run, is copied into the folder `keep` for the later steps. Raises
    FileNotFoundError naming the one that is missing."""
    from .vanilla import HPHP_HEAD
    heads = hph("heads")
    reno = hph("corpus_renovatum")
    hphp, ube, old = g.find(HPHP_HEAD["F"]), g.find(heads.UBE_REF_REL), g.find(heads.PREDATOR_REF_REL)
    for path, rel in ((hphp, HPHP_HEAD["F"]), (ube, heads.UBE_REF_REL)):
        if path is None:
            raise FileNotFoundError(rel)
    if old is None:
        try:
            old = reno.hph_reference(g)
        except reno.ToolError:
            raise FileNotFoundError(reno.HPH_FEMALE_REL) from None
    return [_kept(p, Path(keep) / f"{name}.nif") for p, name in ((hphp, "hphp"), (ube, "ube"), (old, "hph"))]


def _kept(path, copy):
    import tempfile
    if Path(tempfile.gettempdir()).resolve() not in Path(path).resolve().parents:
        return str(path)
    data = Path(path).read_bytes()
    if not copy.is_file() or copy.read_bytes() != data:      # unchanged: its time stamp, a fingerprint's part, stays
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(data)
    return str(copy)


def key_part(refs):
    """What a UBE target's fingerprint adds (None for a target on HPH+, whose fingerprint stays as it was)."""
    from .fingerprint import stamp
    return [BRIDGE_VERSION, [[str(p), stamp(p)] for p in refs[:2]]] if refs else None


class Bridge:
    """The women's HPH+ head (`hphp_nif`) and UBE's (`ube_nif`), each fitted to the other."""

    def __init__(self, hphp_nif, ube_nif):
        heads = hph("heads")
        self.heads = heads
        s = heads.pynifly.NifFile(str(hphp_nif)).shapes[0]
        self.hx = heads._bone_xf(s)
        self.hp = SimpleNamespace(P=np.asarray(s.verts, dtype=float), tris=np.asarray(s.tris, dtype=np.int64))
        self.ux = heads._bone_xf(heads.pynifly.NifFile(str(ube_nif)).shapes[0])
        if self.hx is None or self.ux is None:
            raise ValueError("a head isn't skinned to the head bone")
        self.base = self.ux.from_bone(self.hx.to_bone(self.hp.P))            # HPH+'s head in UBE's frame
        self.ube = heads.UBEHead(ube_nif, SimpleNamespace(verts=self.base, tris=self.hp.tris))
        T = np.asarray(self.ube.tris, dtype=np.int64)
        tri, self.bary, _ = heads.closest_on_mesh(self.base, self.ube.P, T,
                                                  side=heads.side_points(self.base, self.hp.tris))
        self.corner = T[tri]
        self.ears = heads.EarCarry(self.ube.P, self.base)

    def to_ube(self, face):
        """UBE's vertices (in UBE's frame) for `face`, vertices on HPH+."""
        face = np.asarray(face, dtype=float).reshape(-1, 3)
        if face.shape != self.hp.P.shape:
            raise ValueError(f"the face has {len(face)} vertices, High Poly Head+ {len(self.hp.P)}")
        return self.ube.sculpt(self.ux.from_bone(self.hx.to_bone(face)), self.base)

    def from_ube(self, facegen_nif):
        """(HPH+ vertices, None) of the UBE head in a FaceGen NIF, or (None, reason key)."""
        nif = self.heads.pynifly.NifFile(str(facegen_nif))
        head = next((s for s in nif.shapes if (s.textures or {}).get("FacegenDetail")), None)
        if head is None:
            return None, "no head shape"
        x = self.heads._bone_xf(head)
        if x is None:
            return None, "head not skinned to the head bone"
        if len(head.verts) != len(self.ube.P):
            return None, "not a UBE head"
        D = self.ux.from_bone(x.to_bone(head.verts)) - self.ube.P
        out = self.base + self.ears.apply(D, self.ube.transfer_from(D, self.corner, self.bary))
        return self.hx.from_bone(self.ux.to_bone(out)), None

    def convert(self, facegen_nif):               # as the corpus's other converters
        return self.from_ube(facegen_nif)


_BRIDGES = {}     # this process's bridges, by the files they are made from


def bridge(refs):
    from .fingerprint import stamp
    key = tuple((str(p), tuple(stamp(p) or ())) for p in refs[:2])
    if key not in _BRIDGES:
        _BRIDGES[key] = Bridge(*refs[:2])
    return _BRIDGES[key]


def on_target(t, face):
    """`face` (vertices on HPH+) on the head target `t` wears: as it is, or carried onto UBE's."""
    return bridge(t["ube"]).to_ube(face) if t.get("ube") else np.asarray(face)


class Warps:
    """Where each pixel of UBE's tint layout takes its colour from in the game's own (ubetints.Layout.warp), kept in
    work/tints as one file per size: made once in the main process (prepare), read by every worker."""

    def __init__(self, folder, refs):
        from .fingerprint import digest, stamp
        self.folder, self.refs = Path(folder), [str(p) for p in refs]
        self.name = digest("ube warp", BRIDGE_VERSION, [[str(p), stamp(p)] for p in refs[1:]])[:12]
        self._loaded = {}

    def path(self, size):
        return self.folder / f"ube_layout_{self.name}_{size}.npy"

    def prepare(self, sizes):
        todo = [s for s in sorted(set(sizes)) if not self.path(s).is_file()]
        if not todo:
            return
        heads = hph("heads")
        ubetints = hph("ube.ubetints")
        u = heads.pynifly.NifFile(self.refs[1]).shapes[0]
        o = heads.pynifly.NifFile(self.refs[2]).shapes[0]
        old = heads._bone_xf(u).from_bone(heads._bone_xf(o).to_bone(o.verts))
        layout = ubetints.Layout(u.uvs, u.tris, u.verts, old, o.tris, o.uvs)
        self.folder.mkdir(parents=True, exist_ok=True)
        for s in todo:
            tmp = self.path(s).with_suffix(".tmp")
            with open(tmp, "wb") as f:
                np.save(f, layout.warp(s).astype(np.float32))
            tmp.replace(self.path(s))

    def redraw(self, img):
        """The square tint `img` on UBE's layout, at its own size."""
        size = len(img)
        if size not in self._loaded:
            self.prepare([size])
            self._loaded[size] = np.load(self.path(size))
        return hph("ube.ubetints").sample(img, self._loaded[size])

    def __getstate__(self):                       # the maps themselves aren't sent to the workers
        return {**self.__dict__, "_loaded": {}}
