"""Bake's --skin: which corpus mod's skin the heads follow, which NPCs get it, and the SkyPatcher INI."""
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from integrum import skin  # noqa: E402
from integrum.records import Npc  # noqa: E402


def _npc(form, skin_form=""):
    return Npc(form, "", True, "NordRace", "", False, 50.0, skin_form)


def _npcs(*items):
    return {skin.npc_key(n.form): n for n in items}


def test_the_largest_contributor_and_one_named():
    heads = {"B mod": [1, 2], "A mod": [1, 2], "C": [1]}
    assert skin.contributor(heads, skin.LARGEST) == "A mod"        # a tie goes by name
    assert skin.contributor(heads, " c ") == "C"
    assert skin.contributor(heads, "nope") is None
    assert skin.contributor({}, skin.LARGEST) is None


def test_each_sex_follows_its_own_mod():
    """With women from one mod and men from another, largest picks each sex's own; the report and INI name both."""
    import io
    from contextlib import redirect_stdout
    import integrum.bake as bk
    heads = {"Women": [("Skyrim.esm:000001", "NordRace", "F", "a.nif")] * 3,
             "Men": [("Skyrim.esm:000002", "NordRace", "M", "b.nif")] * 2,
             "Both": [("Skyrim.esm:000003", "NordRace", "F", "c.nif"), ("Skyrim.esm:000004", "NordRace", "M", "d.nif")]}
    real = skin.corpus_heads, skin.plan, skin.rsv_ignored
    seen = []
    skin.corpus_heads = lambda d: heads
    skin.plan = lambda rows, *a, **k: seen.append(sorted({r[0] for r in rows})) or {}
    import integrum.records as records
    real_rec = records.load_npcs, records.skin_armor_slots
    records.load_npcs, records.skin_armor_slots = (lambda g, w=None: {}), (lambda *a: {})
    try:
        g = SimpleNamespace(plugins=[])
        args = SimpleNamespace(workers=1)
        mods, *_ = bk._skin_plan(args, Path("."), g, skin.LARGEST)
        assert mods == {"F": "Women", "M": "Men"} and seen[-1] == ["Skyrim.esm:000001", "Skyrim.esm:000002"]
        mods, *_ = bk._skin_plan(args, Path("."), g, "women")
        assert mods == {"F": "Women"}
    finally:
        skin.corpus_heads, skin.plan, skin.rsv_ignored = real
        records.load_npcs, records.skin_armor_slots = real_rec
    buf = io.StringIO()
    with redirect_stdout(buf):
        skin.report({}, {"F": "Women", "M": "Men"}, False, "x.ini")
    assert "Women's heads follow the skin of Women." in buf.getvalue() and "Men's heads" in buf.getvalue()
    assert "Women and Men" in skin.ini_text({"F": "Women", "M": "Men"}, [("Skyrim.esm:000001", "Skyrim.esm:000800")],
                                            False) or "Men and Women" in skin.ini_text(
        {"F": "Women", "M": "Men"}, [("Skyrim.esm:000001", "Skyrim.esm:000800")], False)


def test_corpus_heads_needs_a_corpus_that_records_files():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "summary.json").write_text(json.dumps({"groups": {"NordRace_F_L": {}}}), encoding="utf-8")
        np.savez(d / "NordRace_F_L.npz", ids=np.array(["Skyrim.esm:000001"]), mods=np.array(["M"]))
        try:
            skin.corpus_heads(d)
            raise AssertionError("an old corpus was read")
        except skin.OldCorpus:
            pass
        np.savez(d / "NordRace_F_L.npz", ids=np.array(["Skyrim.esm:000001"]), mods=np.array(["M"]),
                 paths=np.array(["a.nif"]))
        assert skin.corpus_heads(d) == {"M": [("Skyrim.esm:000001", "NordRace", "F", "a.nif")]}


def test_plan_takes_the_skin_most_wear_and_its_textures():
    heads = [("M.esp:000001", "NordRace", "F", "a.nif"), ("M.esp:000002", "NordRaceVampire", "F", "b.nif"),
             ("M.esp:000003", "NordRace", "F", "c.nif"), ("M.esp:000004", "NordRace", "M", "d.nif")]
    npcs = _npcs(_npc("M.esp:000001", "M.esp:000800"), _npc("M.esp:000002", "M.esp:000800"),
                 _npc("M.esp:000003"), _npc("M.esp:000004"))
    tex = {"a.nif": {0: "x.dds"}, "b.nif": {0: "x.dds"}}
    real = skin.head_textures
    skin.head_textures = lambda p: tex.get(p)
    try:
        got = skin.plan(heads, npcs, workers=1)
    finally:
        skin.head_textures = real
    assert got[("NordRace", "F")] == {"skin": "M.esp:000800", "textures": {0: "x.dds"}, "heads": 3}
    assert got[("NordRace", "M")] == {"skin": "", "textures": None, "heads": 1}


def test_plan_counts_only_skins_other_npcs_can_wear():
    heads = [(f"M.esp:00000{i}", "NordRace", "F", f"{i}.nif") for i in range(1, 6)]
    npcs = _npcs(_npc("M.esp:000001", "M.esp:000900"), _npc("M.esp:000002", "M.esp:000900"),   # wig skin, twice
                 _npc("M.esp:000003", "M.esp:000901"),                                       # one NPC's own body
                 _npc("M.esp:000004"), _npc("M.esp:000005", "M.esp:000902"))
    usable = lambda form: form != "M.esp:000900"                     # noqa: E731
    got = skin.plan(heads, npcs, usable, workers=1)
    assert got[("NordRace", "F")]["skin"] == ""                      # the race's own is all that's left
    only = [h for h in heads if h[0] in ("M.esp:000001", "M.esp:000003")]
    assert skin.plan(only, npcs, usable, workers=1)[("NordRace", "F")]["skin"] is None
    assert skin.choose({"form": "X.esp:000001", "race": "NordRace", "female": True},
                       skin.plan(only, npcs, usable, workers=1), {}) == (None, None, "no match")


def test_with_rsv_only_the_npcs_it_leaves_alone_wear_their_skin_armor():
    heads = [("M.esp:000001", "NordRace", "F", "1.nif"), ("M.esp:000002", "NordRace", "F", "2.nif"),
             ("M.esp:000003", "NordRace", "F", "3.nif")]
    npcs = _npcs(*[_npc(f"M.esp:00000{i}", "M.esp:000800") for i in (1, 2, 3)])
    real = skin.head_textures
    skin.head_textures = lambda p: {0: "x.dds"}
    try:
        assert skin.plan(heads, npcs, rsv_ignored=(set(), set()), workers=1)[("NordRace", "F")]["skin"] == ""
        ign = ({"m.esp:000001", "m.esp:000002"}, set())
        assert skin.plan(heads, npcs, rsv_ignored=ign, workers=1)[("NordRace", "F")]["skin"] == "M.esp:000800"
    finally:
        skin.head_textures = real


def test_rsv_ignored_reads_skypatcher_and_spid():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        sp = d / "sp.ini"
        sp.write_text("; x\nfilterByNpcs=Skyrim.esm|2C6CA,My Mod.esp|800:keywordsToAdd=Racial Skin Variance - SPID.esp|"
                      "A0B\nfilterByNpcs=Skyrim.esm|1:keywordsToAdd=Other.esp|A0B\n", encoding="utf-8")
        data = d / "Data"
        data.mkdir()
        (data / "Hub_DISTR.ini").write_text("Keyword = RSVignore|Adeber,Ancano,-Foo,ActorTypeNPC+Vampire,NONE\n"
                                            "Keyword = RSVignore|NONE|BretonRaceChildVampire\n"
                                            "Keyword = RSVignore|0x801~My Mod.esp\n"
                                            "Keyword = RSVnord|Wulfgar\n", encoding="utf-8")
        g = SimpleNamespace(vortex=None, roots=[("Data", data)],
                            walk=lambda rel: {"skse\\plugins\\skypatcher\\npc\\a\\sp.ini": sp})
        forms, edids = skin.rsv_ignored(g)
        assert forms == {"skyrim.esm:02c6ca", "my mod.esp:000800", "my mod.esp:000801"}
        assert edids == {"adeber", "ancano"}


def test_choose_never_replaces_a_skin_armor_an_npc_wears():
    skins = {("NordRace", "F"): {"skin": "M.esp:000800", "textures": {0: "x.dds"}},
             ("NordRace", "M"): {"skin": "", "textures": None},
             ("OrcRace", "F"): {"skin": "M.esp:000801", "textures": None}}
    npcs = _npcs(_npc("Skyrim.esm:000010", "Skyrim.esm:0D64AA"), _npc("Skyrim.esm:000011"))

    def t(form, race="NordRace", female=True):
        return {"form": form, "race": race, "female": female}
    assert skin.choose(t("Skyrim.esm:000010"), skins, npcs) == (None, None, "own skin")   # a wig, say
    assert skin.choose(t("Skyrim.esm:000011"), skins, npcs) == ({0: "x.dds"}, "M.esp:000800", "skin")
    assert skin.choose(t("Skyrim.esm:000011", "NordRaceVampire"), skins, npcs) == (None, None, "vampire")
    assert skin.choose(t("Skyrim.esm:000011", female=False), skins, npcs) == (None, None, "race skin")
    assert skin.choose(t("Skyrim.esm:000011", "BretonRace"), skins, npcs) == (None, None, "no match")
    assert skin.choose(t("Skyrim.esm:000011", "OrcRace"), skins, npcs) == (None, None, "no textures")


def test_ini_lines():
    assert skin.ini_text("M", [], True) == ""
    many = [(f"Skyrim.esm:{i:06X}", "M.esp:000800") for i in range(1, skin.LINE_NPCS + 2)]
    text = skin.ini_text("M", many + [("A.esp:000001", "M.esp:000801")], rsv=False)
    lines = [l for l in text.splitlines() if not l.startswith(";")]
    assert lines[0].startswith("filterByNpcs=Skyrim.esm|1,Skyrim.esm|2,") and lines[0].endswith(":skin=M.esp|800")
    assert lines[1] == f"filterByNpcs=Skyrim.esm|{skin.LINE_NPCS + 1:X}:skin=M.esp|800"
    assert lines[2] == "filterByNpcs=A.esp|1:skin=M.esp|801"
    assert "RSVignore" not in text and "keywordsToAdd" not in text
    text = skin.ini_text("M", [("A.esp:000001", "M.esp:000800")], rsv=True)
    assert "filterByNpcs=A.esp|1:keywordsToAdd=Racial Skin Variance - SPID.esp|A0B" in text.splitlines()


def test_bake_writes_and_removes_its_skin_ini():
    import integrum.bake as bk

    def fake_task(task):
        t, src, dst, verts, textures = task[:5]
        if not Path(src).is_file():
            return {**t, "error": "missing"}
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        Path(dst).write_bytes(json.dumps(textures).encode())
        return {**t, "head": "h", "src": src}

    skins = {("NordRace", "F"): {"skin": "M.esp:000800", "textures": {0: "x.dds"}}}
    npcs = _npcs(_npc("Skyrim.esm:000001"), _npc("Skyrim.esm:000002", "Skyrim.esm:0D64AA"))
    saved = bk._bake_task, bk._game, bk._skin_plan
    bk._bake_task = fake_task
    bk._game = lambda args: None
    bk._skin_plan = lambda args, work, g, choice: ("M", skins, npcs, True)
    try:
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            out = work / "out"
            (work / "generate").mkdir()
            (work / "src.nif").write_bytes(b"nif")
            ts = []
            for oid in ("000001", "000002"):
                np.save(work / "generate" / f"{oid}.npy", np.zeros((3, 3), np.float32))
                ts.append({"form": f"Skyrim.esm:{oid}", "file": f"meshes\\{oid}.nif", "verts": f"{oid}.npy",
                           "src": str(work / "src.nif"), "race": "NordRace", "female": True})
            (work / "generate" / "generate.json").write_text(json.dumps({"targets": ts}), encoding="utf-8")

            def run(choice):
                bk.run(SimpleNamespace(work=work, out=str(out), workers=1, rebuild_all=False, mo2=None, data=None,
                                       profile=None, skin=choice))
            ini = out / skin.INI_REL
            run("largest")
            assert json.loads((out / "meshes" / "000001.nif").read_text()) == {"0": "x.dds"}
            assert json.loads((out / "meshes" / "000002.nif").read_text()) is None      # keeps its own skin
            lines = ini.read_text(encoding="utf-8").splitlines()
            assert "filterByNpcs=Skyrim.esm|1:skin=M.esp|800" in lines
            assert not any("Skyrim.esm|2" in l for l in lines)
            ts.append({"form": "Skyrim.esm:000003", "file": "meshes\\000003.nif", "verts": "000001.npy",
                       "src": str(work / "missing.nif"), "race": "NordRace", "female": True})
            (work / "generate" / "generate.json").write_text(json.dumps({"targets": ts}), encoding="utf-8")
            run("Largest")                                             # case doesn't matter
            assert not any("Skyrim.esm|3" in l for l in ini.read_text(encoding="utf-8").splitlines())
            run("own")
            assert not ini.exists() and not (out / "SKSE").exists()
            assert json.loads((out / "meshes" / "000001.nif").read_text()) is None      # baked again, own skin
            # a bake stopped after writing the INI and before recording it: the next bake still knows it as its own
            from integrum.fingerprint import norm
            run("largest")
            rec = json.loads((work / "bake.json").read_text(encoding="utf-8"))
            (work / "bake.json").write_text(json.dumps({**rec, "skin_ini": None}), encoding="utf-8")
            (work / bk.PENDING).write_text(json.dumps({norm(ini): None}), encoding="utf-8")
            ini.write_text(ini.read_text(encoding="utf-8") + "; again\n", encoding="utf-8")
            run("own")
            assert not ini.exists()
            run("largest")
            ini.write_text("; mine\n", encoding="utf-8")                                 # the user's edit stays
            run("own")
            assert ini.read_text(encoding="utf-8") == "; mine\n"
    finally:
        bk._bake_task, bk._game, bk._skin_plan = saved


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
