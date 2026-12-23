"""Generate and bake keep heads whose inputs haven't changed, and bake removes only its own leftover heads."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from integrum.mapping import FaceMapping  # noqa: E402


def _work(d):
    work = Path(d)
    (work / "mappings").mkdir()
    (work / "corpus").mkdir()
    return work


def _mapping(work, name, shift=0.0):
    rng = np.random.default_rng(3)
    w = rng.uniform(0, 100, 40)
    O = rng.normal(size=(40, 30)) * 0.1 + w[:, None] * 0.01 + shift
    FaceMapping.fit(O, name, numeric={"weight": w}, alpha=1.0).save(work / "mappings" / f"{name}.npz")


def _survey(work, targets):
    (work / "survey.json").write_text(json.dumps({"targets": targets}), encoding="utf-8")


def _t(oid, weight=50.0):
    return {"form": f"Skyrim.esm:{oid}", "file": f"meshes\\facegeom\\skyrim.esm\\00{oid}.nif", "weight": weight,
            "race": "NordRace", "female": True, "mapping": "NordRace_F_L", "src": "none.nif", "edid": oid}


def _gen(work, **kw):
    from integrum.generate import run
    said = []
    import builtins
    real, builtins.print = builtins.print, lambda *a, **k: said.append(" ".join(map(str, a)))
    try:
        run(SimpleNamespace(work=work, style="blend", detail=1.0, remake_corpus_npcs=False, workers=1,
                            rebuild_all=kw.get("rebuild_all", False)))
    finally:
        builtins.print = real
    return said


def _mtimes(folder, pattern="*.npy"):
    return {f.name: f.stat().st_mtime_ns for f in Path(folder).glob(pattern)}


def test_generate_keeps_unchanged_faces():
    with tempfile.TemporaryDirectory() as d:
        work = _work(d)
        _mapping(work, "NordRace_F_L")
        _survey(work, [_t("0A0001"), _t("0A0002")])
        _gen(work)
        first = _mtimes(work / "generate")
        assert len(first) == 2
        time.sleep(0.02)
        said = _gen(work)
        assert _mtimes(work / "generate") == first and any("2 of them were kept" in s for s in said), said

        _survey(work, [_t("0A0001", weight=90.0), _t("0A0002")])            # a record value changed
        _gen(work)
        now = _mtimes(work / "generate")
        assert now["skyrim.esm_0A0001.npy"] != first["skyrim.esm_0A0001.npy"]
        assert now["skyrim.esm_0A0002.npy"] == first["skyrim.esm_0A0002.npy"]

        _mapping(work, "NordRace_F_L")                     # refitted to the same numbers: still unchanged
        before = _mtimes(work / "generate")
        _gen(work)
        assert _mtimes(work / "generate") == before

        _mapping(work, "NordRace_F_L", shift=0.5)          # the corpus changed: every face of the group again
        _gen(work)
        assert all(_mtimes(work / "generate")[k] != before[k] for k in before)

        _survey(work, [_t("0A0002")])                      # no longer a target: its face goes
        said = _gen(work)
        assert sorted(_mtimes(work / "generate")) == ["skyrim.esm_0A0002.npy"]
        assert any("Deleted 1 face" in s for s in said), said
        targets = json.loads((work / "generate" / "generate.json").read_text(encoding="utf-8"))["targets"]
        assert [t["form"] for t in targets] == ["Skyrim.esm:0A0002"] and targets[0]["verts_digest"]

        before = _mtimes(work / "generate")
        time.sleep(0.02)
        _gen(work, rebuild_all=True)
        assert _mtimes(work / "generate") != before


def test_bake_keeps_unchanged_heads_and_removes_only_its_own_leftovers():
    import integrum.bake as bk
    calls = []

    def fake_task(task):
        t, src, dst, verts = task[:4]
        calls.append(t["form"])
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        Path(dst).write_bytes(np.load(verts).tobytes())
        return {**t, "head": "h", "src": src}

    real_task, real_hph = bk._bake_task, bk.hph
    bk._bake_task = fake_task
    bk.hph = lambda name: None
    try:
        with tempfile.TemporaryDirectory() as d:
            work = _work(d)
            out = work / "out"
            src = work / "src.nif"
            src.write_bytes(b"nif")
            (work / "generate").mkdir()

            def gen(forms):
                ts = []
                for f in forms:
                    v = work / "generate" / f"{f}.npy"
                    if not v.is_file():
                        np.save(v, np.full((3, 3), len(f), np.float32))
                    ts.append({"form": f, "file": f"meshes\\facegeom\\x.esm\\{f}.nif", "verts": v.name,
                               "src": str(src)})
                (work / "generate" / "generate.json").write_text(json.dumps({"targets": ts}), encoding="utf-8")

            args = SimpleNamespace(work=work, out=str(out), workers=1, rebuild_all=False, mo2=None, data=None,
                                   profile=None)
            gen(["A", "B", "C"])
            bk.run(args)
            assert calls == ["A", "B", "C"]
            calls.clear()
            bk.run(args)
            assert calls == []                                        # nothing changed: nothing baked

            np.save(work / "generate" / "B.npy", np.zeros((3, 3), np.float32))   # B's face changed
            gen(["A", "B", "C"])
            bk.run(args)
            assert calls == ["B"]
            calls.clear()

            os.utime(src, ns=(time.time_ns(), time.time_ns() + 10**9))           # the NIF they're built from changed
            bk.run(args)
            assert calls == ["A", "B", "C"]
            calls.clear()

            c = out / "meshes" / "facegeom" / "x.esm" / "C.nif"
            c.write_bytes(b"edited by hand")                          # a baked head changed after the bake
            stranger = out / "meshes" / "facegeom" / "x.esm" / "mine.nif"
            stranger.write_bytes(b"not Integrum's")
            gen(["A"])                                                # B and C are no longer targets
            bk.run(args)
            assert calls == []
            assert not (out / "meshes" / "facegeom" / "x.esm" / "B.nif").exists()   # its own leftover: deleted
            assert c.read_bytes() == b"edited by hand" and stranger.is_file()       # changed / not its own: kept

            gen([])
            stranger.unlink(), c.unlink()
            bk.run(args)
            assert not (out / "meshes").exists()                      # emptied folders go too
            assert out.is_dir()

            gen(["A"])
            bk.run(SimpleNamespace(**{**vars(args), "out": str(work / "elsewhere")}))   # another folder
            assert (work / "elsewhere" / "meshes" / "facegeom" / "x.esm" / "A.nif").is_file()
            calls.clear()
            bk.run(SimpleNamespace(**{**vars(args), "out": str(work / "elsewhere"), "rebuild_all": True}))
            assert calls == ["A"]
    finally:
        bk._bake_task, bk.hph = real_task, real_hph


def test_a_run_for_one_sex_keeps_the_other_sexs_faces_and_heads():
    import integrum.bake as bk
    with tempfile.TemporaryDirectory() as d:
        work = _work(d)
        _mapping(work, "NordRace_F_L")
        _mapping(work, "NordRace_M_L", shift=0.3)
        woman = _t("0A0001")
        man = {**_t("0A0002"), "female": False, "mapping": "NordRace_M_L"}

        def survey(targets, eligible):
            (work / "survey.json").write_text(json.dumps({"targets": targets, "all": eligible}), encoding="utf-8")

        survey([woman, man], [woman, man])
        _gen(work)
        first = _mtimes(work / "generate")
        survey([woman], [woman, man])                     # a run for women only (--sex F)
        said = _gen(work)
        assert _mtimes(work / "generate") == first, said  # the man's face stays
        doc = json.loads((work / "generate" / "generate.json").read_text(encoding="utf-8"))
        assert [t["form"] for t in doc["targets"]] == [woman["form"]]
        assert [h["form"] for h in doc["held"]] == doc["held_forms"] == [man["form"]]
        assert any("leaves out" in s for s in said), said
        survey([woman, man], [woman, man])                # both again: his face is still his, not made again
        said = _gen(work)
        assert _mtimes(work / "generate") == first and any("2 of them were kept" in s for s in said), said
        survey([woman], [woman, {**man, "skip": "no mapping for the group"}])   # no longer a target at all
        _gen(work)
        assert sorted(_mtimes(work / "generate")) == ["skyrim.esm_0A0001.npy"]

    calls = []

    def fake_task(task):
        t, src, dst, verts = task[:4]
        calls.append(t["form"])
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        Path(dst).write_bytes(np.load(verts).tobytes())
        return {**t, "head": "h", "src": src}

    real_task, real_hph = bk._bake_task, bk.hph
    bk._bake_task, bk.hph = fake_task, (lambda name: None)
    try:
        with tempfile.TemporaryDirectory() as d:
            work = _work(d)
            out, src = work / "out", work / "src.nif"
            src.write_bytes(b"nif")
            (work / "generate").mkdir()

            def gen(forms, held=()):
                ts = []
                for f in forms:
                    v = work / "generate" / f"{f}.npy"
                    if not v.is_file():
                        np.save(v, np.full((3, 3), ord(f[0]), np.float32))
                    ts.append({"form": f, "file": f"meshes\\x\\{f}.nif", "verts": v.name, "src": str(src)})
                doc = {"targets": ts, "held": [], "held_forms": list(held)}
                (work / "generate" / "generate.json").write_text(json.dumps(doc), encoding="utf-8")

            head = lambda f: out / "meshes" / "x" / f"{f}.nif"         # noqa: E731
            args = SimpleNamespace(work=work, out=str(out), workers=1, rebuild_all=False)
            gen(["W", "M"])
            bk.run(args)
            calls.clear()
            gen(["W"], held=["M"])                                     # women only: the man's head stays
            np.save(work / "generate" / "W.npy", np.zeros((3, 3), np.float32))
            gen(["W"], held=["M"])
            bk.run(args)
            assert calls == ["W"] and head("M").is_file()
            assert [r["form"] for r in json.loads((work / "bake.json").read_text(encoding="utf-8"))["held"]] == ["M"]
            bk.run(args)                                               # again, women only: still there
            assert head("M").is_file()
            calls.clear()
            gen(["W", "M"])                                            # both again: his head is kept as it is
            bk.run(args)
            assert calls == [] and head("M").is_file()
            gen(["W"])                                                 # no longer a target at all: it goes
            bk.run(args)
            assert not head("M").exists() and head("W").is_file()
    finally:
        bk._bake_task, bk.hph = real_task, real_hph


def test_fingerprints_ignore_rounding_and_file_time_stamps():
    from integrum.fingerprint import array_digest, npz_digest
    a = np.random.default_rng(0).normal(size=(50, 3))
    assert array_digest({"a": a}) == array_digest({"a": a * (1 + 1e-12)})
    assert array_digest({"a": a}) != array_digest({"a": a + 1e-3})
    assert array_digest({"a": np.array([0.0])}) == array_digest({"a": np.array([-0.0])})
    with tempfile.TemporaryDirectory() as d:
        np.savez(Path(d) / "x.npz", a=a, n=np.array(["Nord"]))
        first = npz_digest(Path(d) / "x.npz")
        time.sleep(1.1)
        np.savez(Path(d) / "x.npz", a=a, n=np.array(["Nord"]))
        assert npz_digest(Path(d) / "x.npz") == first


def test_corpus_is_kept_while_nothing_it_is_made_from_changes():
    import integrum.corpus as cp
    from integrum.records import Npc
    reads = []
    tris = np.array([[0, 1, 2], [1, 2, 3], [2, 3, 0]])

    def fake_read(task):
        reads.append(task[1])
        b = Path(task[1]).read_bytes()
        return np.tile(np.arange(4.0)[:, None], (1, 3)) * len(b) + np.arange(3.0), tris

    saved = {k: getattr(cp, k) for k in ("read_item", "game_files", "load_npcs", "renovatum_dirs", "source_key")}
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        mods = root / "mods"
        npcs = {}
        for mod, oids in (("Faces A", range(1, 4)), ("Faces B", range(4, 6))):
            folder = mods / mod / cp.FACEGEOM.replace("\\", "/") / "skyrim.esm"
            folder.mkdir(parents=True)
            for i in oids:
                (folder / f"{i:08X}.nif").write_bytes(b"x" * (10 + i))
                npcs[("skyrim.esm", i)] = Npc(f"Skyrim.esm:{i:06X}", f"N{i}", i % 2 == 0, "NordRace", "", False)
        lst = root / "corpus.toml"
        lst.write_text('[settings]\nbase = "own"\n[[mod]]\nname = "Faces A"\n[[mod]]\nname = "Faces B"\n',
                       encoding="utf-8")
        cp.read_item = fake_read
        cp.game_files = lambda key: SimpleNamespace(mods_dir=str(mods), find=lambda p: None)
        cp.load_npcs = lambda g, workers=None: npcs
        cp.renovatum_dirs = lambda args, g: []
        cp.source_key = lambda args: ("data", "D", None)
        try:
            args = SimpleNamespace(corpus=lst, work=root / "work", workers=1, rebuild_all=False)
            cp.run(args)
            out = root / "work" / "corpus"
            first = _mtimes(out, "*.npz")
            assert len(reads) == 5 and sorted(first) == sorted(f"NordRace_{s}_" + k.split("_")[-1] for s, k in
                                                                zip("FM", sorted(first)))
            reads.clear()
            time.sleep(0.02)
            cp.run(args)
            assert reads == [] and _mtimes(out, "*.npz") == first                 # unchanged: kept as it is

            (mods / "Faces B" / cp.FACEGEOM.replace("\\", "/") / "skyrim.esm" / "00000004.nif").write_bytes(b"y" * 99)
            cp.run(args)
            assert len(reads) == 5                                                # a head changed: read again
            reads.clear()

            npcs[("skyrim.esm", 5)].race = "ImperialRace"                       # a record changed
            cp.run(args)
            assert len(reads) == 5 and any(n.startswith("ImperialRace_M_") for n in _mtimes(out, "*.npz"))
            reads.clear()

            np.savez(out / "my backup.npz", x=np.zeros(1))                       # not the corpus step's
            lst.write_text('[settings]\nbase = "own"\n[[mod]]\nname = "Faces A"\n', encoding="utf-8")
            cp.run(args)                                                          # the list changed
            names = sorted(_mtimes(out, "*.npz"))
            assert len(reads) == 3 and not any(n.startswith("ImperialRace") for n in names), names   # old group gone
            assert "my backup.npz" in names
            (out / "my backup.npz").unlink()
            reads.clear()

            for f in out.glob("*.npz"):
                os.utime(f, ns=(time.time_ns(), time.time_ns() + 10**9))         # a result file touched since
            cp.run(args)
            assert len(reads) == 3
            reads.clear()
            cp.run(SimpleNamespace(**{**vars(args), "rebuild_all": True}))
            assert len(reads) == 3
        finally:
            for k, v in saved.items():
                setattr(cp, k, v)


def test_bake_tracks_failed_stuck_old_and_interrupted_heads():
    import integrum.bake as bk
    fail = set()

    def fake_task(task):
        t, src, dst, verts = task[:4]
        if t["form"] in fail:
            return {**t, "error": "broken"}
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        Path(dst).write_bytes(np.load(verts).tobytes())
        return {**t, "head": "h", "src": src}

    real_task, real_hph = bk._bake_task, bk.hph
    bk._bake_task, bk.hph = fake_task, (lambda name: None)
    try:
        with tempfile.TemporaryDirectory() as d:
            work = _work(d)
            out, src = work / "out", work / "src.nif"
            src.write_bytes(b"nif")
            (work / "generate").mkdir()

            def gen(forms):
                ts = []
                for f in forms:
                    v = work / "generate" / f"{f}.npy"
                    if not v.is_file():
                        np.save(v, np.full((3, 3), ord(f[0]), np.float32))
                    ts.append({"form": f, "file": f"meshes\\x\\{f}.nif", "verts": v.name, "src": str(src)})
                (work / "generate" / "generate.json").write_text(json.dumps({"targets": ts}), encoding="utf-8")

            head = lambda f: out / "meshes" / "x" / f"{f}.nif"
            args = SimpleNamespace(work=work, out=str(out), workers=1, rebuild_all=False)
            gen(["A", "B", "C", "D"])
            bk.run(args)
            assert (out / bk.MARKER).is_file()

            np.save(work / "generate" / "A.npy", np.zeros((3, 3), np.float32))   # A changes, then fails to bake
            gen(["A", "B", "C", "D"])
            fail.add("A")
            bk.run(args)
            fail.clear()
            assert head("A").is_file()                                 # its earlier head is still there ...
            gen(["B", "C", "D"])
            bk.run(args)
            assert not head("A").exists()                              # ... and still known as its own

            import builtins
            real_unlink = Path.unlink
            Path.unlink = lambda self, *a, **k: (_ for _ in ()).throw(PermissionError("open")) \
                if self.name == "B.nif" else real_unlink(self, *a, **k)
            try:
                gen(["C", "D"])
                bk.run(args)                                           # B is locked: the step goes on
            finally:
                Path.unlink = real_unlink
            assert head("B").is_file()
            assert json.loads((work / "bake.json").read_text(encoding="utf-8"))["leftovers"][0]["file"].endswith("B.nif")
            bk.run(args)
            assert not head("B").exists()                              # tried again and gone

            doc = json.loads((work / "bake.json").read_text(encoding="utf-8"))   # a bake.json from before stamps
            for r in doc["results"]:
                r.pop("out_stamp"), r.pop("key")
            (work / "bake.json").write_text(json.dumps(doc), encoding="utf-8")
            later = time.time_ns() + 10**9
            os.utime(work / "bake.json", ns=(later, later))
            os.utime(head("D"), ns=(later + 10**9, later + 10**9))     # D changed after that bake
            gen([])
            bk.run(args)
            assert not head("C").exists() and head("D").is_file()

            from integrum.fingerprint import norm, stamp
            head("F").parent.mkdir(parents=True, exist_ok=True)
            head("F").write_bytes(b"the user's own")                   # queued, but the stopped bake never reached it
            (work / bk.PENDING).write_text(json.dumps({norm(head("E")): None, norm(head("F")): stamp(head("F"))}),
                                           encoding="utf-8")
            head("E").write_bytes(b"half")                             # a bake stopped after writing E
            later = (work / bk.PENDING).stat().st_mtime_ns + 10**9
            os.utime(head("E"), ns=(later, later))
            other = work / "elsewhere" / "meshes" / "x" / "G.nif"      # another folder's pending head
            other.parent.mkdir(parents=True)
            other.write_bytes(b"g")
            doc = json.loads((work / bk.PENDING).read_text(encoding="utf-8"))
            (work / bk.PENDING).write_text(json.dumps({**doc, norm(other): None}), encoding="utf-8")
            os.utime(work / bk.PENDING, ns=(later - 10**9, later - 10**9))
            bk.run(args)
            assert not head("E").exists() and not (work / bk.PENDING).exists()
            assert head("F").is_file() and other.is_file()

            mine = work / "My Faces"                                  # an existing mod isn't marked as Integrum's
            (mine / "textures").mkdir(parents=True)
            (mine / "textures" / "a.dds").write_bytes(b"x")
            gen(["B"])
            bk.run(SimpleNamespace(work=work, out=str(mine), workers=1, rebuild_all=False))
            assert not (mine / bk.MARKER).exists() and (out / bk.MARKER).is_file()
    finally:
        bk._bake_task, bk.hph = real_task, real_hph


def test_survey_passes_over_integrum_output():
    from integrum.bake import MARKER
    from integrum.survey import integrum_outputs
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        for m in ("Corpus Integrum Output", "Old Output", "Faces"):
            (root / m).mkdir()
        (root / "Corpus Integrum Output" / MARKER).write_text("{}", encoding="utf-8")
        roots = [(m, root / m) for m in ("Corpus Integrum Output", "Old Output", "Faces")]
        g = SimpleNamespace(enabled_roots=roots,
                            generated_outputs=lambda marks: [n for n, r in roots
                                                             if any((r / m).is_file() for m in marks)])
        work = root / "work"
        work.mkdir()
        assert integrum_outputs(g, work) == {"Corpus Integrum Output"}
        (work / "bake.json").write_text(json.dumps({"out": str(root / "Old Output")}), encoding="utf-8")
        assert integrum_outputs(g, work) == {"Corpus Integrum Output", "Old Output"}    # baked before the marker


def test_an_eye_keeps_its_depth_under_the_lids():
    from integrum.bake import fit_eye
    from integrum.geometry import Surface
    g = np.linspace(-3, 3, 13)
    X, Z = np.meshgrid(g, g)
    V = np.stack([X.ravel(), np.zeros(X.size), Z.ravel()], axis=1)
    n = len(g)
    T = np.array([t for i in range(n - 1) for j in range(n - 1)
                  for t in ((i * n + j, (i + 1) * n + j, i * n + j + 1),
                            ((i + 1) * n + j, (i + 1) * n + j + 1, i * n + j + 1))])
    old = Surface(V, T)
    if old.normals[0][1] < 0:
        T = T[:, ::-1]
        old = Surface(V, T)
    sunk = V + np.array([0.2, -0.4, 0.0])                       # the lids sank back 0.4 (and slid sideways)
    eye = np.array([[x, y, z] for x in (-0.5, 0, 0.5) for z in (-0.5, 0, 0.5) for y in (-0.3, 0.1)])
    shift = fit_eye(eye, old, Surface(sunk, T), np.zeros(3))
    assert abs(shift[1] + 0.4) < 1e-3, shift                    # as deep under the skin as before
    assert abs(shift[0]) < 0.05 and abs(shift[2]) < 0.05, shift  # held where the skin around it took it otherwise
    far = fit_eye(eye, old, Surface(V + np.array([0, -5.0, 0]), T), np.zeros(3))
    assert abs(np.linalg.norm(far) - 1.0) < 1e-6                # never moved past EYE_MAX_FIT


def test_every_eye_shape_of_one_side_moves_together():
    from integrum.bake import _crosses_middle
    pts = np.array([[-2.0, 0, 0], [-1.0, 0, 0], [1.0, 0, 0], [2.0, 0, 0]])
    assert not _crosses_middle(pts, [[0, 1, 0], [2, 3, 2]])                  # two separate eyes
    assert _crosses_middle(pts, [[0, 1, 2]])                                  # one piece over both
    assert not _crosses_middle(pts, [])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
