"""Reading FaceGen head NIFs (meshes\\actors\\character\\facegendata\\facegeom\\<plugin>\\<formid>.nif).

The head is the one shape whose FacegenDetail slot names the NPC's FaceTint texture; the other shapes are head parts
(mouth, eyes, brows, hair, beard). On High Poly Head the head's vertices are already in the head's model space: the
shape transform is identity and every head is skinned to "NPC Head [Head]" the same way (checked on 150 Modpocalypse
heads), so heads on the same layout compare vertex for vertex.
"""
import hashlib
from dataclasses import dataclass

import numpy as np

from .shared import hph

FACEGEOM = "meshes\\actors\\character\\facegendata\\facegeom"


@dataclass
class Head:
    plugin: str           # lower case, as in the folder name
    object_id: int        # FormID without the load-order byte
    shape_name: str
    verts: np.ndarray     # (n, 3) model space
    tris: np.ndarray      # (m, 3)
    layout: str           # "<vertex count>-<hash of the triangle set>"


def layout_key(n_verts, tris):
    canon = np.sort(np.asarray(tris, dtype=np.int64), axis=1)
    canon = canon[np.lexsort(canon.T[::-1])]
    return f"{n_verts}-{hashlib.blake2b(canon.tobytes(), digest_size=4).hexdigest()}"


def _pynifly():
    heads = hph("heads")
    heads.load_pynifly()
    return heads


def read_head(path, plugin, object_id):
    """The Head in the FaceGen NIF at `path`, or (None, reason)."""
    heads = _pynifly()
    nif = heads.pynifly.NifFile(str(path))
    for s in nif.shapes:
        if (s.textures or {}).get("FacegenDetail"):
            verts = heads._to_model(s.transform, s.verts)
            if verts is None:
                return None, "rotated"
            tris = np.asarray(s.tris, dtype=np.int64)
            return Head(plugin.lower(), object_id & 0xFFFFFF, s.name, verts, tris, layout_key(len(verts), tris)), None
    return None, "no head shape"


def parse_name(path):
    """(plugin, object_id) from a FaceGen file path, or None."""
    from pathlib import Path
    p = Path(path)
    try:
        return p.parent.name.lower(), int(p.stem, 16) & 0xFFFFFF
    except ValueError:
        return None
