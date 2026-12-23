"""Face tints redrawn on UBE 2.0's UV layout (docs/corpus_renovatum_ube_scope.md, phase 4).

An NPC's FaceGen tint (makeup, brows, war paint, dirt, its skin tone) is painted on the game's head layout, which High
Poly Head shares (they differ by under 0.001 of the UV square where the surfaces meet). UBE's head has a layout of its
own, so a converted NPC's tint is redrawn for it: every pixel of UBE's layout is a point on UBE's head surface, the
closest point on HPH's surface to it has a UV in the old layout, and the pixel takes the NPC's tint there. That map
(`Layout.warp`) depends only on the two heads, so it is made once per run and size; each tint is then one lookup.

The lookup is pixel by pixel rather than triangle by triangle because some 260 of UBE's triangles cross a seam of HPH's
layout, where blending the corners' UVs would sample the space between islands. Pixels outside UBE's islands take
their nearest island pixel's colour, so mipmaps don't bleed the background into the edges.

The new tint goes where the game looks for the NPC's tint (the converted head's NIF names the same path), in the UBE
heads' mod, so it wins over the old one as long as that mod is below the mods that give the NPC its tint.
"""
import struct
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from i18n import tr, trn

FACEGEOM = "meshes\\actors\\character\\facegendata\\facegeom\\"
TINT_DIR = "textures\\actors\\character\\facegendata\\facetint\\"
MIN_SIZE, MAX_SIZE = 512, 2048          # the redrawn tint's side: the old one's, as a power of two in this range
CHUNK = 50000                           # pixels per closest-point query


def tint_rel(key):
    """The tint path for FaceGen head `key` (meshes\\...\\facegeom\\<plugin>\\<id>.nif)."""
    k = key.replace("/", "\\").lower()
    if not k.startswith(FACEGEOM) or not k.endswith(".nif"):
        raise ValueError(key)
    return TINT_DIR + k[len(FACEGEOM):-4] + ".dds"


def form_of(key):
    """"Plugin.esp:01A2B3" for FaceGen head `key`, as integrum.tints names an NPC."""
    plugin, name = tint_rel(key)[len(TINT_DIR):].rsplit("\\", 1)
    return f"{plugin}:{name[:-4]}"


def side_for(shape):
    """The redrawn tint's side for an old tint of `shape` (h, w, ...): the power of two nearest its longer side."""
    side = max(int(shape[0]), int(shape[1]), 1)
    return int(min(MAX_SIZE, max(MIN_SIZE, 2 ** int(round(np.log2(side))))))


class Layout:
    """UBE's layout in terms of the old one: `ube_uvs`, `ube_tris`, `ube_verts` are UBE's head mesh; `old_verts`,
    `old_tris`, `old_uvs` HPH's (in the same space as UBE's, as heads.UBEHead fits them)."""

    def __init__(self, ube_uvs, ube_tris, ube_verts, old_verts, old_tris, old_uvs):
        self.U = np.asarray(ube_uvs, dtype=float)
        self.T = np.asarray(ube_tris, dtype=np.int64)
        self.P = np.asarray(ube_verts, dtype=float)
        self.HV = np.asarray(old_verts, dtype=float)
        self.HT = np.asarray(old_tris, dtype=np.int64)
        self.HU = np.asarray(old_uvs, dtype=float)
        self._warps, self._lock = {}, threading.Lock()

    @classmethod
    def of(cls, ube, hph):
        """From heads.UBEHead `ube` and the HPH topology it was fitted to."""
        return cls(ube.uvs, ube.tris, ube.P, hph.verts, hph.tris, hph.uvs)

    def warp(self, size):
        """(size, size, 2): for every pixel of UBE's layout (row = v), the UV in the old layout it takes its colour
        from. Made once per size: other threads wait for it."""
        with self._lock:
            if size not in self._warps:
                self._warps[size] = self._make_warp(size)
            return self._warps[size]

    def _make_warp(self, size):
        from scipy import ndimage
        from heads import closest_on_mesh
        from integrum.render import rasterize
        sx, sy, z = self.U[:, 0] * size - 0.5, self.U[:, 1] * size - 0.5, np.zeros(len(self.U))
        xyz, cov = [], None
        for c in range(3):                      # UBE's surface point under each pixel
            img, cov = rasterize(sx, sy, z, self.P[:, c], self.T, size)
            xyz.append(img)
        pts = np.stack(xyz, axis=-1)[cov]
        uv = np.empty((len(pts), 2))
        for s in range(0, len(pts), CHUNK):
            tri, bary, _ = closest_on_mesh(pts[s:s + CHUNK], self.HV, self.HT)
            uv[s:s + CHUNK] = (self.HU[self.HT[tri]] * bary[..., None]).sum(axis=1)
        w = np.zeros((size, size, 2))
        w[cov] = uv
        if cov.any() and not cov.all():
            idx = ndimage.distance_transform_edt(~cov, return_distances=False, return_indices=True)
            w = w[idx[0], idx[1]]
        return w

    def redraw(self, img):
        """The tint `img` (h, w, 3) on UBE's layout, (side, side, 3) uint8."""
        return sample(img, self.warp(side_for(np.shape(img))))


def sample(img, warp):
    """The tint `img` (h, w, 3) looked up through `warp` (Layout.warp), as uint8."""
    from scipy import ndimage
    img = np.asarray(img, dtype=float)
    h, w = img.shape[:2]
    rows, cols = warp[..., 1] * h - 0.5, warp[..., 0] * w - 0.5
    out = np.stack([ndimage.map_coordinates(img[..., c], [rows, cols], order=1, mode="nearest")
                    for c in range(3)], axis=-1)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def write(g, out, keys, layout, results, dry_run, workers=4):
    """Redraw the tints of the converted FaceGen heads `keys` into `out`. `results` ({key: (status, detail)}) gets
    a note per head. Returns the lines to show."""
    from integrum import tints
    if not keys:
        return []
    base = tints.base_archives(g)
    found, missing = {}, []
    for k in keys:
        p = tints.own_tint(g, form_of(k), base_bsas=base)
        (found.__setitem__(k, p) if p else missing.append(k))

    def note(k, text):
        if dry_run:                     # the report says "planned" for these; the counts below say the rest
            return
        status, detail = results.get(k, ("ok", ""))
        results[k] = (status, "; ".join(x for x in (detail, text) if x))

    for k in missing:
        note(k, "no face tint found to redraw for UBE")
    lines = []
    if dry_run:
        lines.append(trn("{n} face tint would be redrawn for UBE's layout.",
                         "{n} face tints would be redrawn for UBE's layout.", len(found)).format(n=len(found)))
    else:
        def one(k):
            try:
                dst = Path(out) / tint_rel(k)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(tints.dds_bytes(layout.redraw(tints.read_image(Path(found[k])))))
                return k, None
            except (OSError, ValueError, NotImplementedError, struct.error) as e:     # or a format Pillow can't read
                return k, str(e)

        failed = []
        with ThreadPoolExecutor(max(1, workers)) as ex:
            for k, err in ex.map(one, list(found)):
                if err:
                    failed.append(k)
                    note(k, f"face tint couldn't be redrawn for UBE: {err}")
                else:
                    note(k, "face tint redrawn for UBE")
        done = len(found) - len(failed)
        lines.append(trn("{n} face tint was redrawn for UBE's layout.", "{n} face tints were redrawn for UBE's layout.",
                         done).format(n=done))
        if failed:
            lines.append(trn("{n} face tint couldn't be read, so that NPC keeps its old one (the report says why).",
                             "{n} face tints couldn't be read, so those NPCs keep their old ones (the report says "
                             "why).", len(failed)).format(n=len(failed)))
    if missing:
        lines.append(trn("{n} converted NPC has no face tint in the load order to redraw.",
                         "{n} converted NPCs have no face tint in the load order to redraw.", len(missing))
                     .format(n=len(missing)))
    lines.append(tr("Face tints come from the highest-priority copy in your load order, so keep this mod below the "
                    "mods that give these NPCs their tints. Corpus Integrum's output goes below this mod: run Corpus "
                    "Integrum after it."))
    return lines
