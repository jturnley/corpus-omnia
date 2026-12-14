"""FaceGen heads on the COtR head (Charmers of the Reach's 3,127-vertex head, as the Skyrim Refined series ships it in
Redguarddiaspora Resources), carried onto High Poly Head+ in memory. Nothing is written to the game.

COtR's head, brought into HPH+'s frame through the two heads' skin-to-head-bone transforms (for the women they are
the same), follows HPH+'s surface closely: half of the female HPH+ head's vertices are within 0.08 units of it, 99%
within 0.46. So the fit is the
one Corpus Renovatum uses for vanilla heads (heads.VanillaFit): each HPH+ vertex follows the closest point on COtR's base
head, and an NPC's sculpt (its FaceGen head minus the base head part it was made on) is carried onto HPH+ through it.

The base is the head part's expression TRI, which has the same vertex order as every FaceGen head built on it
(Corpus Renovatum's CotrFit does the same).
"""
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from .shared import hph

# How closely the COtR base must follow HPH+ for the fit to be used (median, 95th percentile, game units): the
# limits Corpus Renovatum's CotrFit applies to another head mesh before giving it HP_Head SMP.
MAX_MEDIAN, MAX_P95 = 0.15, 0.6


class CotrToHPHP:
    """Converts one sex's COtR FaceGen heads onto HPH+."""

    def __init__(self, base_tri, hphp_head_nif):
        heads, trifile = hph("heads"), hph("trifile")
        heads.load_pynifly()
        self.heads = heads
        s = heads.pynifly.NifFile(str(hphp_head_nif)).shapes[0]
        self.hp = SimpleNamespace(P=np.asarray(s.verts, dtype=float), tris=s.tris, frame=s)
        self.ref_x = heads._bone_xf(s)
        if self.ref_x is None:
            raise ValueError("the HPH+ head isn't skinned to the head bone")
        t = trifile.read(Path(base_tri))
        self.base = np.asarray(t.verts, dtype=float)
        self.base_tris = np.asarray(t.faces, dtype=np.int64)
        self.base_name = base_tri
        self.base_set = heads._canon_tris(self.base_tris.tolist())
        self.fits = {}                  # the fit for each skin-to-head-bone transform the FaceGen heads use

    def fit_for(self, src_x):
        """The fit for FaceGen heads skinned to the head bone through `src_x`: the base head (in the FaceGen heads'
        model space) brought into HPH+'s frame through the two skin-to-head-bone transforms, as Corpus Renovatum does for
        vanilla heads; each HPH+ vertex follows the closest point on it. Raises ValueError when the base lies too far
        from HPH+ for that to mean anything."""
        # One fit per exact transform (the Refined series has four over 1,713 heads). Not rounded: heads whose
        # transforms merely agree closely would then share the fit of whichever was read first, so a head's result
        # would depend on the order heads are read in (and on the number of workers).
        key = np.concatenate([src_x.t, src_x.R.ravel(), [src_x.s]]).astype(np.float64).tobytes()
        if key not in self.fits:
            heads = self.heads
            B, T = self.ref_x.from_bone(src_x.to_bone(self.base)), self.base_tris
            fit = heads.VanillaFit.__new__(heads.VanillaFit)
            fit.hp = self.hp
            fit.topology = heads.Topology("COtR", B, [tuple(int(i) for i in f) for f in T], None)
            fit.T, fit.HT = T, np.asarray(self.hp.tris)
            tri, fit.bary, fit.dist = heads.closest_on_mesh(self.hp.P, B, T,
                                                            side=heads.side_points(self.hp.P, fit.HT))
            fit.corner = T[tri]
            fit.median, fit.p95 = float(np.median(fit.dist)), float(np.percentile(fit.dist, 95))
            fit.ok = fit.median <= MAX_MEDIAN and fit.p95 <= MAX_P95
            self.fits[key] = fit
        return self.fits[key]

    def convert(self, facegen_nif):
        """(HPH+ vertices, None), or (None, reason key)."""
        heads = self.heads
        nif = heads.pynifly.NifFile(str(facegen_nif))
        head = next((sh for sh in nif.shapes if len(sh.verts) == len(self.base)
                     and heads._canon_tris(sh.tris) == self.base_set), None)
        if head is None:
            return None, "no COtR head"
        src_x = heads._bone_xf(head)
        if src_x is None:
            return None, "head not skinned to the head bone"
        model = heads._to_model(head.transform, head.verts)
        if model is None:
            return None, "head in another frame"
        fit = self.fit_for(src_x)
        if not fit.ok:
            return None, "COtR head far from HPH+"
        return fit.sculpt(self.ref_x.from_bone(src_x.to_bone(model)), fit.topology.verts), None
