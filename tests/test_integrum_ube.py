"""Corpus Integrum on UBE's head (integrum/ube.py) and the two sets of Corpus Renovatum's heads, on made-up data.

    python -I tests/test_integrum_ube.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np

_LOCAL = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["LOCALAPPDATA"] = _LOCAL.name          # never this PC's own remembered Vortex order
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import corpus_renovatum as reno                       # noqa: E402
import heads                                          # noqa: E402
from integrum import bake, corpus, records, shared, skin, survey, tints, ube  # noqa: E402

GEOM = "meshes\\actors\\character\\facegendata\\facegeom\\test.esp\\"
REPORT = "corpus_renovatum_report.csv"


def dome(n, size=6.0):
    """(verts, tris, uvs) of a dome of n x n points: a stand-in head whose open edge is its rim."""
    a = np.linspace(-1, 1, n)
    x, y = np.meshgrid(a, a)
    z = size * (1.2 - 0.5 * (x ** 2 + y ** 2))
    V = np.stack([x * size, y * size, z], axis=-1).reshape(-1, 3)
    i = np.arange(n * n).reshape(n, n)
    q = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], axis=-1).reshape(-1, 4)
    return V, np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]]), np.stack([(x + 1) / 2, (y + 1) / 2], -1).reshape(-1, 2)


def write_head(path, verts, tris, uvs, tint=None):
    P = heads.pynifly
    path.parent.mkdir(parents=True, exist_ok=True)
    f = P.NifFile()
    f.initialize("SKYRIMSE", str(path))
    s = f.createShapeFromData("Head", [tuple(v) for v in verts], [tuple(map(int, t)) for t in tris],
                              [tuple(u) for u in uvs], None)
    s.skin()
    s.add_bone(heads.HEAD_BONE)
    s.setShapeWeights(heads.HEAD_BONE, [(i, 1.0) for i in range(len(verts))])
    if tint:                                          # a FaceGen head: the face tint shader, with its tint
        s.shader.properties.Shader_Type = 4
        s.shader.properties.Shader_Flags_1 |= 1 << 10
        s.save_shader_attributes()
        heads.nifly.setShaderTextureSlot(f._handle, s._handle, 6, tint.encode("utf-8"))
    f.save()


def bump(V, at=(0, 0), height=1.0):
    d2 = ((V[:, :2] - at) ** 2).sum(1)
    return V + np.outer(height * np.exp(-d2 / 4), (0, 0, 1))


def test_a_face_is_carried_to_ubes_head_and_back():
    heads.load_pynifly()
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (V, T, U), (W, S, X) = dome(41), dome(57)
        write_head(d / "hphp.nif", V, T, U)
        write_head(d / "ube.nif", W, S, X)
        refs = [str(d / "hphp.nif"), str(d / "ube.nif"), str(d / "hphp.nif")]
        b = ube.bridge(refs)
        assert ube.bridge(refs) is b                                      # made once per process
        assert np.allclose(b.to_ube(b.hp.P), b.ube.P, atol=1e-5)          # no sculpt: UBE's own head
        got = b.to_ube(bump(V))
        assert np.abs(got - bump(W)).max() < 0.05, np.abs(got - bump(W)).max()
        assert np.allclose(b.to_ube(V + 1.0)[0], W[0], atol=1e-4)         # the open edge meets UBE's body: never moved
        write_head(d / "facegen" / "00000001.nif", got, S, X, "tint.dds")
        back, why = b.from_ube(d / "facegen" / "00000001.nif")
        assert why is None and np.abs(back - bump(V)).max() < 0.06
        write_head(d / "facegen" / "00000002.nif", V, T, U, "tint.dds")   # not on UBE's head
        assert b.from_ube(d / "facegen" / "00000002.nif") == (None, "not a UBE head")
        try:
            b.to_ube(W)
            raise AssertionError("a face on another mesh was taken")
        except ValueError:
            pass
        t = {"ube": refs}
        assert np.allclose(ube.on_target(t, bump(V)), got) and ube.on_target({}, V) is V
        assert ube.key_part(None) is None and ube.key_part(refs) == ube.key_part(list(refs))


def test_a_ube_head_is_baked_and_passes_its_check():
    heads.load_pynifly()
    from integrum.check import check_one
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (V, T, U), (W, S, X) = dome(41), dome(57)
        write_head(d / "hphp.nif", V, T, U)
        write_head(d / "ube.nif", W, S, X)
        t = {"form": "Test.esp:000001", "file": "00000001.nif", "verts": "f.npy",
             "ube": [str(d / "hphp.nif"), str(d / "ube.nif"), str(d / "hphp.nif")]}
        src = d / "src" / "00000001.nif"
        write_head(src, W, S, X, "tint.dds")
        np.save(d / "f.npy", bump(V).astype(np.float32))
        r = bake._bake_task((t, str(src), str(d / "out" / t["file"]), str(d / "f.npy"), None, None))
        assert "error" not in r, r
        head = heads.pynifly.NifFile(str(d / "out" / t["file"])).shapes[0]
        assert np.abs(np.asarray(head.verts) - bump(W)).max() < 0.06
        entry, _ = check_one((r, str(d / "out"), str(d / "f.npy")))
        assert entry["problems"] == [], entry
        bad = bake._bake_task(({**t, "ube": None}, str(src), str(d / "out" / "x.nif"), str(d / "f.npy"), None, None))
        assert "vertices" in bad["error"]                                 # an HPH+ face never goes on UBE's mesh as it is


def test_heads_left_out_go_when_the_set_was_switched():
    """bake keeps the heads of NPCs a run leaves out, except those made for the other set."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "generate").mkdir()
        out = d / "out"
        rs = [{"form": f"T.esp:{i}", "file": f"{i}.nif", **({"ube": ["h", "u", "o"]} if on else {})}
              for i, on in ((1, False), (2, True), (3, False), (4, True))]
        for r in rs:
            (out / r["file"]).parent.mkdir(exist_ok=True)
            (out / r["file"]).write_text("x", encoding="utf-8")
        from integrum.fingerprint import stamp
        for r in rs:
            r["stamp"] = r["file_stamp"] = stamp(out / r["file"])
        (d / "bake.json").write_text(json.dumps({"out": str(out), "results": rs}), encoding="utf-8")
        (d / "generate" / "generate.json").write_text(json.dumps(
            {"targets": [], "held_forms": [r["form"] for r in rs], "held_ube": ["T.esp:1", "T.esp:2"]}), encoding="utf-8")
        bake.run(SimpleNamespace(work=d, out=str(out), workers=1))
        kept = json.loads((d / "bake.json").read_text(encoding="utf-8"))["held"]
        assert [r["form"] for r in kept] == ["T.esp:2", "T.esp:3"], kept


def test_ube_races_count_as_their_vanilla_race():
    assert records.vanilla_race("00UBE_NordRace") == "NordRace" == records.vanilla_race("NordRace")
    assert records.base_race(records.vanilla_race("00UBE_NordRaceVampire")) == "NordRace"


def _report(folder, rows, target):
    Path(folder).mkdir(parents=True, exist_ok=True)
    (Path(folder) / REPORT).write_text("file,source,kind,status,target\n" + "".join(
        f"{GEOM}{o}.nif,{src},{kind},ok,{target}\n" for o, src, kind in rows), encoding="utf-8")


def test_each_npc_is_a_target_on_the_head_that_wins():
    npcs = {("test.esp", i): records.Npc(f"Test.esp:{i:06X}", f"N{i}", True, "NordRace", "", False, 50.0)
            for i in (1, 2)}
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / "HPHP", Path(d) / "UBE"
        _report(a, [("00000001", "Game", "vanilla")], "HPH+")
        _report(b, [("00000001", "Game", "vanilla"), ("00000002", "Game", "vanilla")], "UBE")
        got = survey.candidates([a, b], npcs, {"NordRace_F": "x"})
        assert [(t["file"][-6:-4], t["on_ube"]) for t in got] == [("01", False), ("01", True), ("02", True)]
        on = lambda name: lambda t: Path(t["made_in"]).name == name          # noqa: E731
        assert [t["on_ube"] for t in survey.pick_winning(got, on("HPHP"))] == [False, True]
        assert [t["on_ube"] for t in survey.pick_winning(got, on("UBE"))] == [True, True]
        assert [t["on_ube"] for t in survey.pick_winning(got, on("none"))] == [False, True]


def test_the_survey_follows_the_enabled_set():
    npcs = {("test.esp", 1): records.Npc("Test.esp:000001", "N1", True, "NordRace", "", False, 50.0)}
    rel = f"{GEOM}00000001.nif"
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        for name, target in (("Corpus Renovatum Output", "HPH+"), ("My UBE", "UBE")):
            _report(d / name, [("00000001", "Game", "vanilla")], target)
            p = d / name / rel.replace("\\", "/")
            p.parent.mkdir(parents=True)
            p.write_text(name, encoding="utf-8")
        (d / "My UBE" / "corpus_renovatum.stamp").write_text(reno.UBE_STAMP, encoding="utf-8")
        work = d / "work"
        (work / "mappings").mkdir(parents=True)
        (work / "mappings" / "report.json").write_text(json.dumps({"NordRace_F_L": {"best": "delta"}}),
                                                       encoding="utf-8")
        saved = {k: getattr(survey, k) for k in ("game_files", "load_npcs", "source_key")}, ube.references
        ube.references = lambda g, keep: ["h", "u", "o"]
        survey.load_npcs, survey.source_key = (lambda g, w=None: npcs), (lambda a: None)
        try:
            for on, want in (("My UBE", ["h", "u", "o"]), ("Corpus Renovatum Output", None)):
                win = d / on / rel.replace("\\", "/")
                g = SimpleNamespace(mods_dir=d, enabled_roots=[(on, d / on)], generated_outputs=lambda m: [],
                                    copies=lambda r, skip=(): [(on, win)], find=lambda r: win, origin=lambda p: on)
                survey.game_files = lambda key: g
                survey.run(SimpleNamespace(work=work, source=None, count=0, renovatum=None))
                t, = json.loads((work / "survey.json").read_text(encoding="utf-8"))["targets"]
                assert t.get("ube") == want and t["src"] == str(win) and "on_ube" not in t, t
        finally:
            (survey.game_files, survey.load_npcs, survey.source_key), ube.references = \
                saved[0].values(), saved[1]


def test_the_corpus_reads_ube_heads_where_there_is_no_hphp_one():
    cfg = {"base": "HPH+"}
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / "HPHP", Path(d) / "UBE"
        _report(a, [("00000001", "NITHI", "HPH")], "HPH+")
        _report(b, [("00000001", "NITHI", "HPH"), ("00000002", "NITHI", "HPH"), ("00000003", "Other", "HPH")], "UBE")
        for folder, o in ((a, 1), (b, 1), (b, 2), (b, 3)):
            p = folder / f"{GEOM}{o:08d}.nif"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"x")
        npcs = {("test.esp", i): i for i in (1, 2, 3)}
        tasks = lambda c, dirs: [(n, t[0]) for n, t in corpus._items(None, d, "NITHI", c, npcs, {}, dirs,   # noqa: E731
                                                                     lambda: ["h", "u", "o"])]
        assert tasks(cfg, [a, b]) == [(1, "head"), (2, "ube")]
        assert tasks(cfg, [b]) == [(1, "ube"), (2, "ube")]                 # only UBE heads made
        (a / f"{GEOM}00000001.nif").unlink()                               # its HPH+ head is gone from the disk
        assert tasks(cfg, [a, b]) == [(1, "ube"), (2, "ube")]


def test_outputs_are_told_apart_by_their_stamp():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        for name, text in (("A renamed UBE", reno.UBE_STAMP), ("Z UBE", reno.UBE_STAMP), ("Renovatum-1-0", "")):
            (d / name).mkdir()
            (d / name / "corpus_renovatum.stamp").write_text("x\n" + text, encoding="utf-8")
        assert shared.UBE_MARK == reno.UBE_STAMP.strip()
        assert shared.ube_output(d).name == "A renamed UBE" and shared.ube_output(d, ["z ube"]).name == "Z UBE"
        assert shared.renovatum_output(d).name == "Renovatum-1-0"          # never a UBE mod
        assert shared.ube_output(d / "missing") is None
        (d / "Faces").mkdir()
        (d / "Faces" / bake.MARKER).write_text("{}", encoding="utf-8")
        assert reno.INTEGRUM_MARKER == bake.MARKER
        roots = [(n, d / n) for n in ("Faces", "Z UBE", "Renovatum-1-0")]
        marked = lambda ms, staged=False: [n for n, r in roots if any((r / m).is_file() for m in ms)]   # noqa: E731
        g = SimpleNamespace(enabled_roots=roots, vortex=None, marked_mods=marked, generated_outputs=lambda ms: [
            n for n, r in roots if any((r / m).is_file() for m in ms)])
        assert reno.left_out(g, "hphp") == (["Z UBE"], ["Faces"])
        assert reno.left_out(g, "ube") == (["Renovatum-1-0"], ["Faces"])


def _mo2(d, mods, overwrite=()):
    """A made-up MO2 with these enabled mods, {name: {file: text}}, highest priority first."""
    d = Path(d)
    (d / "game" / "Data").mkdir(parents=True)
    (d / "game" / "Data" / "Skyrim.esm").write_bytes(b"")
    (d / "ModOrganizer.ini").write_text(f"gamePath={(d / 'game').as_posix()}\nselected_profile=P\n", encoding="utf-8")
    for name, files in [*mods.items(), ("../overwrite", dict(overwrite))]:
        for f, text in files.items():
            p = d / "mods" / name / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
    (d / "profiles" / "P").mkdir(parents=True)
    (d / "profiles" / "P" / "modlist.txt").write_text("".join(f"+{n}\n" for n in mods), encoding="utf-8")
    for f in ("plugins.txt", "loadorder.txt"):
        (d / "profiles" / "P" / f).write_text("", encoding="utf-8")
    return d


def _refused(g, *a):
    try:
        reno.check_clean(g, *a)
    except reno.GeneratedOutputEnabled as e:
        return str(e)
    return None


def test_what_a_renovatum_run_leaves_out():
    import gamefiles
    H = "meshes/head.nif"
    ube, main = {"corpus_renovatum.stamp": "x\n" + reno.UBE_STAMP, H: "ube"}, {"corpus_renovatum.stamp": "x\n", H: "main"}
    with tempfile.TemporaryDirectory() as d:
        _mo2(d, {"UBE": ube, "Faces": {bake.MARKER: "{}", H: "integrum"}, "Men": {reno.MALE_STAMP: "", H: "men"},
                 "UBE NPC Replacer": {H: "npc"}})
        g = gamefiles.GameFiles(mo2=d)
        assert reno.left_out(g, "hphp") == (["UBE"], ["Faces"])
        assert reno.left_out(g, "ube") == (["Men"], ["Faces"])          # men's heads may stay beside the UBE set
        assert "'Men'" in _refused(g, (), ["UBE"])                      # but are this tool's own for the main output
        g = gamefiles.GameFiles(mo2=d, exclude_exact=["UBE", "Faces", "Men"])
        assert g.origin(g.find(H)) == "UBE NPC Replacer"                # not left out with "UBE"
    for marks, word in (({bake.MARKER: "{}"}, "Corpus Integrum's faces"), ({"corpus_renovatum.stamp": reno.UBE_STAMP},
                                                                           "earlier output")):
        with tempfile.TemporaryDirectory() as d:                        # overwrite is always read, so it is refused
            g = gamefiles.GameFiles(mo2=_mo2(d, {"NPCs": {H: "npc"}}, marks))
            assert reno.left_out(g, "hphp") == ([], []) and word in _refused(g) and "verwrite" in _refused(g)
        with tempfile.TemporaryDirectory() as d:                        # so is a Data folder
            (Path(d) / "Skyrim.esm").write_bytes(b"")
            for n, text in marks.items():
                (Path(d) / n).write_text(text, encoding="utf-8")
            assert word in _refused(gamefiles.GameFiles(data=d))


def _vortex(d, mods, wins, move=False):
    """A made-up Vortex deployment: {staged mod: {file: text}}; `wins`: {file: the mod it was deployed from}."""
    d = Path(d)
    data, staging = d / "Data", d / "staging"
    data.mkdir(parents=True, exist_ok=True)
    (data / "Skyrim.esm").write_bytes(b"")
    for mod, files in mods.items():
        for f, text in files.items():
            p = staging / mod / f
            if move and wins.get(f) == mod:
                p = p.with_name(p.name + ".vortex_placeholder")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
    for f, mod in wins.items():
        (data / f).parent.mkdir(parents=True, exist_ok=True)
        (data / f).write_text(mods[mod][f], encoding="utf-8")
    (data / "vortex.deployment.json").write_text(json.dumps(
        {"stagingPath": str(staging), "files": [{"relPath": f.replace("/", "\\"), "source": m} for f, m in wins.items()]}),
        encoding="utf-8")
    return data


def test_vortex_generated_heads_are_never_a_source():
    import gamefiles
    from hph_male_plus import sources
    H, S = "meshes/head.nif", "corpus_renovatum.stamp"
    for move in (False, True):
        with tempfile.TemporaryDirectory() as d:                  # both sets enabled: one stamp path, one winner
            g = gamefiles.GameFiles(data=_vortex(d, {
                "R-UBE-1": {S: "x\n" + reno.UBE_STAMP, H: "ube"}, "Renov-1": {S: "x\n", "r.nif": "r"}},
                {S: "R-UBE-1", H: "R-UBE-1", "r.nif": "Renov-1"}, move))
            assert reno.left_out(g, "hphp")[0] == ["R-UBE-1"] and reno.left_out(g, "ube")[0] == ["Renov-1"]
            assert set(reno.own_outputs(g)) == {"R-UBE-1", "Renov-1"}
            assert "'Renov-1'" in _refused(g, (), ["R-UBE-1"]) and "'R-UBE-1'" in _refused(g, (), ["Renov-1"])
        with tempfile.TemporaryDirectory() as d:                  # a disabled older output, and men's of their own
            data = _vortex(d, {"Faces-2": {bake.MARKER: "{}", H: "new"}, "Faces-1": {bake.MARKER: "{}", H: "old"},
                               "Men-1": {reno.MALE_STAMP: "", H: "men"}, "NPC": {H: "npc", "n.txt": "n"}},
                           {bake.MARKER: "Faces-2", H: "Faces-2", reno.MALE_STAMP: "Men-1", "n.txt": "NPC"}, move)
            g = gamefiles.GameFiles(data=data, exclude_exact=gamefiles.GameFiles(data=data).marked_mods(
                reno.ALL_MARKERS, staged=True))
            assert g.origin(g.find(H)) == "NPC"
            g = sources.game_files(None, None, data=data)
            assert g.origin(g.find(H)) == "NPC" and set(g.left_out) == {"Faces-1", "Faces-2", "Men-1"}


def test_mens_heads_in_a_folder_of_their_own_are_found():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        for n, marks in (("Corpus Renovatum Output", ["corpus_renovatum.stamp", shared.MEN_STAMP]),
                         ("My Men", [shared.MEN_STAMP]), ("Off", [shared.MEN_STAMP]), ("NPCs", [])):
            (d / n).mkdir()
            for m in marks:
                (d / n / m).write_text("x", encoding="utf-8")
        assert shared.MEN_STAMP == reno.MALE_STAMP
        g = SimpleNamespace(mods_dir=d, enabled_roots=[(n, d / n) for n in ("NPCs", "My Men")])
        assert [p.name for p in shared.renovatum_dirs(SimpleNamespace(), g)] == ["Corpus Renovatum Output", "My Men"]
        # the men's folder named as Corpus Renovatum's output: the women's is still read
        got = shared.renovatum_dirs(SimpleNamespace(renovatum=str(d / "My Men")), g)
        assert [p.name for p in got] == ["My Men", "Corpus Renovatum Output"]
        assert shared.beside_men(d / "Corpus Renovatum Output", d) is None and shared.beside_men("", d) is None
        g.enabled_roots = [("Corpus Renovatum Output", d / "Corpus Renovatum Output")]
        assert [p.name for p in shared.renovatum_dirs(SimpleNamespace(), g)] == ["Corpus Renovatum Output"]


def test_the_corpus_step_goes_on_without_ube():
    """UBE was taken out, its heads mod is still there: the corpus is read from the rest, packs included."""
    names = ("load_config", "game_files", "load_npcs", "source_key", "renovatum_dirs", "_items", "collect",
             "reference_files")
    saved, real = {k: getattr(corpus, k) for k in names}, ube.references

    def gone(g, keep):
        raise FileNotFoundError("meshes\\ube.nif")

    class Stop(Exception):
        pass

    seen = []
    with tempfile.TemporaryDirectory() as d:
        def items(src, mods_dir, mod, cfg, npcs, by_edid, renovatum, refs):
            rest = kinds.get(mod, [])
            for k in rest:
                yield None, (k, str(Path(d) / "x.nif"))
            if refs:
                yield None, ("ube", tuple(refs()), "u.nif")

        def collect(*a, refs=None, **kw):
            seen.append(refs)
            raise Stop

        ube.references = gone
        for k, v in dict(load_config=lambda p: {"mods": ["A"]}, game_files=lambda s: SimpleNamespace(mods_dir=d),
                         load_npcs=lambda g, w=None: {}, source_key=lambda a: None, renovatum_dirs=lambda a, g: [],
                         _items=items, collect=collect, reference_files=lambda c, g: []).items():
            setattr(corpus, k, v)
        try:
            for kind, want in (("head", Stop), ("folder", Stop), (None, FileNotFoundError)):
                kinds = {"A": [kind] if kind else []}
                try:
                    corpus.run(SimpleNamespace(corpus="c", work=d))
                    raise AssertionError(kind)
                except (Stop, FileNotFoundError) as e:
                    assert type(e) is want, (kind, e)
        finally:
            ube.references = real
            for k, v in saved.items():
                setattr(corpus, k, v)
    assert seen == [None, None]


def test_a_ube_npcs_tint_is_redrawn_and_its_skin_kept():
    from PIL import Image
    assert skin.choose({"ube": ["h", "u", "o"], "form": "T.esp:000001", "race": "NordRace"}, {}, {}) == \
        (None, None, "ube")
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        donor = np.full((512, 512, 3), 128, dtype=np.uint8)
        donor[100:160, 60:120] = 30
        for name, img in (("own", np.full((64, 64, 3), 200, dtype=np.uint8)), ("donor", donor)):
            Image.fromarray(img).save(d / f"{name}.png")
        pools = {tints.PLAIN: [("T.esp:000002", str(d / "donor.png"))]}
        for flip, name in ((None, "a.dds"), (lambda im: im[:, ::-1], "b.dds")):
            size, _, _ = tints.write_tint("T.esp:000001", d / "own.png", pools, d / name, None, tints.PLAIN, flip)
            assert size == 512
        a, b = (np.asarray(Image.open(d / n).convert("RGB")).astype(int) for n in ("a.dds", "b.dds"))
        assert abs(a[130, 90].mean() - 47) < 8 and abs(a[130, 420].mean() - 200) < 8
        assert abs(b[130, 420].mean() - 47) < 8 and abs(b[130, 90].mean() - 200) < 8


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
