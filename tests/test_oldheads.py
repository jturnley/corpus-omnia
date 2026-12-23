"""oldheads: a FaceGen head saved in Skyrim LE's format is written again in SE's, with its shapes unchanged; SE heads are
left alone, and runs after the first redo only what changed.

    python -I tests/test_oldheads.py
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gamefiles  # noqa: E402
import heads  # noqa: E402
import oldheads  # noqa: E402
from skinout import RunStopped  # noqa: E402

REL = r"meshes\actors\character\facegendata\facegeom\npcs.esp\00000801.nif"
REL_SE = r"meshes\actors\character\facegendata\facegeom\npcs.esp\00000802.nif"


def _head(path, game):
    """A small FaceGen-like head: a partitioned head shape and an eye on a plain skin instance, skinned to the head
    bone, with a texture and a root string."""
    heads.load_pynifly()
    pyn = heads.pynifly
    path.parent.mkdir(parents=True, exist_ok=True)
    f = pyn.NifFile()
    f.initialize(game, str(path), root_type="BSFadeNode", root_name="00000801")
    verts = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)]
    tris = [(0, 1, 2), (1, 3, 2)]
    uvs = [(0, 0), (1, 0), (0, 1), (1, 1)]
    for name, partitioned in (("MaleHeadNord", True), ("MaleEyesNord", False)):
        s = f.createShapeFromData(name, verts, tris, uvs, None)
        heads.set_textures(f, s, {0: r"textures\actors\character\male\malehead.dds"})
        s.skin()
        s.add_bone(heads.HEAD_BONE)
        s.setShapeWeights(heads.HEAD_BONE, [(i, 1.0) for i in range(len(verts))])
        if partitioned:
            s.set_partitions([pyn.SkyPartition(part_id=230, flags=257, name="SBP_230_HEAD")], [0, 0])
        else:
            s.demote_skin_instance()
    pyn.NiStringExtraData.New(f, name="HDT Skinned Mesh Physics Object", string_value="x.xml", parent=f.rootNode)
    f.save()
    return path


def _stream(path):
    return heads.nif_stream(path.read_bytes()[:oldheads.HEADER])


def test_the_header_tells_le_from_se():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assert _stream(_head(d / "le.nif", "SKYRIM")) == heads.LE_STREAM
        assert _stream(_head(d / "se.nif", "SKYRIMSE")) == heads.SE_STREAM
    assert heads.nif_stream(b"not a nif") is None
    assert oldheads.kind_of(b"Gamebryo File Format, Version 20.2.0.7\n" + bytes(20)) == "other"


def test_an_le_head_is_rewritten_as_se_with_its_shapes_unchanged():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        src = _head(d / "le.nif", "SKYRIM")
        assert [s.blockname for s in heads.pynifly.NifFile(str(src)).shapes] == ["NiTriShape"] * 2
        names = heads.rewrite_se(src, d / "se.nif")
        assert names == ["MaleHeadNord", "MaleEyesNord"]
        assert _stream(d / "se.nif") == heads.SE_STREAM
        out = heads.pynifly.NifFile(str(d / "se.nif"))
        assert [s.blockname for s in out.shapes] == ["BSDynamicTriShape"] * 2
        assert [s.skin_instance_name for s in out.shapes] == ["BSDismemberSkinInstance", "NiSkinInstance"]
        assert [(e.name, e.string_data) for e in out.rootNode.extra_data()] == [
            ("HDT Skinned Mesh Physics Object", "x.xml")]
        assert heads.same_shapes(src, d / "se.nif") == []


def _setup(d):
    mod = d / "NPC Mod"
    _head(mod / REL, "SKYRIM")
    _head(mod / REL_SE, "SKYRIMSE")
    return gamefiles.GameFiles(roots=[("NPC Mod", mod)]), mod


def _run(g, out, **kw):
    lines = []
    c = oldheads.run(g, out, workers=1, log=lines.append, **kw)
    return c, lines


def test_only_old_heads_are_written_and_a_second_run_keeps_them():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        g, mod = _setup(d)
        out = d / "out"
        c, lines = _run(g, out)
        assert c["converted"] == 1 and c["old"] == 1 and not c["failed"]
        assert (out / REL).is_file() and not (out / REL_SE).exists()
        assert _stream(out / REL) == heads.SE_STREAM
        assert "  1 head from NPC Mod" in lines
        man = json.loads((out / oldheads.MANIFEST).read_text(encoding="utf-8"))
        assert man["files"][REL.lower()]["status"] == "written" and man["files"][REL_SE.lower()]["status"] == "se"
        c, _ = _run(g, out)
        assert c["converted"] == 0 and c["kept"] == 1
        # the mod now ships the head in SE's format: the output's copy goes
        _head(mod / REL, "SKYRIMSE")
        c, _ = _run(g, out)
        assert c["converted"] == 0 and c["removed"] == 1 and not (out / REL).exists()


def test_a_dry_run_writes_nothing():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        g, _ = _setup(d)
        c, lines = _run(g, d / "out", dry_run=True)
        assert c["old"] == 1 and not (d / "out").exists()
        assert "This was a dry run, so nothing was written." in lines


def test_a_foreign_folder_is_refused():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        g, _ = _setup(d)
        (d / "out").mkdir()
        (d / "out" / "readme.txt").write_text("someone else's", encoding="utf-8")
        try:
            _run(g, d / "out")
            assert False, "should have refused"
        except RunStopped:
            pass
        assert sorted(p.name for p in (d / "out").iterdir()) == ["readme.txt"]


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
