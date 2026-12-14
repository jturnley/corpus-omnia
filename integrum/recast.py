"""Corpus heads from a Recast face pack (Recast, Nexus 186025), such as Visions NPCs Recasted (Nexus 109529).

A Recast pack doesn't override vanilla NPC records. It ships its own clone NPCs in its own plugin, with FaceGen keyed to
that plugin, and Recast patches (SKSE\\Plugins\\Recast\\Patches\\**\\*.toml) that give a vanilla NPC its clone's face at
runtime:

    [[npcs]]
    target = "AelaTheHuntress"      # editor ID of the NPC whose face is replaced
    face   = "CSV_Aela_Clone"       # editor ID of the clone in the pack's plugin

The pack is read from a folder (an extracted download or an MO2 mod folder) and nothing is installed. Its heads on
HPH's layout are carried onto HPH+ with Corpus Renovatum's own women's fit (heads.HPHPlus), measured from the stock HPH
head, so a pack's custom head part shape is kept in the face.
"""
import struct
import tomllib
import zlib
from pathlib import Path

import numpy as np

from .shared import hph

COMPRESSED = 0x00040000


def read_patches(pack_dir):
    """[(target editor ID, face editor ID)] from every Recast patch in the pack."""
    out = []
    for p in sorted(Path(pack_dir).glob("SKSE/Plugins/Recast/Patches/**/*.toml")):
        with open(p, "rb") as f:
            data = tomllib.load(f)
        for e in data.get("npcs", []):
            if e.get("target") and e.get("face"):
                out.append((e["target"], e["face"]))
    return out


def plugin_editor_ids(esp):
    """{editor ID: object id} of the NPC_ records the plugin itself defines (not its overrides)."""
    npcs = hph("npcs")
    headparts = hph("headparts")
    masters, recs = npcs._npc_records(esp)
    out = {}
    for fid, header, body in recs:
        if fid >> 24 != len(masters):            # an override of a master's record
            continue
        flags = struct.unpack_from("<I", header, 8)[0]
        if flags & COMPRESSED:
            body = zlib.decompress(body[4:])
        for t, v in headparts._subrecords(body):
            if t == b"EDID":
                out[headparts._zstr(v)] = fid & 0xFFFFFF
                break
    return out


class HPHToHPHP:
    """Women's HPH FaceGen heads onto HPH+ (heads.HPHPlus, the fit Corpus Renovatum uses)."""

    def __init__(self, hphp_nif, predator_nif):
        heads = hph("heads")
        heads.load_pynifly()
        self.heads = heads
        self.hp = heads.HPHPlus(hphp_nif, heads.load_predator(predator_nif))

    def convert(self, facegen_nif):
        nif = self.heads.pynifly.NifFile(str(facegen_nif))
        head, _ = self.heads.find_head(nif, [self.hp.hph])
        if head is None:
            return None, "not an HPH head"
        return self.hp.sculpt(head.verts, self.hp.hph.verts), None


def pack_heads(pack_dir, esp_name):
    """[(target editor ID, face editor ID, FaceGen path or None)] for every patch entry."""
    pack_dir = Path(pack_dir)
    ids = plugin_editor_ids(pack_dir / esp_name)
    facegeom = pack_dir / "meshes" / "actors" / "character" / "FaceGenData" / "FaceGeom" / esp_name
    out = []
    for target, face in read_patches(pack_dir):
        oid = ids.get(face)
        path = facegeom / f"{oid:08X}.nif" if oid is not None else None
        out.append((target, face, path if path and path.is_file() else None))
    return out
