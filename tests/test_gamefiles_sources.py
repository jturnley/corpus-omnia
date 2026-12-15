"""gamefiles.GameFiles on a Vortex deployment, a plain Data folder and MO2: which copy wins, left-out mods falling
through, "move" deployments and deleted staging folders, the order learned from deployments, origins, the
store-specific plugins.txt folder, and a missing plugins.txt.

    python -I tests/test_gamefiles_sources.py
"""
import gc
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gamefiles  # noqa: E402

HEAD = r"meshes\actors\character\facegendata\facegeom\skyrim.esm\00013bbd.nif"


def _w(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class Fixture:
    """A game folder with Data, a Vortex staging folder, and a LOCALAPPDATA of its own (plugins.txt, learned order)."""

    def __init__(self, d, plugins="*Skyrim.esm\n*ModB.esp\n"):
        self.d = Path(d)
        self.data = self.d / "game" / "Data"
        self.staging = self.d / "staging"
        self.local = self.d / "local"
        os.environ["LOCALAPPDATA"] = str(self.local)
        _w(self.data / "Skyrim.esm")
        _w(self.data / "vanilla.txt", "vanilla")
        _w(self.local / "Skyrim Special Edition" / "plugins.txt", plugins)
        self.deployed = {}

    def mod(self, name, files):
        for f in files:
            _w(self.staging / name / f, name)

    def deploy(self, winners, move=False):
        """{rel: mod}: writes each winner's file into Data and the manifest. With move, staging keeps placeholders."""
        for rel in list(self.deployed):
            (self.data / rel).unlink(missing_ok=True)
        self.deployed = {gamefiles.norm(r): m for r, m in winners.items()}
        for rel, mod in winners.items():
            _w(self.data / rel, mod)
            if move:
                src = self.staging / mod / rel
                src.unlink()
                _w(src.with_name(src.name + gamefiles.VORTEX_PLACEHOLDER), "")
        (self.data / gamefiles.VORTEX_MANIFEST).write_text(json.dumps({
            "version": 1, "stagingPath": str(self.staging), "targetPath": str(self.data),
            "deploymentMethod": "move_activator" if move else "hardlink_activator",
            "files": [{"relPath": r, "source": m, "target": "", "time": 0} for r, m in winners.items()]}),
            encoding="utf-8")

    def game(self, **kw):
        g = gamefiles.GameFiles(data=str(self.data), **kw)
        return g


def _text(p):
    return p.read_text(encoding="utf-8") if p else None


def _basic(d):
    f = Fixture(d)
    f.mod("Mod A", [HEAD, "a.txt"])
    f.mod("Mod B", [HEAD, "ModB.esp"])
    f.mod("Mod C", ["c.txt", "corpus_renovatum.stamp"])
    f.deploy({HEAD: "Mod B", "a.txt": "Mod A", "ModB.esp": "Mod B", "c.txt": "Mod C",
              "corpus_renovatum.stamp": "Mod C"})
    return f


def test_vortex_winner_origin_and_fallthrough():
    with tempfile.TemporaryDirectory() as d:
        f = _basic(d)
        g = f.game()
        assert g.manager == "vortex" and g.mods_dir == f.staging
        head = g.find(HEAD)
        assert _text(head) == "Mod B" and g.origin(head) == "Mod B"
        assert head.is_relative_to(f.staging), "a deployed file is read from its mod's folder"
        assert g.origin(f.data / HEAD) == "Mod B", "the deployed copy in Data is attributed to its mod"
        assert g.origin(g.find("vanilla.txt")) == gamefiles.GAME_DATA
        assert [p for p, _ in g.plugins] == ["Skyrim.esm", "ModB.esp"]
        assert g.generated_outputs(["corpus_renovatum.stamp"]) == ["Mod C"]
        assert [m for m, _ in g.copies(HEAD)] == ["Mod B", "Mod A"]
        assert [m for m, _ in g.copies(HEAD, skip={"Mod B"})] == ["Mod A"]
        g2 = f.game(exclude_mods=["Mod B"])
        assert _text(g2.find(HEAD)) == "Mod A", "a left-out mod's file falls through to the next mod"
        assert g2.find("ModB.esp") is None, "and a file only it has isn't read from Data either"
        assert [p for p, _ in g2.plugins] == ["Skyrim.esm"]
        assert _text(g2.walk(r"meshes\actors")[gamefiles.norm(HEAD)]) == "Mod A"


def test_fully_overridden_mod_still_falls_through():
    """A mod whose every file is overridden won nothing in the deployment, yet is what lies under the winner."""
    with tempfile.TemporaryDirectory() as d:
        f = Fixture(d)
        f.mod("NPC Mod", [HEAD])
        f.mod("Output", [HEAD, "out.txt"])
        f.deploy({HEAD: "Output", "out.txt": "Output"})
        g = f.game(exclude_mods=["Output"])
        assert _text(g.find(HEAD)) == "NPC Mod"
        assert g.ambiguous == [gamefiles.norm(HEAD)], "it won nothing, so it might be disabled: said so"


def test_move_deployment_and_deleted_staging():
    with tempfile.TemporaryDirectory() as d:
        f = Fixture(d, "*Skyrim.esm\n*ModB.esp\n")
        f.mod("Mod B", [HEAD, "ModB.esp", "ModB.bsa"])
        f.deploy({HEAD: "Mod B", "ModB.esp": "Mod B", "ModB.bsa": "Mod B"}, move=True)
        g = f.game()
        assert _text(g.find(HEAD)) == "Mod B" and g.find(HEAD).is_relative_to(f.data), "moved: read from Data"
        assert [p for p, _ in g.plugins] == ["Skyrim.esm", "ModB.esp"]
        assert not any(k.endswith(gamefiles.VORTEX_PLACEHOLDER) for k in g.walk("meshes"))
        assert g.origin(g.find(HEAD)) == "Mod B"
    with tempfile.TemporaryDirectory() as d:
        f = _basic(d)
        import shutil
        shutil.rmtree(f.staging / "Mod B")
        g = f.game()
        assert _text(g.find(HEAD)) == "Mod B", "staging copy deleted after deploying: Data's copy is what loads"


def test_order_learned_and_remembered():
    """Under a left-out winner, the copy that won when both lower mods were deployed together wins, even after the
    deployment changes so it no longer shows that."""
    with tempfile.TemporaryDirectory() as d:
        f = Fixture(d)
        f.mod("Alpha", [HEAD, "a.txt"])
        f.mod("Zed", [HEAD, "z.txt"])
        f.deploy({HEAD: "Zed", "a.txt": "Alpha", "z.txt": "Zed"})        # Zed ranks above Alpha
        g = f.game()
        assert _text(g.find(HEAD)) == "Zed"
        g.copies(HEAD)
        gamefiles.save_vortex_order()
        gamefiles._EDGES.clear()                  # as a new process would start: only the file remembers
        f.mod("Top", [HEAD, "t.txt"])
        f.deploy({HEAD: "Top", "a.txt": "Alpha", "z.txt": "Zed", "t.txt": "Top"})
        g = f.game(exclude_mods=["Top"])
        assert _text(g.find(HEAD)) == "Zed", "remembered: Zed over Alpha"
        assert g.ambiguous == []
    with tempfile.TemporaryDirectory() as d:     # never seen together: the first by name, and said so
        f = Fixture(d)
        f.mod("Alpha", [HEAD, "a.txt"])
        f.mod("Zed", [HEAD, "z.txt"])
        f.mod("Top", [HEAD, "t.txt"])
        f.deploy({HEAD: "Top", "a.txt": "Alpha", "z.txt": "Zed", "t.txt": "Top"})
        g = f.game(exclude_mods=["Top"])
        assert _text(g.find(HEAD)) == "Alpha" and g.ambiguous == [gamefiles.norm(HEAD)]


def test_left_out_winner_deleted_from_staging():
    with tempfile.TemporaryDirectory() as d:
        f = Fixture(d)
        f.mod("Mod A", [HEAD, "a.txt"])
        f.mod("X", [HEAD])
        f.deploy({HEAD: "X", "a.txt": "Mod A"})
        import shutil
        shutil.rmtree(f.staging / "X")
        assert _text(f.game(exclude_mods=["X"]).find(HEAD)) == "Mod A"


def test_order_does_not_depend_on_what_was_asked_first():
    y, z = r"meshes\d1\y.nif", r"meshes\d2\z.nif"
    with tempfile.TemporaryDirectory() as d:
        f = Fixture(d)
        f.mod("A", [y, z, "a.txt"])
        f.mod("B", [y, z, "b.txt"])
        f.mod("X", [z])
        f.deploy({y: "B", z: "X", "a.txt": "A", "b.txt": "B"})
        one = f.game(exclude_mods=["X"])
        got1 = _text(one.find(z))
        gamefiles._EDGES.clear()
        two = f.game(exclude_mods=["X"])
        two.copies(y)
        got2 = _text(two.find(z))
        assert got1 == got2 == "B", (got1, got2)


def test_bad_order_file_and_no_leak():
    import weakref
    with tempfile.TemporaryDirectory() as d:
        f = _basic(d)
        gamefiles._EDGES.clear()
        for bad in ("[]", "null", "{\"x\": [[1, 2]]}", "{broken"):
            gamefiles._edges_file().parent.mkdir(parents=True, exist_ok=True)
            gamefiles._edges_file().write_text(bad, encoding="utf-8")
            gamefiles._EDGES.clear()
            g = f.game(exclude_mods=["Mod B"])
            assert _text(g.find(HEAD)) == "Mod A"
        ref = weakref.ref(g.vortex)
        del g
        gc.collect()
        assert ref() is None, "nothing keeps a reader alive once it's dropped"
        gamefiles.save_vortex_order()
        json.loads(gamefiles._edges_file().read_text(encoding="utf-8"))


def test_stale_order_is_not_reused():
    """A mod gains a file that loses its conflict: the winner the deployment names is still read."""
    with tempfile.TemporaryDirectory() as d:
        f = Fixture(d)
        f.mod("Alpha", ["a.txt"])
        f.mod("Beta", [HEAD, "b.txt"])
        f.deploy({HEAD: "Beta", "a.txt": "Alpha", "b.txt": "Beta"})
        assert _text(f.game().find(HEAD)) == "Beta"
        f.mod("Alpha", [HEAD])
        f.deploy({HEAD: "Beta", "a.txt": "Alpha", "b.txt": "Beta"})
        assert _text(f.game().find(HEAD)) == "Beta"


def test_plain_data_folder_and_missing_plugins_txt():
    with tempfile.TemporaryDirectory() as d:
        f = _basic(d)
        (f.data / gamefiles.VORTEX_MANIFEST).unlink()
        g = f.game()
        assert g.manager == "data" and g.mods_dir is None
        assert _text(g.find(HEAD)) == "Mod B" and g.origin(g.find(HEAD)) == gamefiles.PLAIN_DATA
        assert g.copies(HEAD) == [(gamefiles.PLAIN_DATA, f.data / HEAD)]
        (f.local / "Skyrim Special Edition" / "plugins.txt").unlink()
        g = f.game()
        assert [p for p, _ in g.plugins] == ["Skyrim.esm"], "no plugins.txt: only the implicit plugins"


def test_store_specific_plugins_folder():
    with tempfile.TemporaryDirectory() as d:
        f = _basic(d)
        (f.data.parent / "goggame-1711230643.info").write_text("{}", encoding="utf-8")
        _w(f.local / "Skyrim Special Edition GOG" / "plugins.txt", "*Skyrim.esm\n")
        g = f.game()
        assert g.plugins_txt == f.local / "Skyrim Special Edition GOG" / "plugins.txt"
        assert [p for p, _ in g.plugins] == ["Skyrim.esm"]


def test_mo2_load_order_keeps_skyrim_esm():
    """find_top's first call builds its listing; it once lost the name it was asked for while doing so."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        game = d / "game"
        _w(game / "Data" / "Skyrim.esm")
        _w(game / "Data" / "Update.esm")
        _w(d / "mo2" / "mods" / "M" / "M.esp")
        _w(d / "mo2" / "profiles" / "P" / "modlist.txt", "+M\n")
        _w(d / "mo2" / "profiles" / "P" / "plugins.txt", "*M.esp\n")
        (d / "mo2" / "ModOrganizer.ini").write_text(
            "[General]\ngamePath=@ByteArray(" + str(game).replace("\\", "\\\\") + ")\nselected_profile=P\n",
            encoding="utf-8")
        g = gamefiles.GameFiles(mo2=str(d / "mo2"))
        assert [p for p, _ in g.plugins] == ["Skyrim.esm", "Update.esm", "M.esp"], g.plugins


def test_backup_of_data_files_an_output_replaces():
    import outdir
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        data, out = d / "Data", d / "out" / "Corpus Renovatum Output"
        _w(data / HEAD, "original")
        _w(out / HEAD, "new")
        _w(out / "corpus_renovatum.stamp", "")
        backup, n = outdir.backup_originals(out, data)
        assert n == 1 and _text(backup / HEAD) == "original"
        listed = (backup / outdir.UNDO_LIST).read_text(encoding="utf-8").split()
        assert "corpus_renovatum.stamp" in listed and len(listed) == 2, listed
        _w(data / HEAD, "updated by its mod")                     # a later run backs up what Data holds then
        (out / HEAD).unlink()
        _w(out / "other.txt", "")
        backup, n = outdir.backup_originals(out, data)
        assert n == 0 and not (backup / HEAD).exists(), "rebuilt: nothing stale is kept"


def test_not_a_data_folder():
    with tempfile.TemporaryDirectory() as d:
        try:
            gamefiles.GameFiles(data=d)
        except FileNotFoundError:
            pass
        else:
            raise AssertionError("a folder without Skyrim.esm must be refused")


def test_copies_fall_back_to_a_bsa_copy():
    """High Poly Head ships MaleHead.nif only in its BSA: copies(archives=True) and has() find it there, after every
    loose copy, as the game ranks them."""
    with tempfile.TemporaryDirectory() as d:
        f = _basic(d)
        g = f.game()
        packed = r"meshes\packed.nif"
        g.find_archived = lambda rel: Path(d) / "High Poly Head.bsa" if gamefiles.norm(rel) in (
            gamefiles.norm(packed), gamefiles.norm(HEAD)) else None
        g.read_archived = lambda bsa, key: b"from the archive"
        assert g.copies(packed) == [] and g.has(packed) and not g.has(r"meshes\nowhere.nif")
        got = g.copies(packed, archives=True)
        assert [m for m, _ in got] == ["High Poly Head.bsa"] and got[0][1].read_bytes() == b"from the archive"
        assert [m for m, _ in g.copies(HEAD, archives=True)] == ["Mod B", "Mod A", "High Poly Head.bsa"]
        assert [m for m, _ in g.copies(HEAD, skip={"High Poly Head.bsa"}, archives=True)] == ["Mod B", "Mod A"]


if __name__ == "__main__":          # runnable without pytest
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            gc.collect()
            print("ok", name)
