"""Corpus lists changed from the mod picker or the mods command (integrum.corpuslist): which mods are listed, that a
saved list changes only its plain [[mod]] entries (comments, settings, packs, pools and their order stay), case,
face counts and the command line.

    python -I tests/test_integrum_corpuslist.py
"""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from integrum import corpuslist  # noqa: E402
from integrum.corpus import load_config  # noqa: E402

HAND_WRITTEN = '''# my own notes about this list
[settings]
base = "HPH+"
one_face_per_npc = true     # the first source wins

# the folder entry goes first on purpose
[[mod]]
name = "Vanilla Faces"
kind = "folder"
path = 'C:\\Mods\\Vanilla "Faces"'

[[mod]]
name = "Second"
note = "kept"

# a comment about First
[[mod]]
name = "First"

[[pool]]
name = "humans"
groups = ["NordRace_F", "ImperialRace_F"]

[related]
"dark elf" = ["DarkElfRace"]
'''


def write(d, text):
    path = Path(d) / "corpus.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_installed_mods_leave_out_outputs_and_separators():
    with tempfile.TemporaryDirectory() as d:
        mods = Path(d) / "mods"
        for n in ("NITHI - Whiterun", "Old Faces", "Corpus Renovatum Output-1-0", "Hair"):
            (mods / n).mkdir(parents=True)
        (mods / "Corpus Renovatum Output-1-0" / "corpus_renovatum.stamp").write_text("", encoding="utf-8")
        prof = Path(d) / "profiles" / "Main"
        prof.mkdir(parents=True)
        (prof / "modlist.txt").write_text(
            "+NITHI - Whiterun\n-Old Faces\n+Faces_separator\n+Corpus Renovatum Output\n+Corpus Renovatum Output-1-0\n"
            "+Corpus Integrum Output\n+Hair\n", encoding="utf-8")
        g = SimpleNamespace(mods_dir=str(mods), manager="mo2", profiles_dir=str(prof.parent), profile="Main",
                            enabled_roots=[("<overwrite>", "o")])
        assert corpuslist.installed_mods(g) == [("NITHI - Whiterun", True), ("Old Faces", False), ("Hair", True)]
    assert corpuslist.installed_mods(SimpleNamespace(mods_dir=None, enabled_roots=[("Data", "d")])) == []


def test_saving_changes_only_the_plain_entries():
    with tempfile.TemporaryDirectory() as d:
        path = write(d, HAND_WRITTEN)
        done = corpuslist.save(path, ["second", "Third"], ["Third", "First", "Second"])
        kept, added, removed, resexed = done
        assert kept == ["Second"] and added == ["Third"] and removed == ["First"] and resexed == []
        text = path.read_text(encoding="utf-8")
        assert "# my own notes about this list" in text and "# the first source wins" in text
        assert "# the folder entry goes first on purpose" in text and 'note = "kept"' in text
        assert 'name = "First"' not in text and "# a comment about First" in text   # its block goes, the comment above it stays
        cfg = load_config(path)
        assert cfg["mods"] == ["Vanilla Faces", "Second", "Third"]          # the folder entry still comes first
        assert cfg["one_face_per_npc"] is True and cfg["max_share_per_mod"] == 1.0   # no defaults slipped in
        assert cfg["related"] == {"dark elf": ["DarkElfRace"]}
        assert corpuslist.read(path)[1]["pool"] == [{"name": "humans", "groups": ["NordRace_F", "ImperialRace_F"]}]
        assert not (Path(d) / "corpus.toml.tmp").exists()


def test_no_change_writes_nothing_and_case_counts_as_the_same_mod():
    with tempfile.TemporaryDirectory() as d:
        path = write(d, HAND_WRITTEN)
        os.utime(path, (1, 1))
        assert corpuslist.save(path, ["SECOND", "first"], ["First", "Second"]) is None
        assert os.path.getmtime(path) == 1


def test_new_list_has_the_defaults_and_odd_names_survive():
    with tempfile.TemporaryDirectory() as d:
        odd = 'Odd "Quoted" \\ Mod\tTab \u00e9'
        corpuslist.save(Path(d) / "sub" / "corpus.toml", ["A Mod", odd], ["A Mod", odd])
        cfg = load_config(Path(d) / "sub" / "corpus.toml")
        assert cfg["mods"] == ["A Mod", odd] and cfg["base"] == "HPH+" and cfg["min_group_size"] == 40
        assert "human" in cfg["related"]
        assert corpuslist.save(Path(d) / "empty.toml", [], []) is None and not (Path(d) / "empty.toml").exists()


def test_lists_that_cant_be_used():
    with tempfile.TemporaryDirectory() as d:
        for text, code in (('mod = "x"\n', "not_tables"), ("[[mod]]\nkind = \"folder\"\n", "no_name"),
                           ("[[mod\n", "not_toml")):
            try:
                corpuslist.read(write(d, text))
            except corpuslist.BadList as e:
                assert e.args[0] == code, (text, e.args)
                assert str(Path(d)) in corpuslist.message(Path(d) / "corpus.toml", e)
            else:
                raise AssertionError(text)
        (Path(d) / "corpus.toml").write_bytes("[[mod]]\nname = \"x\"\n".encode("utf-16"))
        try:
            corpuslist.read(Path(d) / "corpus.toml")
        except corpuslist.BadList as e:
            assert e.args[0] == "not_utf8"


def test_face_counts_from_the_reports():
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "corpus_renovatum_report.csv").write_text(
            "file,source,kind,status\na,NITHI,HPH,ok\nb,NITHI,HPH,ok\nc,NITHI,vanilla,ok\nd,Other,HPH,skipped\n",
            encoding="utf-8")
        (Path(d) / "hph_male_plus_facegen.csv").write_text(
            "file,source,layout,status\ne,NITHI,HPH male,ok\nf,Men,HPH male,ok\n", encoding="utf-8")
        assert corpuslist.face_counts(d) == {"NITHI": 3, "Men": 1}
    assert corpuslist.face_counts(None) == {}


def test_face_counts_take_ube_heads_too_each_npc_once():
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "corpus_renovatum_report.csv").write_text(
            "file,source,kind,status,target\na,NITHI,HPH,ok,HPH+\nb,NITHI,HPH,ok,HPH+\n", encoding="utf-8")
        with tempfile.TemporaryDirectory() as u:
            (Path(u) / "corpus_renovatum_report.csv").write_text(
                "file,source,kind,status,target\nb,NITHI,HPH,ok,UBE\nc,NITHI,HPH,ok,UBE\n", encoding="utf-8")
            assert corpuslist.face_counts(d, "") == {"NITHI": 2} and corpuslist.face_counts(d, u) == {"NITHI": 3}


def test_mods_command():
    import integrum.shared as shared
    real = (shared.game_files, shared.renovatum_dir)
    with tempfile.TemporaryDirectory() as d:
        g = SimpleNamespace(mods_dir=d, manager="vortex", enabled_roots=[
            ("NITHI - Whiterun", "a"), ("NITHI - Riften", "b"), ("NITHI Patches", "c"), ("Hair", "d")])
        (Path(d) / "corpus_renovatum_report.csv").write_text(
            "file,source,kind,status\na,NITHI - Whiterun,HPH,ok\nb,NITHI - Riften,HPH,ok\n", encoding="utf-8")
        shared.game_files, shared.renovatum_dir = (lambda key, **kw: g), (lambda args, g: d)
        try:
            path = Path(d) / "corpus.toml"

            def run(**kw):
                said = []
                a = dict(mo2="x", data=None, profile=None, renovatum=None, corpus=path, search=None, with_faces=False,
                         add=[], add_matching=[], remove=[])
                a.update(kw)
                return corpuslist.run(SimpleNamespace(**a), said.append), said

            def names():
                return corpuslist.listed(corpuslist.read(path)[1])

            rc, said = run(add_matching=["nithi"], with_faces=True)
            assert rc == 0 and names() == ["NITHI - Whiterun", "NITHI - Riften"], said
            rc, said = run(search="nithi")
            assert rc == 0 and said[0].startswith("[x] NITHI - Whiterun") and said[2] == "[ ] NITHI Patches", said
            rc, said = run(add=["nithi patches"], remove=["NITHI - RIFTEN"])
            assert rc == 0 and names() == ["NITHI - Whiterun", "NITHI Patches"], said
            rc, said = run(add=["Not Installed"])
            assert rc == 2 and names() == ["NITHI - Whiterun", "NITHI Patches"]
            rc, said = run(remove=["Typo Mod"])
            assert rc == 0 and "Typo Mod" in said[0] and "wasn't changed" in said[1], said
            rc, said = run(add=["NITHI - WHITERUN"])                  # already listed, in another case
            assert rc == 0 and names() == ["NITHI - Whiterun", "NITHI Patches"], said
            rc, said = run(add=["NITHI - Riften"], sex="F")            # women only; an old entry too
            assert rc == 0 and corpuslist.sexes(corpuslist.read(path)[1]) == {"NITHI - Riften": "F"}, said
            rc, said = run(search="nithi")
            assert said[1] == "[F] NITHI - Riften (1 face)" and "[F]" in said[-1], said
            rc, said = run(add=["NITHI - Riften"], sex="both")
            assert rc == 0 and corpuslist.sexes(corpuslist.read(path)[1]) == {}, said
        finally:
            shared.game_files, shared.renovatum_dir = real



def test_one_sex_entries_are_written_and_changed_in_place():
    with tempfile.TemporaryDirectory() as d:
        path = write(d, HAND_WRITTEN)
        done = corpuslist.save(path, ["Second", "First", "Women Mod"], ["First", "Second", "Women Mod"],
                               {"second": "M", "Women Mod": "F"})
        assert done == (["Second", "First"], ["Women Mod"], [], ["Second"]), done
        cfg = load_config(path)
        assert cfg["sexes"] == {"Second": "M", "Women Mod": "F"} and cfg["mods"][-1] == "Women Mod"
        text = path.read_text(encoding="utf-8")
        assert 'note = "kept"' in text and "# a comment about First" in text
        assert corpuslist.save(path, ["Second", "First", "Women Mod"], [], {"second": "M"}) is None   # no change
        done = corpuslist.save(path, ["Second", "First", "Women Mod"], [], {"Second": None})        # back to both
        assert done[3] == ["Second"] and load_config(path)["sexes"] == {"Women Mod": "F"}
        done = corpuslist.save(path, ["Second", "First"], [])                                         # sexes kept
        assert load_config(path)["sexes"] == {} and done[2] == ["Women Mod"]
        before = path.read_text(encoding="utf-8")
        corpuslist.save(path, ["Second", "First"], [], {"First": "F"})
        assert path.read_text(encoding="utf-8").count("sex = ") == 1
        corpuslist.save(path, ["Second", "First"], [], {"First": None})
        assert path.read_text(encoding="utf-8") == before          # only the sex line came and went

if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
