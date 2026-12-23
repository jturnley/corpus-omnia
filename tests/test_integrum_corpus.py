"""Corpus helpers on made-up data: the HPH+ report reader and group alignment.

    python -I tests/test_corpus.py
"""
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from integrum.corpus import align_group, hphp_heads  # noqa: E402


def test_hphp_heads_reads_both_reports():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "hph_smp_report.csv").write_text(
            "file,source,head_shape,kind,action,status,detail,uv_diff\n"
            "a/1.nif,Mod A,H,HPH,hphp+smp,ok,,0\n"
            "a/2.nif,Mod A,H,HPH,,skipped,,0\n"
            "a/3.nif,Mod B,H,HPH,hphp+smp,ok,,0\n", encoding="utf-8")
        (d / "hph_male_plus_facegen.csv").write_text(
            "file,source,layout,head_shape,action,status,reason,detail\n"
            "a/4.nif,Mod A,HPH male,H,x,ok,,\n"
            "a/5.nif,Mod A,,,,skipped,not an HPH male head,\n", encoding="utf-8")
        got = hphp_heads(d, {"Mod A"})
    assert [p.name for p in got["Mod A"]] == ["1.nif", "4.nif"], got
    assert "Mod B" not in got


def test_align_group_removes_rotation():
    rng = np.random.default_rng(0)
    base = rng.normal(size=(40, 3))
    t = np.radians(10)
    R = np.array([[1, 0, 0], [0, np.cos(t), -np.sin(t)], [0, np.sin(t), np.cos(t)]])
    X = align_group([base, base @ R.T + 1.0, base])
    assert np.allclose(X[0], X[1], atol=1e-9) and np.allclose(X[0], X[2], atol=1e-9)



def test_one_face_per_npc_lets_the_first_source_win():
    from types import SimpleNamespace
    from integrum import corpus
    tris = np.array([[0, 1, 2]])
    npc = {f: SimpleNamespace(form=f, edid=f"N{f}", race="NordRace", female=True) for f in (1, 2, 3)}
    sources = {"New": [1, 2], "Old": [2, 3]}

    def items(src, mods_dir, mod, cfg, npcs, by_edid, renovatum=None, refs=None):
        for f in sources[mod]:
            yield npc[f], ("head", f"{f}.nif", f)

    real = corpus._items, corpus.read_item
    corpus._items, corpus.read_item = items, lambda task: (np.full((3, 3), float(task[2])), tris)
    try:
        for once, want in ((True, ([1, 2, 3], ["New", "New", "Old"], 1)), (False, ([1, 2, 2, 3], None, 0))):
            groups, skipped = corpus.collect("", ["New", "Old"], npc, {"one_face_per_npc": once}, log=lambda *_: None,
                                             workers=1)
            (g,) = groups.values()
            assert g["ids"] == want[0], g["ids"]
            assert g["paths"] == [f"{i}.nif" for i in want[0]]
            if want[1]:
                assert g["mods"] == want[1]
            assert skipped["covered"] == want[2]
    finally:
        corpus._items, corpus.read_item = real



def test_a_source_can_give_one_sex_only():
    """Women from one mod, men from another: an entry with sex = "F" gives no men's heads and the other way round,
    and a bad value stops with a message."""
    from types import SimpleNamespace
    from integrum import corpus
    tris = np.array([[0, 1, 2]])
    npc = {f: SimpleNamespace(form=f, edid=f"N{f}", race="NordRace", female=f % 2 == 1) for f in (1, 2, 3, 4)}

    def items(src, mods_dir, mod, cfg, npcs, by_edid, renovatum=None, refs=None):
        for f in (1, 2, 3, 4):
            yield npc[f], ("head", f"{mod}{f}.nif", f)

    real = corpus._items, corpus.read_item
    corpus._items, corpus.read_item = items, lambda task: (np.full((3, 3), float(task[2])), tris)
    try:
        groups, skipped = corpus.collect("", ["Women", "Men"], npc, {"sexes": {"Women": "F", "Men": "M"}},
                                         log=lambda *_: None, workers=1)
        by = {k.split("_")[1]: v for k, v in groups.items()}
        assert by["F"]["mods"] == ["Women", "Women"] and by["F"]["ids"] == [1, 3]
        assert by["M"]["mods"] == ["Men", "Men"] and by["M"]["ids"] == [2, 4]
        assert skipped["other sex"] == 4 and "other sex" in corpus.SKIP_TEXT
    finally:
        corpus._items, corpus.read_item = real
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "c.toml"
        f.write_text('[[mod]]\nname = "A"\nsex = "f"\n[[mod]]\nname = "B"\n', encoding="utf-8")
        assert corpus.load_config(f)["sexes"] == {"A": "F"}
        f.write_text('[[mod]]\nname = "A"\nsex = "women"\n', encoding="utf-8")
        try:
            corpus.load_config(f)
        except SystemExit as e:
            assert "A" in str(e)
        else:
            raise AssertionError("a bad sex must stop the step")

if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
