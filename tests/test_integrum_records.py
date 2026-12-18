"""The built-in NPC record reader (integrum.records) on plugins written here: the winner is the last plugin in load
order, compressed and deleted records, masters spelled in another case, template use, race and voice editor IDs,
and the same answer on any number of threads.

    python -I tests/test_integrum_records.py
"""
import struct
import sys
import tempfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from integrum import records  # noqa: E402


def sub(typ, data):
    return typ + struct.pack("<H", len(data)) + data


def zs(s):
    return s.encode("cp1252") + b"\0"


def record(typ, fid, body, flags=0):
    if flags & records.COMPRESSED:
        body = struct.pack("<I", len(body)) + zlib.compress(body)
    return struct.pack("<4sIIIIHH", typ, len(body), flags, fid, 0, 44, 0) + body


def group(label, recs):
    data = b"".join(recs)
    return struct.pack("<4sI4sIII", b"GRUP", 24 + len(data), label, 0, 0, 0) + data


def plugin(path, masters, groups):
    hedr = sub(b"HEDR", struct.pack("<fII", 1.7, 0, 0x800))
    body = hedr + b"".join(sub(b"MAST", zs(m)) + sub(b"DATA", b"\0" * 8) for m in masters)
    tes4 = struct.pack("<4sIIIIHH", b"TES4", len(body), 0, 0, 0, 44, 0) + body
    Path(path).write_bytes(tes4 + b"".join(groups))


def npc(edid, female=False, race=None, voice=None, weight=None, template=None, traits=False):
    acbs = struct.pack("<I7hHhH", 1 if female else 0, 0, 0, 1, 0, 0, 100, 0, 1 if traits else 0, 0, 0)
    b = sub(b"EDID", zs(edid)) + sub(b"ACBS", acbs)
    if template is not None:
        b += sub(b"TPLT", struct.pack("<I", template))
    if race is not None:
        b += sub(b"RNAM", struct.pack("<I", race))
    if voice is not None:
        b += sub(b"VTCK", struct.pack("<I", voice))
    if weight is not None:
        b += sub(b"NAM7", struct.pack("<f", weight))
    return b


def make(d):
    d = Path(d)
    base = [
        record(b"NPC_", 0x000100, npc("Alva", True, race=0x000A00, voice=0x000B00, weight=30.0)),
        record(b"NPC_", 0x000101, npc("Bjorn", race=0x000A00, weight=80.0), records.COMPRESSED),
        record(b"NPC_", 0x000102, npc("Copy", race=0x000A00, template=0x000100, traits=True)),
        record(b"NPC_", 0x000103, npc("NoTraits", race=0x000A00, template=0x000100, traits=False)),
        record(b"NPC_", 0x000104, npc("Gone", race=0x000A00)),
    ]
    plugin(d / "Base.esm", [], [
        group(b"RACE", [record(b"RACE", 0x000A00, sub(b"EDID", zs("NordRace")))]),
        group(b"NPC_", base),
        group(b"VTYP", [record(b"VTYP", 0x000B00, sub(b"EDID", zs("FemaleYoungEager")))]),
    ])
    # the override names its master in another case; it changes Alva, deletes Gone, adds a race and an NPC of its own
    plugin(d / "Patch.esp", ["BASE.ESM"], [
        group(b"RACE", [record(b"RACE", 0x01000A01, sub(b"EDID", zs("NordRaceVampire")))]),
        group(b"NPC_", [
            record(b"NPC_", 0x000100, npc("Alva", True, race=0x01000A01, voice=0x000B00, weight=55.0)),
            record(b"NPC_", 0x000104, b"", records.DELETED),
            record(b"NPC_", 0x01000800, npc("Newcomer", True, race=0x000A00)),
        ]),
    ])
    return [("Base.esm", d / "Base.esm"), ("Patch.esp", d / "Patch.esp")]


def test_winners_and_fields():
    with tempfile.TemporaryDirectory() as d:
        plugins = make(d)
        got = records.npcs_from(plugins, workers=1)
        assert set(got) == {("base.esm", 0x100), ("base.esm", 0x101), ("base.esm", 0x102), ("base.esm", 0x103),
                            ("patch.esp", 0x800)}
        alva = got[("base.esm", 0x100)]
        assert alva.form == "Base.esm:000100" and alva.female and alva.weight == 55.0       # the patch wins
        assert alva.race == "NordRaceVampire" and alva.voice == "FemaleYoungEager"
        bjorn = got[("base.esm", 0x101)]
        assert bjorn.edid == "Bjorn" and not bjorn.female and bjorn.weight == 80.0 and bjorn.race == "NordRace"
        assert bjorn.voice == "" and not bjorn.has_template
        assert got[("base.esm", 0x102)].has_template                   # TPLT and Use Traits
        assert not got[("base.esm", 0x103)].has_template               # TPLT without Use Traits
        new = got[("patch.esp", 0x800)]
        assert new.form == "Patch.esp:000800" and new.race == "NordRace" and new.weight is None



def test_skins_and_their_armor_slots():
    """WNAM: a skin armor of its own, or "" for none or the race's own skin set again; skin_armor_slots reads the
    biped slots of the armor's addons (BOD2, and the older BODT)."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        race = sub(b"EDID", zs("NordRace")) + sub(b"WNAM", struct.pack("<I", 0x000D64))

        def skinned(edid, skin):
            return npc(edid, True, race=0x000A00) + (sub(b"WNAM", struct.pack("<I", skin)) if skin else b"")
        plugin(d / "Base.esm", [], [
            group(b"RACE", [record(b"RACE", 0x000A00, race)]),
            group(b"NPC_", [record(b"NPC_", 0x100, skinned("Own", 0x900)), record(b"NPC_", 0x101,
                            skinned("Race", 0xD64)), record(b"NPC_", 0x102, skinned("None", 0))]),
            group(b"ARMO", [record(b"ARMO", 0x900, sub(b"MODL", struct.pack("<I", 0x910)) +
                                   sub(b"MODL", struct.pack("<I", 0x911))),
                            record(b"ARMO", 0xD64, sub(b"MODL", struct.pack("<I", 0x912)))]),
            group(b"ARMA", [record(b"ARMA", 0x910, sub(b"BOD2", struct.pack("<II", 1 << 2, 0))),     # 32 body
                            record(b"ARMA", 0x911, sub(b"BOD2", struct.pack("<II", (1 << 1) | (1 << 11), 0))),
                            record(b"ARMA", 0x912, sub(b"BODT", struct.pack("<III", (1 << 3) | (1 << 7), 0, 0)))]),
        ])
        plugins = [("Base.esm", d / "Base.esm")]
        got = records.npcs_from(plugins, workers=1)
        assert got[("base.esm", 0x100)].skin == "Base.esm:000900"
        assert got[("base.esm", 0x101)].skin == ""                       # the race's own skin, set again
        assert got[("base.esm", 0x102)].skin == ""
        slots = records.skin_armor_slots(plugins, ["Base.esm:000900", "Base.esm:000D64", "Base.esm:000999"], 1)
        assert slots == {"Base.esm:000900": {32, 31, 41}, "Base.esm:000D64": {33, 37}}   # a wig on the first


def test_thread_count_does_not_matter():
    with tempfile.TemporaryDirectory() as d:
        plugins = make(d)
        assert records.npcs_from(plugins, workers=1) == records.npcs_from(plugins, workers=8)


def test_missing_and_foreign_files():
    with tempfile.TemporaryDirectory() as d:
        plugins = make(d)
        junk = Path(d) / "Junk.esp"
        junk.write_bytes(b"not a plugin")
        got = records.npcs_from(plugins + [("Junk.esp", junk), ("Gone.esp", None)], workers=2)
        assert len(got) == 5


def test_damaged_plugin_and_record_are_named_and_left_out():
    with tempfile.TemporaryDirectory() as d:
        plugins = make(d)
        bad = Path(d) / "Bad.esp"
        broken = record(b"NPC_", 0x000101, npc("Bjorn", race=0x000A00), records.COMPRESSED)
        broken = broken[:-6]                                       # the zlib stream cut short
        hdr = struct.pack("<4sIIIIHH", b"NPC_", len(broken) - 24, records.COMPRESSED, 0x000101, 0, 44, 0)
        plugin(bad, ["Base.esm"], [group(b"NPC_", [hdr + broken[24:]])])
        unreadable = Path(d) / "Locked.esp"
        unreadable.mkdir()                                         # opening a folder fails like a locked file
        said = []
        got = records.npcs_from(plugins + [("Bad.esp", bad), ("Locked.esp", unreadable)], workers=2, log=said.append)
        assert ("base.esm", 0x101) not in got and len(got) == 4    # Bad.esp won Bjorn with a damaged copy
        assert any("Bad.esp" in s for s in said) and any("Locked.esp" in s for s in said), said


def test_cli_still_takes_skqe_and_mapping_needs_a_game():
    import contextlib
    import io
    import corpus_integrum
    assert corpus_integrum.parser().parse_args(["survey", "--skqe", "x.db"]).skqe == Path("x.db")
    with tempfile.TemporaryDirectory() as d:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            rc = corpus_integrum.main(["mapping", "--work", d, "--skqe", "x.db", "--accept-personal-use"])
        assert rc == 3, rc
        assert "--skqe" in err.getvalue() and "--mo2" in err.getvalue()


def test_paint_levels_from_tint_layers():
    """Paint is read from the NPC's tint layers that use one of its race's paint masks, for its own sex; a traits
    template's layers stand in for its own; no layers means the record can't tell."""
    def mask(i, kind):
        return sub(b"TINI", struct.pack("<H", i)) + sub(b"TINT", zs(f"m{i}.dds")) + sub(b"TINP", struct.pack("<H", kind))

    def layers(*pairs):
        return b"".join(sub(b"TINI", struct.pack("<H", i)) + sub(b"TINC", bytes(4)) + sub(b"TINV", struct.pack("<i", v))
                        for i, v in pairs)

    race = (sub(b"EDID", zs("NordRace")) + sub(b"MNAM", b"") + sub(b"FNAM", b"") + sub(b"NAM0", b"")
            + sub(b"MNAM", b"") + mask(1, 2) + mask(5, 7)                 # men: paint is mask 5
            + sub(b"FNAM", b"") + mask(1, 2) + mask(44, 7) + mask(45, 7))  # women: paint is 44 and 45
    npcs = [
        record(b"NPC_", 0x100, npc("Narri", True, 0x50) + layers((1, 80), (44, 0), (45, 0))),
        record(b"NPC_", 0x101, npc("Warrior", True, 0x50) + layers((1, 80), (45, 60))),
        record(b"NPC_", 0x102, npc("Man", False, 0x50) + layers((44, 90), (5, 10))),  # 44 isn't paint for men
        record(b"NPC_", 0x103, npc("NoLayers", True, 0x50)),
        record(b"NPC_", 0x104, npc("Copy", True, 0x50, template=0x101, traits=True) + layers((1, 50))),
        record(b"NPC_", 0x105, npc("Loop", True, 0x50, template=0x105, traits=True)),
    ]
    with tempfile.TemporaryDirectory() as d:
        plugin(Path(d) / "S.esm", [], [group(b"RACE", [record(b"RACE", 0x50, race)]), group(b"NPC_", npcs)])
        got = records.paint_levels([("S.esm", str(Path(d) / "S.esm"))],
                                   [f"S.esm:000{i:03X}" for i in range(0x100, 0x106)] + ["S.esm:000999"], workers=1)
    assert got == {"S.esm:000100": 0.0, "S.esm:000101": 0.6, "S.esm:000102": 0.1, "S.esm:000103": None,
                   "S.esm:000104": 0.6, "S.esm:000105": None, "S.esm:000999": None}, got


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
