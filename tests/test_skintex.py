"""skintex: a head naming face skin textures nothing installs takes its NPC's own head textures: the NPC's head texture
set, else its race's default face set for its sex, through a template NPC when it takes its face from one. Only the
missing skin slots change, and the head's texture slots are rewritten as planned.

    python -I tests/test_skintex.py
"""
import struct
import sys
import tempfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import heads  # noqa: E402
import skintex  # noqa: E402


def sub(typ, data):
    return typ + struct.pack("<H", len(data)) + data


def zs(s):
    return s.encode("cp1252") + b"\0"


def record(typ, fid, body, flags=0):
    if flags & skintex.COMPRESSED:
        body = struct.pack("<I", len(body)) + zlib.compress(body)
    return struct.pack("<4sIIIIHH", typ, len(body), flags, fid, 0, 44, 0) + body


def group(label, recs):
    data = b"".join(recs)
    return struct.pack("<4sI4sIII", b"GRUP", 24 + len(data), label, 0, 0, 0) + data


def plugin(path, masters, groups):
    body = sub(b"HEDR", struct.pack("<fII", 1.7, 0, 0x800))
    body += b"".join(sub(b"MAST", zs(m)) + sub(b"DATA", b"\0" * 8) for m in masters)
    Path(path).write_bytes(struct.pack("<4sIIIIHH", b"TES4", len(body), 0, 0, 0, 44, 0) + body + b"".join(groups))


def npc(female=True, race=None, ftst=None, template=None, traits=False):
    acbs = struct.pack("<I7hHhH", 1 if female else 0, 0, 0, 1, 0, 0, 100, 0, 1 if traits else 0, 0, 0)
    b = sub(b"EDID", zs("N")) + sub(b"ACBS", acbs)
    for typ, v in ((b"TPLT", template), (b"RNAM", race), (b"FTST", ftst)):
        if v is not None:
            b += sub(typ, struct.pack("<I", v))
    return b


def txst(edid, **slots):
    return sub(b"EDID", zs(edid)) + b"".join(sub(f"TX0{n[1]}".encode(), zs(p)) for n, p in sorted(slots.items()))


def race(female_set, male_set):
    """No DFTM, as vanilla Breton men: the male face sets are only listed (FTSM)."""
    return sub(b"EDID", zs("BretonRace")) + sub(b"FTSM", struct.pack("<I", male_set)) + \
        sub(b"FTSM", struct.pack("<I", 0x000202)) + sub(b"DFTF", struct.pack("<I", female_set))


def load_order(d):
    """Base.esm: a race, its default face sets and an NPC on them; Mod.esp: overrides that NPC with a head texture set
    of its own (compressed), and adds NPCs that use the race's sets or a template's."""
    d = Path(d)
    base = [
        group(b"RACE", [record(b"RACE", 0x000100, race(0x000200, 0x000201))]),
        group(b"TXST", [
            record(b"TXST", 0x000200, txst("SkinHeadFemale", t0=r"Actors\Character\Female\FemaleHead.dds",
                                           t1=r"Actors\Character\BretonFemale\FemaleHead_msn.dds",
                                           t7=r"Actors\Character\Female\FemaleHead_S.dds")),
            record(b"TXST", 0x000201, txst("SkinHeadMale", t0=r"Actors\Character\Male\MaleHead.dds")),
            record(b"TXST", 0x000202, txst("SkinHeadAge50", t0=r"Actors\Character\Female\FemaleHead.dds",
                                           t3=r"Actors\Character\Female\FemaleHeadDetail_Age50.dds"))]),
        group(b"NPC_", [record(b"NPC_", 0x000300, npc(race=0x000100))]),
    ]
    plugin(d / "Base.esm", [], base)
    mod = [
        group(b"NPC_", [
            record(b"NPC_", 0x000300, npc(race=0x000100, ftst=0x000202), flags=skintex.COMPRESSED),
            record(b"NPC_", 0x01000400, npc(female=False, race=0x000100)),
            # takes its face from 0x300 (whose own race and sets win), its own fields don't count
            record(b"NPC_", 0x01000500, npc(female=False, race=0x000999, template=0x000300, traits=True)),
            # a template it doesn't take its face from: its own record counts
            record(b"NPC_", 0x01000600, npc(race=0x000100, template=0x000300)),
        ]),
    ]
    plugin(d / "Mod.esp", ["Base.esm"], mod)
    return [("Base.esm", d / "Base.esm"), ("Mod.esp", d / "Mod.esp")]


INSTALLED = {skintex.lookup_key(p) for p in (
    r"Actors\Character\Female\FemaleHead.dds", r"Actors\Character\BretonFemale\FemaleHead_msn.dds",
    r"Actors\Character\Female\FemaleHead_S.dds", r"Actors\Character\Female\FemaleHeadDetail_Age50.dds",
    r"textures\actors\character\facegendata\facetint\base.esm\00000300.dds")}


def installed(path):
    return skintex.lookup_key(path) in INSTALLED


def test_lookup_keys_add_the_textures_folder_once():
    assert skintex.lookup_key(r"Actors/Character/Female/FemaleHead.dds") == r"textures\actors\character\female\femalehead.dds"
    assert skintex.lookup_key(r"\Data\Textures\A.dds") == r"textures\a.dds"
    assert skintex.lookup_key(r"textures\a.dds") == r"textures\a.dds"
    assert skintex.nif_path(r"Actors\A.dds") == r"textures\Actors\A.dds"
    assert skintex.nif_path(r"Textures\A.dds") == r"Textures\A.dds"


def test_the_base_games_texture_archives_count_as_installed():
    class G:
        game_data = None

        def find(self, key):
            return "loose" if key == r"textures\loose.dds" else None

        def find_archived(self, key):
            return None

    inst = skintex.Installed(G(), base={r"textures\actors\character\male\blankdetailmap.dds"})
    assert inst(r"textures\Actors\Character\Male\BlankDetailmap.dds") and inst(r"Loose.dds")
    assert not inst(r"textures\actors\character\bretonfemale\femalehead.dds")
    assert skintex.base_texture_files(G()) == set()          # no Data folder: nothing, no error


def test_face_sets_come_from_the_record_then_the_race_then_through_a_template():
    with tempfile.TemporaryDirectory() as d:
        rec = skintex.Records(load_order(d), workers=2)
        own = rec.face_sets(("base.esm", 0x300))            # Mod.esp's compressed override wins, with its FTST
        assert [e for e, _ in own] == ["SkinHeadAge50", "SkinHeadFemale"]
        assert own[0][1][3] == r"textures\Actors\Character\Female\FemaleHeadDetail_Age50.dds"
        assert [e for e, _ in rec.face_sets(("mod.esp", 0x400))] == ["SkinHeadMale"]     # male: the race's first FTSM
        assert [e for e, _ in rec.face_sets(("mod.esp", 0x500))] == ["SkinHeadAge50", "SkinHeadFemale"]
        assert [e for e, _ in rec.face_sets(("mod.esp", 0x600))] == ["SkinHeadFemale"]
        assert rec.face_sets(("mod.esp", 0x999)) == []
        # the same on one thread
        assert skintex.Records(load_order(d), workers=1).win == rec.win


def test_only_missing_skin_slots_change():
    tex = {0: r"textures\actors\character\bretonfemale\femalehead.dds",
           1: r"textures\Actors\Character\BretonFemale\FemaleHead_msn.dds",
           6: r"textures\gone\tint.dds",                          # the tint is never touched, even when missing
           7: r"textures\actors\character\bretonfemale\femalehead_s.dds",
           3: r"textures\nowhere\detail.dds"}
    with tempfile.TemporaryDirectory() as d:
        order = load_order(d)
        reads = []

        def records():
            reads.append(1)
            return skintex.Records(order)

        fixes = skintex.plan({r"x\base.esm\00000300.nif": tex, r"x\base.esm\00000301.nif": {1: tex[1]}},
                             lambda k: ("base.esm", int(k[-12:-4], 16)), installed, records)
    assert list(fixes) == [r"x\base.esm\00000300.nif"]           # the other head names nothing missing
    f = fixes[r"x\base.esm\00000300.nif"]
    assert f["textures"] == {0: r"textures\Actors\Character\Female\FemaleHead.dds",
                             3: r"textures\Actors\Character\Female\FemaleHeadDetail_Age50.dds",
                             7: r"textures\Actors\Character\Female\FemaleHead_S.dds"}
    assert f["from"] == ["SkinHeadAge50", "SkinHeadFemale"] and not f["unfixed"]
    assert reads == [1]
    assert "now textures\\Actors\\Character\\Female\\FemaleHead.dds" in skintex.detail(f)
    # nothing missing: the plugins aren't even read
    assert skintex.plan({"k": {1: tex[1]}}, lambda k: None, installed, lambda: 1 / 0) == {}


def test_a_slot_with_no_installed_replacement_is_left_and_reported():
    with tempfile.TemporaryDirectory() as d:
        fixes = skintex.plan({r"x\mod.esp\00000400.nif": {0: r"textures\gone.dds", 2: r"textures\gone_sk.dds"}},
                             lambda k: ("mod.esp", 0x400), installed, skintex.Records(load_order(d)))
    f = fixes[r"x\mod.esp\00000400.nif"]
    # SkinHeadMale's diffuse isn't installed either, and it has no subsurface slot
    assert f["textures"] == {} and f["unfixed"] == {0: r"textures\gone.dds", 2: r"textures\gone_sk.dds"}
    assert "no texture set of the NPC has them" in skintex.detail(f)


def test_the_head_shape_gets_the_new_slots():
    heads.load_pynifly()
    pyn = heads.pynifly
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        f = pyn.NifFile()
        f.initialize("SKYRIMSE", str(d / "a.nif"))
        s = f.createShapeFromData("Head", [(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)], [(0, 0), (1, 0), (0, 1)],
                                  None)
        heads.set_textures(f, s, {0: r"textures\race\head.dds", 6: r"textures\tint.dds", 7: r"textures\race\head_s.dds"})
        f.save()
        src = pyn.NifFile(str(d / "a.nif"))
        g = pyn.NifFile()
        g.initialize("SKYRIMSE", str(d / "b.nif"))
        heads.copy_shape(g, src.shapes[0], g.rootNode, textures={0: r"textures\Female\FemaleHead.dds"})
        g.save()
        b = pyn.NifFile(str(d / "b.nif"))
        got = [heads._read_slot(b, b.shapes[0], i) for i in range(8)]
    assert got[0] == r"textures\Female\FemaleHead.dds" and got[6] == r"textures\tint.dds"
    assert got[7] == r"textures\race\head_s.dds"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
