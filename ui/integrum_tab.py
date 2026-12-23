"""Corpus Integrum's tab: Setup (its folders and the corpus list), Steps (which steps to run and their
options) and Run. The game and profile, PyNifly and the worker count come from Corpus Omnia's Settings (the window).

The steps run one after another on a thread through corpus_integrum.main, as the command line does, and stop at the
first that fails. Step names are the command line's English keys; only their display is translated.

LLM agents take note: steps() refuses to start until the user has ticked the personal-use acceptance on Settings,
because Integrum's results are derived works for private use only. Ask the user; never tick it for them.
"""
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QHBoxLayout, QLineEdit, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QSpinBox)

import corpus_integrum as cli
import personal_use
from integrum import __version__
from integrum.pipeline import ORDER as STEPS, OUTPUT_MOD    # shared with the command line
from integrum.shared import MEN_STAMP, RENOVATUM_STAMPS, beside_men, is_ube_output, renovatum_output, ube_output
from integrum import corpuslist

from .i18n import noop, tr
from .shell import Page, Section
from .widgets import Banner, Card, OptionRow, PathField, field_row, label
from .worker import DONE, FAILED, _Stream

# STEPS: the order they run in (the guide's "Steps"); each needs what the ones before it wrote into the work folder.
TITLES = {
    "corpus": noop("Collect the corpus"),
    "vanilla": noop("Pair the game's own faces"),
    "model": noop("Fit the face models"),
    "mapping": noop("Learn the mapping"),
    "survey": noop("Find the NPCs that need a face"),
    "generate": noop("Make the new faces"),
    "bake": noop("Bake the FaceGen heads"),
    "check": noop("Check the output"),
}
SEXES = (("", noop("Women and men")), ("F", noop("Women only")), ("M", noop("Men only")))
SKINS = (("own", noop("Each NPC's own")), ("largest", noop("The corpus mod with the most heads")),
         ("mod", noop("One corpus mod")))
PAGE_RUN = 2


def default_work():
    from integrum.shared import default_work as shared
    return str(shared())


class StepWorker(QThread):
    """steps: [(step, argv)], each run through corpus_integrum.main. Signals: log(text, is_error), step(index, name),
    ended(index, name, code)."""
    log = Signal(str, bool)
    step = Signal(int, str)
    ended = Signal(int, str, str)

    def __init__(self, steps):
        super().__init__()
        self.steps = steps

    def run(self):
        old = sys.stdout, sys.stderr
        sys.stdout = _Stream(self.log.emit, False)
        sys.stderr = _Stream(self.log.emit, True)
        try:
            for i, (name, argv) in enumerate(self.steps):
                self.step.emit(i, name)
                try:
                    rc = cli.main(argv)
                except SystemExit as e:             # argparse, or a step stopping with its (translated) reason
                    if isinstance(e.code, int) or e.code is None:
                        rc = e.code or 0
                    else:
                        print(e.code, file=sys.stderr)
                        rc = 1
                except Exception:  # noqa: BLE001 (shown to the user, with the traceback in the log)
                    traceback.print_exc()
                    rc = 1
                code = DONE if not rc else FAILED
                self.ended.emit(i, name, code)
                if code != DONE:
                    break
        finally:
            sys.stdout, sys.stderr = old


class IntegrumTab(Section):
    auto_out = None             # the output folder's default as last filled in (see window.follow_default)
    auto_reno = None            # the same for Corpus Renovatum's output folder
    ran_out = None              # the output folder of the last run started, for its result banner
    def __init__(self, win, name, guide):
        super().__init__(name, tr("NPC Style Unifier"), __version__, guide=guide)
        self.win = win              # the window: its folder, profile, worker count and what was found
        self.worker = None
        self._ube_found = None      # (what was found, the UBE heads mod in it): ube_heads
        self.ran = []
        self.failed = False
        self.set_pages([(tr("Setup"), self.build_setup()), (tr("Steps"), self.build_steps()),
                        (tr("Run"), self.build_run())])
        self.on_show[PAGE_RUN] = self.refresh
        for f in (self.work, self.out_dir, self.corpus):
            f.changed.connect(lambda _: self.refresh())
        win.out_dir.changed.connect(lambda _: self.refresh())       # Corpus Renovatum's output, on its own tab
        for row in self.step_rows.values():
            row.toggled.connect(lambda _: self.refresh())

    # ================================================================ pages
    def build_setup(self):
        p = Page(tr("Setup"), tr("Corpus Integrum learns from the face mods you trust and bakes new faces for the "
                                 "NPCs they don't cover. It uses the game and profile from Corpus Omnia's Settings."))
        self.no_manager = p.add(Banner("warn"))
        self.no_manager.title.setText(tr("No mod manager"))
        self.no_manager.text.setText(tr(
            "Corpus Integrum tells face mods apart by their mod folders, which only Mod Organizer 2 and Vortex "
            "keep. Without one, it can learn only from face mods made on the vanilla head, each given in the corpus "
            "list as a folder of its own (kind = \"folder\" and its path). Check that Corpus Renovatum's output "
            "folder below is where it wrote its heads."))
        self.no_manager.hide()
        c = p.add(Card(tr("What to learn from")))
        self.corpus = PathField(tr("Choose a corpus list"), tr("Corpus lists (*.toml)"))
        self.pick_btn = QPushButton(tr("Choose mods…"))
        self.pick_btn.clicked.connect(self.pick_mods)
        self.corpus.layout().addWidget(self.pick_btn)
        c.add(field_row(tr("Corpus list"), self.corpus,
                        tr("A text file (.toml) listing the NPC face overhauls to learn from: mods that give NPCs new "
                           "faces, such as Ordinary People or Pandorable's NPCs, not hair, skin or body mods. Each "
                           "mod gets two lines, its name exactly as Mod Organizer 2's left pane (or Vortex's staging "
                           "folder) shows it:")
                        + "\n\n[[mod]]\nname = \"Ordinary People - NPC Overhaul\"\n\n"
                        + tr("Choose mods… lists your installed mods with a search box: tick the face mods and save, "
                             "and it writes the list for you (into the work folder, unless you chose a list here "
                             "first). The more face mods it lists, the more varied the new faces.")))
        f = p.add(Card(tr("Folders")))
        self.work = PathField(default_work())
        f.add(field_row(tr("Work folder"), self.work,
                        tr("Holds what each step makes for the next: several gigabytes. Keep one work folder per "
                           "corpus list.")))
        self.renovatum = PathField(tr("Choose Corpus Renovatum's output folder"))
        f.add(field_row(tr("Corpus Renovatum's output"), self.renovatum,
                        tr("The folder Corpus Renovatum wrote its heads into, filled in from its Women's heads page "
                           "(or its Output page, with Convert to High Poly Head+ off). "
                           "Choose another folder only if its heads are somewhere else. Its UBE heads, when you made "
                           "them, are found by themselves: each NPC gets the new face on the head it wears in your "
                           "game, High Poly Head+ or UBE.")))
        self.out_dir = PathField()
        f.add(field_row(tr("Output mod"), self.out_dir,
                        tr("The bake step writes the new FaceGen heads here. Install or enable it in your mod "
                           "manager afterwards, below Corpus Renovatum's output.")))
        p.finish()
        return p

    def build_steps(self):
        p = Page(tr("Steps"), tr("Each step uses what the ones before it wrote into the work folder, so the first "
                                 "run needs all of them. Later, run only the steps from the one you changed."))
        c = p.add(Card(tr("Steps to run")))
        self.step_rows = {}
        for name in STEPS:
            self.step_rows[name] = c.add(OptionRow(tr(TITLES[name]), cli.HELP[name], True))
        o = p.add(Card(tr("Which NPCs")))
        self.count = QSpinBox()
        self.count.setRange(0, 100000)
        self.count.setSpecialValueText(tr("All of them"))
        self.count.setFixedWidth(140)
        o.add(field_row(tr("How many NPCs"), self.count,
                        tr("For a first try, 20 makes a small pilot, half women and half men.")))
        self.sex = QComboBox()
        for code, text in SEXES:
            self.sex.addItem(tr(text), code)
        o.add(field_row(tr("Women or men"), self.sex))
        self.source = QLineEdit()
        self.source.setPlaceholderText(tr("Every source"))
        o.add(field_row(tr("Only NPCs whose head comes from"), self.source,
                        tr("A mod or archive name as Corpus Renovatum's report gives it.")))
        self.vampires = o.add(OptionRow(tr("Vampires too, made gaunt"),
                                        tr("Vampire-race NPCs get a new face of their living race, made gaunt the way "
                                           "Bethesda made its vampires. Turned off, every one of them keeps its face "
                                           "as it is."), True))
        g = p.add(Card(tr("The new faces")))
        self.style = QLineEdit("blend")
        g.add(field_row(tr("Style"), self.style,
                        tr("blend for the average of every face mod in the corpus, or one face mod's name for its "
                           "look alone.")))
        self.detail = QDoubleSpinBox()
        self.detail.setRange(0.0, 1.0)
        self.detail.setSingleStep(0.1)
        self.detail.setValue(1.0)
        self.detail.setFixedWidth(110)
        g.add(field_row(tr("Style strength"), self.detail,
                        tr("How far each NPC's own face is redrawn in the corpus's style: 1 as the mapping learned "
                           "it, 0 only the corpus's average change, so the face otherwise stays as it is.")))
        self.remake = g.add(OptionRow(tr("New faces for the corpus's own NPCs too"),
                                      tr("Normally they keep their face mod's face, carried onto High Poly Head+.")))
        self.skin = QComboBox()
        for code, text in SKINS:
            self.skin.addItem(tr(text), code)
        g.add(field_row(tr("Skin"), self.skin,
                        tr("Following a corpus mod gives the heads its head textures and the NPCs its body skin "
                           "(through SkyPatcher). An NPC that wears a skin armor of its own keeps it, so hair or "
                           "wigs it carries aren't lost. With Racial Skin Variance, a mod whose NPCs wear their "
                           "race's own skin changes nothing: RSV dresses them in game.")))
        self.skin_mod = QLineEdit()
        self.skin_mod.setPlaceholderText(tr("A corpus mod's name"))
        g.add(field_row(tr("Corpus mod whose skin the heads follow"), self.skin_mod))
        self.skin.currentIndexChanged.connect(
            lambda _i: self.skin_mod.setEnabled(self.skin.currentData() == "mod"))
        self.skin_mod.setEnabled(False)
        self.tints = g.add(OptionRow(tr("Face tints in the corpus's style"),
                                     tr("Each generated NPC takes one corpus author's face tint (brows, lash lines, "
                                        "lips, blush, freckles) on its own skin tone, so its body still matches. "
                                        "Turned off, every NPC keeps its own tint."), True))
        self.rebuild = g.add(OptionRow(tr("Make every head again"),
                                       tr("Normally the corpus and every new head are kept when nothing they are "
                                          "made from has changed since the last run.")))
        p.finish()
        return p

    def build_run(self):
        p = Page(tr("Run"), tr("The first full run takes a long time: hours on a large corpus. Later runs of single "
                               "steps are quicker."))
        s = p.add(Card(tr("This run")))
        self.summary = s.add(label(""))
        bar = QHBoxLayout()
        self.run_btn = QPushButton(tr("Start"))
        self.run_btn.setObjectName("primary")
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(self.start)
        bar.addWidget(self.run_btn)
        self.why_not = label("", muted=True)
        bar.addWidget(self.why_not, 1)
        s.lay.addLayout(bar)
        prog = p.add(Card(tr("Progress")))
        self.stage = prog.add(label(tr("Not started."), muted=True))
        self.bar = prog.add(QProgressBar())
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        self.log = QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(220)
        self.log.setMaximumBlockCount(20000)
        prog.add(self.log)
        self.result = p.add(Banner("info"))
        self.result.hide()
        self.result.add_button(tr("Open output"), lambda: self.win.open_folder(self.ran_out or self.out_dir.text()))
        self.result.add_button(tr("Open the check sheets"),
                               lambda: self.win.open_folder(str(Path(self.work_dir()) / "check")))
        p.finish()
        return p

    # ================================================================ state
    def work_dir(self):
        return self.work.text() or default_work()

    def busy(self):
        return bool(self.worker and self.worker.isRunning())

    def refresh(self):
        """After the game, the profile or an option changed."""
        w = self.win
        f = w.found
        plain = bool(f and not f.error and f.manager == "data")
        self.no_manager.setVisible(plain)
        self.pick_btn.setEnabled(bool(f and not f.error and not plain))
        self.pick_btn.setToolTip("" if self.pick_btn.isEnabled() else tr(
            "Choosing mods needs Mod Organizer 2 or Vortex, and your setup read in Corpus Omnia's Settings."))
        if f and not f.error and not self.busy():   # a running job keeps the folder it was started with
            from .window import default_output, follow_default
            self.auto_out = follow_default(self.out_dir, self.auto_out, default_output(f, OUTPUT_MOD))
            self.auto_reno = follow_default(self.renovatum, self.auto_reno, self.renovatum_default(f))
        chosen = [n for n in STEPS if self.step_rows[n].isChecked()]
        self.summary.setText("\n".join("•  " + tr(TITLES[n]) for n in chosen) if chosen else tr("Nothing is selected."))
        try:
            self.steps()
            why = ""
        except ValueError as e:
            why = str(e)
        self.run_btn.setEnabled(not why and not self.busy())
        self.why_not.setText(why)

    def pick_mods(self):
        """The mod picker: tick installed mods and save them as the corpus list (the one chosen, else corpus.toml in
        the work folder). A list that exists is edited in place (corpuslist.save)."""
        from integrum.shared import game_files
        from .mod_picker import ModPicker
        w = self.win
        key = ("mo2", w.folder.text(), w.profile.currentText() or None) if w.is_mo2() else ("data", w.folder.text(), None)
        path = Path(self.corpus.text()) if self.corpus.text() else Path(self.work_dir()) / "corpus.toml"
        try:
            _, old = corpuslist.read(path)
        except corpuslist.BadList as e:
            QMessageBox.warning(self, w.windowTitle(), corpuslist.message(path, e) + "\n\n" + tr(
                "Fix it, or clear the corpus list box to start a new list in the work folder."))
            return
        except OSError as e:
            QMessageBox.warning(self, w.windowTitle(), corpuslist.message(path, e))
            return
        try:
            mods = corpuslist.installed_mods(game_files(key))
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, w.windowTitle(), tr("Your mods couldn't be listed ({error}). Check the game in "
                                                          "Corpus Omnia's Settings.").format(error=e))
            return
        dlg = ModPicker(self, mods, corpuslist.face_counts(
            self.renovatum.text(), beside_men(self.renovatum.text(), w.found.mods_dir, w.found.enabled) or "",
            self.ube_heads(w.found)), corpuslist.listed(old),
                        corpuslist.sexes(old))
        if not dlg.exec():
            return
        try:
            corpuslist.save(path, dlg.chosen(), [n for n, _ in mods], dlg.sexes())
        except (corpuslist.BadList, OSError) as e:
            QMessageBox.warning(self, w.windowTitle(), corpuslist.message(path, e))
            return
        self.corpus.setText(str(path))
        self.refresh()

    def renovatum_default(self, f):
        """Corpus Renovatum's output as its Output page names it, when a run has written there; else the one found
        in the mods folder (its 2.x name too, or Vortex's name for it); else the Output page's folder."""
        reno = self.win.out_dir.text()
        if reno and any((Path(reno) / s).is_file() for s in (*RENOVATUM_STAMPS, MEN_STAMP)):
            return reno
        if f.mods_dir and f.manager != "data":
            return str(renovatum_output(f.mods_dir, f.enabled))      # an enabled one first, as the steps choose
        return reno

    def ube_heads(self, f):
        """Corpus Renovatum's UBE heads mod: the folder on its Women's heads page when a run has written there; else
        the one found in the mods folder; "" when there is none."""
        ube = self.win.ube.out_dir.text()
        if ube and is_ube_output(ube):
            return ube
        if not f or not f.mods_dir or f.manager == "data":
            return ""
        if self._ube_found is None or self._ube_found[0] is not f:       # looks into every mod: once per check
            self._ube_found = (f, str(ube_output(f.mods_dir, f.enabled) or ""))
        return self._ube_found[1]

    def forget_ube_heads(self):
        self._ube_found = None

    def steps(self):
        """[(step, argv)] for the chosen steps, or raises ValueError with a sentence for the user."""
        w = self.win
        if not w.folder.text():
            raise ValueError(tr("Choose your game in Corpus Omnia's Settings."))
        f = w.found
        if not w.accepted():
            raise ValueError(tr("Tick “I accept” under Personal use only on Corpus Omnia's Settings page first: "
                                "everything Corpus Integrum generates is for your personal use only."))
        if f is None:
            raise ValueError(tr("Still checking your setup."))
        if f.error:
            raise ValueError(tr("This setup couldn't be read. Check the folder in Corpus Omnia's Settings."))
        chosen = [n for n in STEPS if self.step_rows[n].isChecked()]
        if not chosen:
            raise ValueError(tr("Nothing is selected: turn on at least one step on the Steps page."))
        if {"corpus", "mapping"} & set(chosen) and not self.corpus.text():
            raise ValueError(tr("Choose a corpus list on the Setup page."))
        if "survey" in chosen and f.manager == "data" and not self.renovatum.text():
            raise ValueError(tr("With no mod manager, choose Corpus Renovatum's output folder on the Setup page."))
        if "bake" in chosen and not self.out_dir.text():
            raise ValueError(tr("Choose a folder for the output mod on the Setup page."))
        common = [*w.source_args(), "--work", self.work_dir(), "--workers", str(w.workers.value()),
                  personal_use.FLAG]
        if self.renovatum.text():
            common += ["--renovatum", self.renovatum.text()]
        ube = self.ube_heads(f)
        if ube:
            common += ["--ube-heads", ube]
        if self.out_dir.text():
            common += ["--out", self.out_dir.text()]
        out = []
        for n in chosen:
            a = [n, *common]
            if n in ("corpus", "mapping") or (n == "model" and self.corpus.text()):
                a += ["--corpus", self.corpus.text()]
            if n == "survey":
                if self.count.value():
                    a += ["--count", str(self.count.value())]
                if self.sex.currentData():
                    a += ["--sex", self.sex.currentData()]
                if self.source.text().strip():
                    a += ["--source", self.source.text().strip()]
                if not self.vampires.isChecked():
                    a.append("--skip-vampires")
            if n == "generate":
                a += ["--style", self.style.text().strip() or "blend", "--detail", f"{self.detail.value():g}"]
                if self.remake.isChecked():
                    a.append("--remake-corpus-npcs")
            if n == "bake":
                if self.skin.currentData() == "mod":
                    if not self.skin_mod.text().strip():
                        raise ValueError(tr("Name the corpus mod whose skin the heads follow, on the Steps page."))
                    a += ["--skin", self.skin_mod.text().strip()]
                else:
                    a += ["--skin", self.skin.currentData()]
                a += ["--tints", "corpus" if self.tints.isChecked() else "own"]
            if n in ("corpus", "generate", "bake") and self.rebuild.isChecked():
                a.append("--rebuild-all")
            out.append((n, a))
        return out

    # ================================================================ run
    def start(self):
        try:
            steps = self.steps()
        except ValueError as e:
            QMessageBox.warning(self, self.win.windowTitle(), str(e))
            return
        if self.win.worker and self.win.worker.isRunning():
            QMessageBox.warning(self, self.win.windowTitle(),
                                tr("Corpus Renovatum is running. Start Corpus Integrum when it has finished."))
            return
        Path(self.work_dir()).mkdir(parents=True, exist_ok=True)
        self.ran_out = self.out_dir.text()
        self.win.save_settings()
        self.go(PAGE_RUN)
        self.log.clear()
        self.result.hide()
        self.ran = [n for n, _ in steps]
        self.failed = False
        self.bar.setRange(0, len(steps))
        self.bar.setValue(0)
        self.worker = StepWorker(steps)
        self.worker.log.connect(self.append_log)
        self.worker.step.connect(self.step_started)
        self.worker.ended.connect(self.step_ended)
        self.worker.finished.connect(self.all_done)
        self.worker.start()
        self.refresh()
        self.win.update_summary()                  # Corpus Renovatum's Start waits for this run

    def append_log(self, text, _err):
        self.log.moveCursor(QTextCursor.End)
        self.log.insertPlainText(text)
        self.log.moveCursor(QTextCursor.End)

    def step_started(self, i, name):
        self.stage.setText(tr("Step {step} of {count}: {what}").format(step=i + 1, count=len(self.ran),
                                                                       what=tr(TITLES[name])))

    def step_ended(self, i, name, code):
        self.bar.setValue(i + 1)
        if code != DONE:
            self.failed = True
            QMessageBox.critical(self, self.win.windowTitle(),
                                 tr("The step “{step}” stopped with an error; the log has the details.")
                                 .format(step=tr(TITLES[name])))

    def all_done(self):
        self.win.update_summary()
        if self.failed:
            self.stage.setText(tr("Stopped with an error."))
        else:
            self.stage.setText(tr("Finished."))
            self.bar.setValue(self.bar.maximum())
            notes = []
            if "bake" in self.ran:
                notes.append(tr("Install or enable the output mod in your mod manager, below Corpus Renovatum's "
                                "output, then run PGPatcher again if you use it."))
            if "check" in self.ran:
                notes.append(tr("The check sheets show each NPC before and after."))
            self.result.title.setText(tr("Done"))
            self.result.text.setText("\n".join(notes) or tr("The steps finished."))
            self.result.show()
        self.refresh()

    # ================================================================ settings
    def restore(self, s):
        self.work.setText(s.get("work") or str(default_work()))     # shown, not just a hint, so it isn't blank
        self.out_dir.setText(s.get("output", ""))
        self.auto_out = s.get("output", "") if s.get("output_auto") else None
        self.corpus.setText(s.get("corpus", ""))
        self.renovatum.setText(s.get("renovatum", ""))
        self.auto_reno = s.get("renovatum", "") if s.get("renovatum_auto") else None
        for n, row in self.step_rows.items():
            row.setChecked(n in s.get("steps", STEPS))
        self.count.setValue(int(s.get("count", 0)))
        self.sex.setCurrentIndex(max(0, self.sex.findData(s.get("sex", ""))))
        self.source.setText(s.get("source", ""))
        self.vampires.setChecked(bool(s.get("vampires", True)))
        self.style.setText(s.get("style", "blend"))
        self.detail.setValue(min(float(s.get("detail", 1.0)), 1.0))
        self.remake.setChecked(bool(s.get("remake", False)))
        self.rebuild.setChecked(bool(s.get("rebuild_all", False)))
        self.skin.setCurrentIndex(max(0, self.skin.findData(s.get("skin", "own"))))
        self.tints.setChecked(bool(s.get("tints", True)))
        self.skin_mod.setText(s.get("skin_mod", ""))
        self.skin_mod.setEnabled(self.skin.currentData() == "mod")
        self.refresh()

    def settings(self):
        from .window import same_path
        return {"work": self.work.text(), "output": self.out_dir.text(),
                "output_auto": same_path(self.out_dir.text(), self.auto_out), "corpus": self.corpus.text(),
                "renovatum": self.renovatum.text(),
                "renovatum_auto": same_path(self.renovatum.text(), self.auto_reno), "steps": [n for n in STEPS if self.step_rows[n].isChecked()],
                "count": self.count.value(), "sex": self.sex.currentData(), "source": self.source.text(),
                "vampires": self.vampires.isChecked(),
                "style": self.style.text(), "detail": self.detail.value(), "remake": self.remake.isChecked(),
                "rebuild_all": self.rebuild.isChecked(), "skin": self.skin.currentData(),
                "skin_mod": self.skin_mod.text(), "tints": self.tints.isChecked()}
