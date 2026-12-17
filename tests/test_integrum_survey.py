"""Survey filters on made-up data: which vanilla-layout heads are targets and why the rest aren't.

    python -I tests/test_survey.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from integrum.records import Npc                     # noqa: E402
from integrum.survey import SKIP_TEXT, candidates    # noqa: E402

GEOM = "meshes\\actors\\character\\facegendata\\facegeom\\test.esp\\"


def _reports(folder, rows):
    head = "file,source,kind,status\n"
    (Path(folder) / "corpus_renovatum_report.csv").write_text(
        head + "".join(f"{GEOM}{oid}.nif,Test,{kind},ok\n" for oid, kind in rows), encoding="utf-8")
    (Path(folder) / "hph_male_plus_facegen.csv").write_text("file,source,layout,status\n", encoding="utf-8")


def test_filters():
    npcs = {
        ("test.esp", 0x01): Npc("Test.esp:000001", "Plain", True, "NordRace", "", False, 40.0),
        ("test.esp", 0x02): Npc("Test.esp:000002", "Kid", False, "NordRaceChild", "", False, 50.0),
        ("test.esp", 0x03): Npc("Test.esp:000003", "Feral", False, "NordRaceVampire", "", False, 50.0),
        ("test.esp", 0x04): Npc("Test.esp:000004", "Templated", False, "NordRace", "", True, 50.0),
        ("test.esp", 0x05): Npc("Test.esp:000005", "Khajiit", False, "KhajiitRace", "", False, 50.0),
        ("test.esp", 0x07): Npc("Test.esp:000007", "Overhauled", True, "NordRace", "", False, 50.0),
    }
    with tempfile.TemporaryDirectory() as d:
        _reports(d, [("00000001", "vanilla"), ("00000002", "vanilla"), ("00000003", "vanilla"),
                     ("00000004", "vanilla"), ("00000005", "vanilla"), ("00000006", "vanilla"),
                     ("00000007", "HPH")])
        out = candidates(d, npcs, {"NordRace_F": "NordRace_F_x", "NordRace_M": "NordRace_M_x"}, vampires=False)
    why = {t["file"].rsplit("\\", 1)[1]: t.get("skip") for t in out}
    assert "00000007.nif" not in why                       # an overhaul head is never a candidate
    assert why == {"00000001.nif": None, "00000002.nif": "child", "00000003.nif": "vampire race",
                   "00000004.nif": "face from a template", "00000005.nif": "no mapping for the group",
                   "00000006.nif": "no record"}, why
    assert all(k in SKIP_TEXT for k in why.values() if k)  # every reason has display text
    with tempfile.TemporaryDirectory() as d:                       # vampires on: a target, marked for the gaunt look
        _reports(d, [("00000003", "vanilla")])
        on = candidates(d, npcs, {"NordRace_M": "Men"}, vampires=True)
        unmeasured = candidates(d, npcs, {"NordRace_M": "Men"})
        unmapped = candidates(d, npcs, {}, vampires=True)
    assert "skip" not in on[0] and on[0]["group"] == "NordRace_M" and on[0]["vampire"], on
    assert unmeasured[0]["skip"] == "no vampire look" and unmapped[0]["skip"] == "no mapping for the group"
    assert "vampire" not in next(t for t in out if "skip" not in t)
    plain = next(t for t in out if "skip" not in t)
    assert plain["group"] == "NordRace_F" and plain["weight"] == 40.0


def test_mapped_groups_follow_pools():
    from integrum.survey import mapped_groups
    report = {"NordRace_M_L": {"best": "weight", "pairs": 300},
              "NordRace_F_L": {"pairs": 23, "status": "too_few", "mapping": "Women"},
              "OrcRace_F_L": {"mapping": "Women"},
              "WoodElfRace_M_L": {"pairs": 3, "status": "too_few"},
              "Women": {"pool": True, "best": "delta", "pairs": 46}}
    assert mapped_groups(report) == {"NordRace_M": "NordRace_M_L", "NordRace_F": "Women", "OrcRace_F": "Women"}


def test_take_and_missing_report():
    from integrum.survey import take
    w = [{"female": True, "form": f"T.esp:{i:06X}"} for i in range(30)]
    m = [{"female": False, "form": f"T.esp:{i:06X}"} for i in range(30, 60)]
    assert len(take(w, 20)) == 20 and len(take(m, 1)) == 1      # one sex only: the whole count is that sex
    both = take(w + m, 20)
    assert sum(t["female"] for t in both) == 10 and len(both) == 20
    assert len(take(w[:3] + m, 20)) == 20                       # few women: men fill the rest
    with tempfile.TemporaryDirectory() as d:                    # the men's report missing: no crash
        _reports(d, [("00000001", "vanilla")])
        (Path(d) / "hph_male_plus_facegen.csv").unlink()
        npcs = {("test.esp", 1): Npc("Test.esp:000001", "Plain", True, "NordRace", "", False, 40.0)}
        assert len(candidates(d, npcs, {"NordRace_F": "x"})) == 1


if __name__ == "__main__":
    test_filters()
    test_mapped_groups_follow_pools()
    test_take_and_missing_report()
    print("ok")
