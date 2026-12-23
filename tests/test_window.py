"""The window's Women's heads page: the HPH+ and UBE conversions, what each shows and which jobs they start. Runs without
a screen (Qt's offscreen platform), with its own settings file and a made-up setup; no job is started.

accepted() is replaced here because only the user may tick the personal-use box; jobs() just lists command lines."""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

import detect  # noqa: E402
import outdir  # noqa: E402
import personal_use  # noqa: E402
from ube import presets as P  # noqa: E402
from ube import presetlist  # noqa: E402
from ui import window as W  # noqa: E402

APP = QApplication.instance() or QApplication([])
TMP = tempfile.TemporaryDirectory()
ROOT = Path(TMP.name)
os.environ["LOCALAPPDATA"] = str(ROOT / "local")    # never this PC's own preset list
W.LEGACY_SETTINGS = ROOT / "none.json"
W.Window.redetect = lambda self: None           # the setup is given below, not read from this PC


def window(saved=None, **found):
    W.SETTINGS = ROOT / "settings.json"
    W.SETTINGS.write_text(json.dumps({"folder": str(ROOT), "men_on": False, "output": str(ROOT / "mods" / "Reno"),
                                      **(saved or {})}), encoding="utf-8")
    w = W.Window()
    w.accepted = lambda: True
    f = detect.Found(found={k: True for k in detect.MODS}, manager="mo2", mods_dir=str(ROOT / "mods"), ube=True,
                     ube_physics=True)
    for k, v in found.items():
        setattr(f, k, v)
    w.detected(f, w.detect_serial)
    return w


def shown(x):
    return not x.isHidden()


def choose(w, hph, ube, smp=False):
    for row, on in ((w.w_convert, hph), (w.w_ube, ube), (w.w_smp, smp)):
        row.setChecked(on)


def test_there_are_three_tabs():
    w = window({"tab": 3})                      # saved on the tab that is gone
    assert [w.tabs.tabText(i) for i in range(w.tabs.count())] == [W.APP, W.RENOVATUM, W.INTEGRUM]
    assert w.tabs.currentIndex() == W.TAB_OMNIA


def test_each_conversion_shows_only_its_own_options():
    w = window()
    for hph in (False, True):
        for ube in (False, True):
            choose(w, hph, ube)
            assert shown(w.hph_box) == hph and shown(w.morphs_card) == hph and shown(w.ube) == ube
            assert shown(w.w_vanilla) == (hph or ube)
    assert w.w_convert.desc.text() == "For use with CBBE, 3BA or UNP bodies."
    assert w.w_ube.title.text() == "Convert to UBE head and body"
    w.w_on.setChecked(False)
    assert not shown(w.hph_box) and not shown(w.ube)
    w.w_on.setChecked(True)
    w.ube.only.setChecked(False)
    assert not shown(w.ube.list_row)
    w.ube.only.setChecked(True)
    assert shown(w.ube.list_row)


def test_jobs_for_each_choice():
    w = window()
    kinds = lambda dry=False: [k for k, _ in w.jobs(dry)]
    choose(w, True, False, smp=True)
    assert kinds() == ["women"] and w.jobs(False)[0][1][0] == "both"
    choose(w, False, True, smp=True)            # physics goes to the UBE heads, not to a run of its own
    assert kinds() == ["ube_heads", "ube_presets"]
    choose(w, True, True, smp=True)
    assert kinds() == ["women", "ube_heads", "ube_presets"]
    choose(w, False, False, smp=True)
    assert w.jobs(False)[0][1][0] == "smp"
    choose(w, False, False)
    try:
        kinds()
        raise AssertionError("nothing is selected")
    except ValueError:
        pass


def test_ube_command_lines_parse_and_use_their_own_folders():
    from ube import ubeheads
    w = window()
    choose(w, False, True, smp=True)
    w.w_vanilla.setChecked(True)
    jobs = dict(w.jobs(True))
    a = ubeheads.parser().parse_args(jobs["ube_heads"])
    assert Path(a.out) == ROOT / "mods" / outdir.UBE_HEADS_NAME and a.physics and a.vanilla and a.dry_run
    b = P.parser().parse_args(jobs["ube_presets"])
    assert Path(b.out) == ROOT / "mods" / P.OUTPUT_NAME and b.dry_run and b.list is None
    assert all(personal_use.FLAG in x for x in jobs.values())
    w.found.ube_physics = False
    w.refresh_options()
    assert "--physics" not in dict(w.jobs(False))["ube_heads"] and shown(w.w_smp_note)
    w.ube.out_dir.setText(str(ROOT / "mine" / "Heads"))
    assert Path(P.parser().parse_args(dict(w.jobs(False))["ube_presets"]).out) == ROOT / "mine" / P.OUTPUT_NAME


def test_chosen_presets_need_a_list():
    w = window()
    choose(w, False, True)
    w.ube.list_file.setText(str(ROOT / "list.toml"))
    w.ube.only.setChecked(True)
    assert not w.run_btn.isEnabled() and "No preset is chosen" in w.why_not.text()
    presetlist.save(ROOT / "list.toml", ["Bombshell"])
    w.update_summary()
    assert w.run_btn.isEnabled(), w.why_not.text()
    assert P.parser().parse_args(dict(w.jobs(False))["ube_presets"]).list == str(ROOT / "list.toml")


def test_the_output_folder_can_be_reached_without_the_hph_conversion():
    w = window()
    choose(w, True, False)
    assert not shown(w.out_card)                # it's on the Women's heads page
    choose(w, False, True)
    assert not shown(w.out_card)                # nothing goes there
    w.m_on.setChecked(True)
    assert shown(w.out_card) and w.out_copy.text() == w.out_dir.text()
    w.out_copy.setText(str(ROOT / "other"))
    w.out_copy.changed.emit(w.out_copy.text())
    assert w.out_dir.text() == str(ROOT / "other") and dict(w.jobs(False))["men"]


def test_ube_needs_ube_and_only_its_own_output_disabled():
    w = window({"w_ube": True}, ube=False)
    # the choice is kept (never a physics run on High Poly Head's heads instead), says why, and can be turned off
    choose(w, False, True, True)
    assert w.w_ube.isChecked() and w.w_ube.switch.isEnabled() and shown(w.w_ube.note) and w.women_mode() is None
    assert not w.run_btn.isEnabled() and "UBE 2.0" in w.why_not.text()
    w.w_ube.setChecked(False)
    w.refresh_options()
    assert not w.w_ube.switch.isEnabled() and w.women_mode() == "smp"
    w = window(blocked="Corpus Renovatum's output is enabled")
    choose(w, True, False)
    assert shown(w.block) and not w.run_btn.isEnabled()
    choose(w, False, True)
    assert not shown(w.block) and w.run_btn.isEnabled(), w.why_not.text()
    w = window(blocked_ube="The UBE heads are enabled")
    choose(w, True, False)
    assert not shown(w.block)
    choose(w, True, True)
    assert shown(w.block) and not w.run_btn.isEnabled()


def test_the_result_says_to_enable_one_set():
    w = window()
    for ran, both in ((["women", "ube_heads", "ube_presets"], True), (["women"], False), (["ube_heads"], False)):
        w.ran_jobs = ran
        w.all_done()
        lines = w.result.text.text().split("\n")
        assert lines[0] == W.tool.one_set_note(), lines              # before anything to enable
        assert any("Or for the UBE set" in x for x in lines) == both
    men = ROOT / "men only"
    men.mkdir(exist_ok=True)
    (men / outdir.MARKERS["men"]).write_text("", encoding="utf-8")
    w.out_dir.setText(str(men))
    assert w.integ.renovatum_default(w.found) == str(men)            # Corpus Integrum reads that folder
    w.ran_jobs = ["men", "ube_heads"]
    w.all_done()
    text = w.result.text.text()                                      # the two belong together
    assert "Or for the UBE set" not in text and "Female Heads" not in text and "UBE NPCs" in text
    w.ran_jobs = ["men"]
    w.all_done()
    assert W.tool.one_set_note() not in w.result.text.text()
    (men / W.tool.STAMP).write_text("x", encoding="utf-8")           # women's heads of an earlier run are in it too
    w.all_done()
    assert w.result.text.text().startswith(W.tool.one_set_note())


def test_the_ube_heads_mod_is_looked_for_once():
    import ui.integrum_tab as T
    w, real, n = window(), T.ube_output, []
    T.ube_output = lambda *a: n.append(1)
    try:
        w.integ.forget_ube_heads()
        for _ in range(3):
            assert w.integ.ube_heads(w.found) == ""
        assert len(n) == 1
    finally:
        T.ube_output = real


def test_settings_are_kept_and_the_old_tabs_are_read():
    old = {"translatum": {"output": str(ROOT / "mods" / P.OUTPUT_NAME), "output_auto": True,
                          "list": str(ROOT / "my list.toml"), "only": True}}
    w = window(old)
    assert w.ube.only.isChecked() and w.ube.list_file.text() == str(ROOT / "my list.toml")
    assert not w.w_ube.isChecked()              # never switched on by itself
    assert Path(w.ube.out_dir.text()) == ROOT / "mods" / outdir.UBE_HEADS_NAME
    w.w_ube.setChecked(True)
    w.ube.out_dir.setText(str(ROOT / "mine" / "Heads"))
    w.save_settings()
    saved = json.loads(W.SETTINGS.read_text(encoding="utf-8"))
    assert "translatum" not in saved
    w = window(saved)
    assert w.w_ube.isChecked() and w.ube.only.isChecked() and w.ube.out_dir.text() == str(ROOT / "mine" / "Heads")


def test_a_list_kept_at_the_old_place_is_moved_once():
    old, names = presetlist.old_path(), ["Bombshell", "AmSlender"]
    presetlist.save(old, names)
    w = window({"translatum": {"list": str(old), "only": True, "output": "", "output_auto": True}})
    assert w.ube.list_path() == presetlist.default_path() != old and w.ube.listed() == names
    assert not old.exists() and not old.parent.exists()
    presetlist.save(old, ["Another"])               # a list already at the new place is never replaced
    assert presetlist.read(presetlist.default_path()) == names and old.exists()
    old.unlink()
    presetlist.default_path().unlink()


def test_open_output_opens_what_the_run_wrote():
    w = window()
    mods = ROOT / "mods"
    assert Path(w.output_of({"ube_presets"})) == mods / P.OUTPUT_NAME
    assert Path(w.output_of({"women", "neck"})) == mods / "Reno"
    assert Path(w.output_of({"ube_heads", "ube_presets"})) == mods
    assert Path(w.output_of({"women", "men", "ube_heads", "ube_presets", "neck"})) == mods


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
