"""Corpus Translatum's preset list: read and written, -Refit presets going with their base, the load order's 3BA
presets listed for the picker, and the presets step converting only what a list names.

    python -I tests/test_translatum_presetlist.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from translatum import presetlist as pl  # noqa: E402
from translatum import presets as P  # noqa: E402

OSP = ('<?xml version="1.0"?><SliderSetInfo version="1"><SliderSet name="3BA"><DataFolder>3BA</DataFolder>'
       '<SourceFile>body.nif</SourceFile>'
       '<Slider name="Belly"><Data target="3BA">3BA.osd\\3BABelly</Data></Slider>'
       '<Slider name="Butt"><Data target="3BA">3BA.osd\\3BAButt</Data></Slider>'
       '<Slider name="Zap" zap="true"><Data target="3BA">3BA.osd\\Zap</Data></Slider>'
       '<Slider name="Hands"><Data target="Hands">3BA.osd\\HandsX</Data></Slider>'
       '</SliderSet></SliderSetInfo>')


def preset(name, group="3BA", slider="Belly"):
    return f'<Preset name="{name}" set="3BA"><Group name="{group}"/><SetSlider name="{slider}" size="big" value="40"/></Preset>'


class FakeGame:
    """The few GameFiles calls the preset list makes, over a folder of files."""
    def __init__(self, root, origins):
        self.root, self.origins = Path(root), origins

    def find(self, rel):
        p = self.root / rel.replace("\\", "/")
        return p if p.is_file() else None

    def walk(self, reldir):
        base = self.root / reldir.replace("\\", "/")
        return {str(p.relative_to(self.root)).replace("/", "\\"): p for p in base.rglob("*") if p.is_file()}

    def origin(self, path):
        return self.origins.get(Path(path).name, "")


def game(d):
    root = Path(d)
    sets = root / P.SETS_DIR.replace("\\", "/")
    sets.mkdir(parents=True)
    (sets / P.BA_SET[0]).write_text(OSP, encoding="utf-8")
    pre = root / P.PRESETS_DIR.replace("\\", "/")
    pre.mkdir(parents=True)
    (pre / "Curvy.xml").write_text("<SliderPresets>" + preset("Bombshell") + preset("Bombshell-Refit Push")
                                   + preset("Bombshell-Refit Hug") + preset("Female-Refit Push")
                                   + preset("Lonely-Refit Push") + "</SliderPresets>", encoding="utf-8")
    (pre / "Other.xml").write_text("<SliderPresets>" + preset("Athletic") + preset("Mine (UBE)", "UBE")
                                   + preset("Hands only", slider="Hands") + preset("Bombshell") + "</SliderPresets>",
                                   encoding="utf-8")
    return FakeGame(root, {"Curvy.xml": "Curvy Presets", "Other.xml": "Other Presets"})


def test_list_round_trip():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "sub" / "presets.toml"
        assert pl.read(path) == []
        pl.save(path, ['Quote "this"', "Back\\slash", "bombshell", "Bombshell"])
        assert pl.read(path) == ['Quote "this"', "Back\\slash", "bombshell"]
        path.write_text("[[preset]]\nnope = 1\n", encoding="utf-8")
        try:
            pl.read(path)
            raise AssertionError("a preset without a name was read")
        except pl.BadList:
            pass
        path.write_text("[[preset\n", encoding="utf-8")
        try:
            pl.read(path)
            raise AssertionError("broken TOML was read")
        except pl.BadList:
            pass


def test_refit_presets_go_with_their_base():
    assert pl.base_of("Bombshell-Refit Push") == "Bombshell"
    assert pl.base_of("Female-Refit Push") is None and pl.base_of("Bombshell") is None
    wanted = {"bombshell", "female-refit push"}
    assert pl.chosen("Bombshell", wanted) and pl.chosen("BOMBSHELL-Refit Hug", wanted)
    assert pl.chosen("Female-Refit Push", wanted) and not pl.chosen("Female-Refit Hug", wanted)
    assert not pl.chosen("Athletic", wanted)


def test_the_picker_lists_3ba_presets_with_their_refits_counted():
    with tempfile.TemporaryDirectory() as d:
        g = game(d)
        assert pl.ba_slider_names(g) == {"Belly", "Butt"}
        rows = {r["name"]: r for r in pl.available(g)}
        assert set(rows) == {"Athletic", "Bombshell", "Female-Refit Push", "Lonely-Refit Push"}, rows
        assert rows["Bombshell"]["refits"] == 2 and rows["Bombshell"]["mod"] == "Curvy Presets"
        assert rows["Bombshell"]["file"] == "Curvy.xml"            # the first file of the two that hold it


def test_a_run_converts_only_the_listed_presets():
    saved = {n: getattr(P, n) for n in ("load_body", "build_table", "read_obody_rules")}
    P.load_body = lambda g, which: None
    P.build_table = lambda ba, ube: {"ba_defaults": {"Belly": [0, 0], "Butt": [0, 0]}, "ba": {}, "ube": [],
                                     "defaults": {"small": [], "big": []}, "left_out": []}
    P.read_obody_rules = lambda g, log=print: {}
    try:
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as o:
            g = game(d)
            g.origin = lambda path: ""
            n, _ = P.run(g, o, log=lambda *a: None, only=["bombshell"])
            names = sorted(p.split('"')[1] for f in (Path(o) / P.PRESETS_DIR.replace("\\", "/")).iterdir()
                           for p in f.read_text(encoding="utf-8-sig").split("<Preset ")[1:])
            assert names == ["Bombshell (UBE)", "Bombshell (UBE)", "Bombshell (UBE)-Refit Hug",
                             "Bombshell (UBE)-Refit Push"], names
            n_all, _ = P.run(g, o, log=lambda *a: None)
            assert n_all == 7 and n == 4, (n, n_all)
    finally:
        for k, v in saved.items():
            setattr(P, k, v)


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
