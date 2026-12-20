"""neckseam: a head and a body (two cylinders meeting at a ring) whose normal maps disagree at the neck meet after a
run, the maps are changed only near the neck, and runs after the first redo only what changed.

    python -I tests/test_neckseam.py
"""
import json
import os
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ddsblocks  # noqa: E402
import neckseam as ns  # noqa: E402

R = 5.0          # the neck's radius
SEG = 48         # vertices around it
SIZE = 128       # texture size


def _cylinder(z0, z1, rings, v0, v1):
    """An open cylinder from z0 to z1, UVs u around (0..1, with a seam) and v from v0 (at z0) to v1 (at z1)."""
    V, uv = [], []
    for i in range(rings + 1):
        z = z0 + (z1 - z0) * i / rings
        for k in range(SEG + 1):
            a = 2 * np.pi * k / SEG
            V.append((R * np.cos(a), R * np.sin(a), z))
            uv.append((k / SEG, v0 + (v1 - v0) * i / rings))
    T = []
    row = SEG + 1
    for i in range(rings):
        for k in range(SEG):
            a, b, c, d = i * row + k, i * row + k + 1, (i + 1) * row + k, (i + 1) * row + k + 1
            T += [(a, b, d), (a, d, c)]
    return ns.Mesh(np.array(V), np.array(T), np.array(uv))


def _meshes():
    head = _cylinder(100.0, 110.0, 10, 0.9, 0.1)          # the neck edge at the bottom, v = 0.9
    body = _cylinder(90.0, 100.0, 10, 0.9, 0.1)           # the neck edge at the top, v = 0.1
    return head, body


def _map(tilt_deg, edge_v, sign):
    """A normal map of the cylinder's outward normals tilted up or down by tilt_deg (more near the neck edge, as a
    skin made for another neck would be), as a BC7 DDS with mips."""
    levels = []
    n = SIZE
    while n >= 4:
        y, x = (np.mgrid[0:n, 0:n] + 0.5) / n
        a = 2 * np.pi * x
        tilt = np.radians(tilt_deg) * np.clip(1 - np.abs(y - edge_v) / 0.4, 0, 1)
        nrm = np.stack([np.cos(a) * np.cos(tilt), np.sin(a) * np.cos(tilt), sign * np.sin(tilt)], -1)
        rgb = ns.to_rgb(nrm)
        img = np.concatenate([rgb, np.ones((n, n, 1))], -1)
        levels.append(np.clip(np.rint(img * 255), 0, 255).astype(np.uint8))
        n //= 2
    head = bytearray(128)
    head[:4] = b"DDS "
    struct.pack_into("<7I", head, 4, 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000, SIZE, SIZE, 0, 0, len(levels))
    struct.pack_into("<2I4s", head, 76, 32, 0x4, b"DX10")
    struct.pack_into("<I", head, 108, 0x1000 | 0x400000 | 0x8)
    head += struct.pack("<5I", 98, 3, 0, 1, 0)
    return bytes(head) + b"".join(ddsblocks.encode_blocks(lv, "bc7").tobytes() for lv in levels)


SETTINGS = dict(ns.SETTINGS, step=0.2, pad=4 * 2048 // SIZE, min_level=8)


def _setup(d):
    """Two skins' head and body maps as loose files, and the functions that point neckseam at them."""
    src = Path(d) / "src"
    files = {
        r"textures\actors\character\female\femalehead_msn.dds": _map(20, 0.9, -1),
        r"textures\actors\character\female\femalebody_1_msn.dds": _map(10, 0.1, 1),
        r"textures\oskin\pack\textures\actors\character\female\femalehead_msn.dds": _map(5, 0.9, 1),
        # an OSkin pack holding a copy of the plain head map
        r"textures\oskin\copy\textures\actors\character\female\femalehead_msn.dds": _map(20, 0.9, -1),
    }
    for rel, data in files.items():
        p = src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    head, body = _meshes()
    he, be, _ = ns.make_edges(head, [body, body], SETTINGS)
    patch = {"SETTINGS": SETTINGS,
             "load_meshes": lambda g, log: ({"female head": head, "female body": body},
                                            {"female head": he, "female body": be}, {"female": ["test"]}),
             "find_maps": lambda g, skip_roots=(): {rel.lower(): ("Skin", src / rel)
                                                    for rel in files if (src / rel).exists()}}
    return src, head, body, he, be, _Patch(patch)


class _Patch:
    """Swap neckseam's functions (and its SETTINGS) for the test's while it runs."""

    def __init__(self, new):
        self.new, self.saved = new, {}

    def __enter__(self):
        for k, v in self.new.items():
            self.saved[k] = getattr(ns, k)
            setattr(ns, k, v)
        return self

    def __exit__(self, *a):
        for k, v in self.saved.items():
            setattr(ns, k, v)


def _run(out, **kw):
    return ns.run(None, out, workers=1, log=lambda *a: None, **kw)


def _at_edge(path, mesh, edge, highest):
    """The map's normals sampled at the mesh's neck edge vertices, and the target there (angles in degrees)."""
    d = ddsblocks.DDS(Path(path).read_bytes())
    bw, bh = d.blocks(0)
    img = d.region(0, 0, 0, bw, bh)[..., :3]
    lp = ns.neck_loop(mesh.V, mesh.T, highest)
    uv = mesh.uv[lp]
    x = np.clip((uv[:, 0] * SIZE).astype(int), 0, SIZE - 1)
    y = np.clip((uv[:, 1] * SIZE).astype(int), 0, SIZE - 1)
    n = ns.to_model(img[y, x])
    from scipy.spatial import cKDTree
    t = edge.target[cKDTree(edge.pts).query(mesh.V[lp])[1]]
    return np.degrees(np.arccos(np.clip((n * t).sum(1), -1, 1)))


def test_the_target_is_the_necks_own_normal():
    head, body = _meshes()
    he, be, gap = ns.make_edges(head, [body, body], SETTINGS)
    assert gap < 1e-6
    radial = ns._unit(he.pts * [1, 1, 0])
    ang = np.degrees(np.arccos(np.clip((he.target * radial).sum(1), -1, 1)))
    assert ang.max() < 1.0
    assert np.allclose(be.target, he.target[[np.argmin(np.linalg.norm(he.pts - p, axis=1)) for p in be.pts]])


def test_maps_meet_the_target_at_the_neck_and_keep_the_rest():
    with tempfile.TemporaryDirectory() as d:
        src, head, body, he, be, patch = _setup(d)
        out = Path(d) / "out"
        with patch:
            c = _run(out)
        assert c["rebuilt"] == 3 and c["linked"] == 1 and c["removed"] == 0
        h = out / r"textures\actors\character\female\femalehead_msn.dds"
        b = out / r"textures\actors\character\female\femalebody_1_msn.dds"
        before = _at_edge(src / r"textures\actors\character\female\femalehead_msn.dds", head, he, False)
        assert np.median(before) > 15
        assert np.median(_at_edge(h, head, he, False)) < 2.0
        assert np.median(_at_edge(b, body, be, True)) < 2.0
        # far from the neck (the top of the head, v near 0.1), every block is as it was
        old = ddsblocks.DDS((src / r"textures\actors\character\female\femalehead_msn.dds").read_bytes())
        new = ddsblocks.DDS(h.read_bytes())
        o0, w, _ = old.levels[0]
        top = slice(o0, o0 + (w // 4) * 8 * 16)             # the first 8 block rows: v below 0.25
        assert old.data[top] == new.data[top]
        # the copy shares the file
        cp = out / r"textures\oskin\copy\textures\actors\character\female\femalehead_msn.dds"
        assert os.path.samefile(cp, h)


def test_a_second_run_redoes_only_what_changed():
    with tempfile.TemporaryDirectory() as d:
        src, head, body, he, be, patch = _setup(d)
        patch.__enter__()
        out = Path(d) / "out"
        _run(out)
        c = _run(out)
        assert c["rebuilt"] == 0 and c["kept"] == 4 and c["removed"] == 0
        # one skin changes, one is removed
        pack = src / r"textures\oskin\pack\textures\actors\character\female\femalehead_msn.dds"
        pack.write_bytes(_map(12, 0.9, 1))
        os.utime(pack, (1, 1))
        (src / r"textures\actors\character\female\femalebody_1_msn.dds").unlink()
        c = _run(out)
        assert c["rebuilt"] == 1 and c["kept"] == 2 and c["removed"] == 1
        assert not (out / r"textures\actors\character\female\femalebody_1_msn.dds").exists()
        inc = {p.relative_to(out): p.read_bytes() for p in out.rglob("*.dds")}
        man = json.loads((out / ns.MANIFEST).read_text(encoding="utf-8"))
        # a full run leaves exactly the same files
        c = _run(out, full=True)
        assert c["rebuilt"] == 2 and c["linked"] == 1
        full = {p.relative_to(out): p.read_bytes() for p in out.rglob("*.dds")}
        assert inc == full
        man2 = json.loads((out / ns.MANIFEST).read_text(encoding="utf-8"))
        strip = lambda m: {k: {x: y for x, y in v.items() if x not in ("out",)} for k, v in m["files"].items()}  # noqa: E731
        assert strip(man) == strip(man2)
        patch.__exit__()


def test_a_touched_skin_is_kept_and_a_foreign_folder_is_refused():
    with tempfile.TemporaryDirectory() as d:
        src, head, body, he, be, patch = _setup(d)
        with patch:
            out = Path(d) / "out"
            _run(out)
            first = {p.relative_to(out): p.read_bytes() for p in out.rglob("*.dds")}
            for f in src.rglob("*.dds"):
                os.utime(f, (5, 5))                      # same content, new date
            c = _run(out)
            assert c["rebuilt"] == 0 and c["kept"] == 4, c
            assert first == {p.relative_to(out): p.read_bytes() for p in out.rglob("*.dds")}
            other = Path(d) / "other"
            (other / "textures").mkdir(parents=True)
            (other / "textures" / "mine.dds").write_bytes(b"x")
            try:
                _run(other)
                raise AssertionError("a folder that isn't the step's was used")
            except ns.RunStopped:
                pass
            assert (other / "textures" / "mine.dds").read_bytes() == b"x"
            empty = Path(d) / "new"
            empty.mkdir()
            (empty / "meta.ini").write_text("[General]\n")      # MO2's note in a mod it made
            assert _run(empty)["rebuilt"] == 3


def test_a_map_that_cant_be_read_fails_alone():
    with tempfile.TemporaryDirectory() as d:
        src, head, body, he, be, patch = _setup(d)
        maps = patch.new["find_maps"](None)
        bad = r"textures\oskin\pack\textures\actors\character\female\femalehead_msn.dds"
        junk = Path(d) / "junk.bsa"
        junk.write_bytes(b"BSA\0" + bytes(200))          # an archive that can't be read
        maps[bad] = ("Skin", (junk, "x"))
        patch.new["find_maps"] = lambda g, skip_roots=(): maps
        with patch:
            out = Path(d) / "out"
            c = _run(out)
            assert c["failed"] == 1 and c["rebuilt"] == 2, c
            man = json.loads((out / ns.MANIFEST).read_text(encoding="utf-8"))
            assert bad not in man["files"]


def test_kinds():
    assert ns.kind_of(r"textures\actors\character\female\femalehead_msn.dds") == "female head"
    assert ns.kind_of(r"textures\actors\character\RSV\bretonfemale\femalebody_1_msn.dds") == "female body"
    assert ns.kind_of(r"textures\oskin\x\textures\actors\character\male\malebody_1_msn.dds") == "male body"
    assert ns.kind_of(r"textures\actors\character\maleold\maleheadvampire_msn.dds") == "male head"
    assert ns.kind_of(r"textures\actors\character\khajiitfemale\femalebody_1_msn.dds") is None
    assert ns.kind_of(r"textures\actors\character\female\femalehands_1_msn.dds") is None
    assert ns.kind_of(r"textures\actors\character\female\femalehead.dds") is None


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
