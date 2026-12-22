"""Corpus Translatum's presets step: BodySlide's slider data read and written, the 3BA-to-UBE table built from two
bodies' sliders, and presets converted with it as BodySlide and OBody apply them, named and marked so that OBody takes
them as UBE presets.

    python -I tests/test_translatum_presets.py
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from translatum import presets as bp  # noqa: E402


def _grid(n=14, y=0.0):
    xs = np.linspace(-3, 3, n)
    verts = np.array([(x, y, z) for z in xs for x in xs], float)
    tris = [t for i in range(n - 1) for j in range(n - 1)
            for t in ((i * n + j, i * n + j + 1, (i + 1) * n + j), (i * n + j + 1, (i + 1) * n + j + 1, (i + 1) * n + j))]
    return verts, np.array(tris)


def _slider(field, small=0, big=0, invert=False, hidden=False):
    idx = np.flatnonzero(np.linalg.norm(field, axis=1) > 0)
    return dict(small=small, big=big, invert=invert, hidden=hidden, data=[(idx, field[idx])])


def test_osd_round_trip():
    diffs = {"BaseShapeBelly": (np.array([0, 5]), np.array([[0, 1, 0], [0.5, 0, -1.0]]))}
    got = bp.read_osd(bp.write_osd(diffs))
    assert np.array_equal(got["BaseShapeBelly"][0], [0, 5])
    assert np.allclose(got["BaseShapeBelly"][1], diffs["BaseShapeBelly"][1])


def test_slider_set_reads_each_sliders_data_for_the_shape():
    osp = ('<?xml version="1.0"?><SliderSetInfo version="1"><SliderSet name="S"><DataFolder>F</DataFolder>'
           '<SourceFile>body.nif</SourceFile>'
           '<Slider name="Belly" invert="true" small="100" big="0">'
           '<Data name="BodyBelly" target="Body" local="true">s.osd\\BodyBelly</Data>'
           '<Data name="OtherBelly" target="Other" local="true">s.osd\\OtherBelly</Data></Slider>'
           '<Slider name="Hide" zap="true"><Data target="Body">s.osd\\BodyHide</Data></Slider>'
           '</SliderSet></SliderSetInfo>')
    data = {"BodyBelly": (np.array([1]), np.array([[0, 2.0, 0]])), "BodyHide": (np.array([1]), np.array([[1.0, 0, 0]]))}
    folder, source, sl = bp.read_sliders(osp, "Body", lambda name: data)
    assert (folder, source, list(sl)) == ("F", "body.nif", ["Belly"])            # the zap slider isn't a shape
    assert sl["Belly"]["invert"] and sl["Belly"]["small"] == 1.0
    assert np.allclose(bp.delta(sl["Belly"], 3)[1], [0, -2.0, 0])                 # inverted: it takes away


def _table():
    """The table of _bodies(), held as lightly as a whole body's thousands of vertices hold it (a test sheet has a
    couple of hundred)."""
    import heads
    heads.load_pynifly()
    real, bp.HOLD = bp.HOLD, 1.0
    try:
        return bp.build_table(*_bodies())
    finally:
        bp.HOLD = real


def _bodies():
    """3BA-like and UBE-like bodies: two sheets a little apart. 3BA's Belly pushes the middle forward, its HipForward
    moves everything, its Labia slider the corner; UBE's Tummy makes the same bump as Belly, at twice the size."""
    bV, bT = _grid()
    uV, uT = _grid(y=0.05)
    mid = np.exp(-(bV[:, 0] ** 2 + bV[:, 2] ** 2))[:, None] * [0, 1.0, 0]
    corner = np.zeros_like(bV)
    corner[0] = [0, 1.0, 0]
    ba = (bV, bT, {"Belly": _slider(mid), "HipForward": _slider(np.tile([0, 1.0, 0], (len(bV), 1))),
                   "Labiapuffyness": _slider(corner), "AnkleSize": _slider(mid * 0.1, small=1.0)})
    ube = (uV, uT, {"Tummy": _slider(mid * 2), "Skinny": _slider(-mid, hidden=True, small=1.0),
                    "Vagina_spread": _slider(mid)})
    return ba, ube


def test_table_matches_by_shape_and_leaves_out_posture_and_genitals():
    t = _table()
    assert t["ube"] == ["Tummy"]            # hidden and genital UBE sliders are never used
    assert t["left_out"] == {"HipForward": "posture", "Labiapuffyness": "anatomy"}
    assert 0.4 < t["ba"]["Belly"][0] < 0.5 and t["match"]["Belly"] > 0.9    # half of UBE's bigger bump, held a little


def test_convert_keeps_defaults_as_bodyslide_and_obody_do():
    t = _table()
    p = ET.fromstring('<Preset name="P" set="x"><Group name="3BA"/>'
                      '<SetSlider name="Belly" size="big" value="100"/><SetSlider name="HipForward" size="big" '
                      'value="100"/><SetSlider name="AnkleSize" size="big" value="0"/>'
                      '<SetSlider name="FeetFeminine" size="small" value="50"/></Preset>')
    vals, notes = bp.convert(p, t)
    # small lists nothing 3BA has: every slider at its default (AnkleSize 100), so UBE stays at its defaults
    assert vals["small"] == {}
    assert 40 < vals["big"]["Tummy"] < 50
    assert notes == {"left_out": ["HipForward"], "unknown": ["FeetFeminine"], "clipped": []}
    huge = ET.fromstring('<Preset name="P" set="x"><SetSlider name="Belly" size="big" value="900"/></Preset>')
    vals, notes = bp.convert(huge, t)
    assert vals["big"]["Tummy"] == 200 and notes["clipped"] == ["Tummy"]
    # an additive refit is offsets: AnkleSize listed at 100 for small is its default, an offset of 0
    add = ET.fromstring('<Preset name="Female-Refit"><SetSlider name="AnkleSize" size="small" value="100"/>'
                        '<SetSlider name="Belly" size="small" value="-50"/></Preset>')
    vals, _ = bp.convert(add, t, additive=True)
    assert -25 < vals["small"]["Tummy"] < -20 and vals["big"] == {}


def test_every_converted_preset_tells_obody_it_is_for_ube():
    t = dict(_table())
    t["ube"] = t["ube"] + ["Hips p|n"]
    t["ba"] = {k: v + [0.0] for k, v in t["ba"].items()}
    t["defaults"] = {k: v + [0.0] for k, v in t["defaults"].items()}
    p = ET.fromstring('<Preset name="P"><SetSlider name="Belly" size="big" value="100"/></Preset>')
    vals, _ = bp.convert(p, t)
    assert vals["big"]["Hips p|n"] == 0 and any(bp.UBE_MARK.search(n) for n in vals["big"])


def test_refit_presets_keep_the_names_obody_pairs():
    assert bp.refit_name("AmBarbarian") == ("AmBarbarian (UBE)", False)
    assert bp.refit_name("AmBarbarian-Refit Push") == ("AmBarbarian (UBE)-Refit Push", False)
    assert bp.refit_name("Female-Refit") == ("UBE Female-Refit", True)
    assert bp.refit_name("Female-REFIT Heavy Armor") == ("UBE Female-REFIT Heavy Armor", True)


def test_obody_rules_name_the_ube_presets_too():
    rules = {"npc": {"Lydia": ["AmCurvaceous", "Other"], "Aela": ["Untouched"]},
             "raceFemale": {"NordRace": ["amcurvaceous"]},
             "npcFormID": {"Skyrim.esm": {"0001A696": ["AmSlender"]}},
             "refitOutfitPresetsFemale": {"Blades Armor": ["AmSlender-Refit Push"]},
             "blacklistedPresetsFromRandomDistribution": ["AmSlender", "-Zeroed Sliders-"]}
    names = {"AmCurvaceous": "AmCurvaceous (UBE)", "AmSlender": "AmSlender (UBE)",
             "AmSlender-Refit Push": "AmSlender (UBE)-Refit Push"}
    out = bp.mirror_rules(rules, names)
    assert out == {"npc": {"Lydia": ["AmCurvaceous", "Other", "AmCurvaceous (UBE)"]},
                   "raceFemale": {"00UBE_NordRace": ["AmCurvaceous (UBE)"]},
                   "npcFormID": {"Skyrim.esm": {"0001A696": ["AmSlender", "AmSlender (UBE)"]}},
                   "refitOutfitPresetsFemale": {"Blades Armor": ["AmSlender-Refit Push", "AmSlender (UBE)-Refit Push"]},
                   "blacklistedPresetsFromRandomDistribution": ["AmSlender (UBE)"]}


def test_only_3ba_presets_are_converted_and_written_for_ube():
    t = {"ba_defaults": {"Belly": [0, 0], "Butt": [0, 0]}}
    p = lambda body, group="3BA": ET.fromstring(f'<Preset name="P"><Group name="{group}"/>{body}</Preset>')
    assert bp.is_3ba(p('<SetSlider name="Belly" size="big" value="5"/>'), t)
    assert not bp.is_3ba(p('<SetSlider name="Belly" size="big" value="5"/>', "UBE"), t)
    assert not bp.is_3ba(p('<SetSlider name="Tummy" size="big" value="5"/>'), t)
    text = bp.preset_xml([('A & "B" (UBE)', {"small": {"Tummy": 3}, "big": {"Tummy": 40, "Hips": -10}})])
    root = ET.fromstring(text.split("\r\n", 1)[1])
    pr = root.find("Preset")
    assert pr.get("name") == 'A & "B" (UBE)' and pr.get("set") == bp.UBE_SET_NAME
    assert pr.find("Group").get("name") == "UBE"
    assert {(s.get("name"), s.get("size"), s.get("value")) for s in pr.findall("SetSlider")} == {
        ("Tummy", "small", "3"), ("Tummy", "big", "40"), ("Hips", "big", "-10")}


def test_a_folder_written_under_corpus_renovatum_is_taken_over():
    """The step wrote other file names while it was part of Corpus Renovatum: such a folder is still the step's, and
    its old table, report and OBody include file go, so OBody doesn't read the rules twice."""
    import tempfile
    saved = {n: getattr(bp, n) for n in ("load_body", "build_table", "find_presets", "read_obody_rules")}
    bp.load_body, bp.build_table = (lambda g, which: None), (lambda ba, ube: {"ba_defaults": {}})
    bp.find_presets, bp.read_obody_rules = (lambda g: {}), (lambda g, log=print: {})
    try:
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            old_inc = out / bp.OBODY_INCLUDES / bp.OLD_INCLUDE_FILE
            old_inc.parent.mkdir(parents=True)
            for f in (out / bp.OLD_FILES[0], out / bp.OLD_FILES[1], old_inc):
                f.write_text("{}", encoding="utf-8")
            bp.run(None, out, log=lambda *a: None)
            assert (out / bp.TABLE_FILE).is_file() and (out / bp.REPORT_FILE).is_file()
            assert not any((out / f).exists() for f in bp.OLD_FILES) and not old_inc.exists()
        with tempfile.TemporaryDirectory() as d:          # someone else's folder is still refused
            (Path(d) / "other.txt").write_text("x", encoding="utf-8")
            try:
                bp.run(None, d, log=lambda *a: None)
                raise AssertionError("a foreign folder was written to")
            except bp.NotFound:
                pass
    finally:
        for n, f in saved.items():
            setattr(bp, n, f)


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
