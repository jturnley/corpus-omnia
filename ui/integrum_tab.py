"""Corpus Integrum's tab: Setup (its folders, the corpus list, SkQE's database), Steps (which steps to run and their
options) and Run. The game and profile, PyNifly and the worker count come from Corpus Omnia's Settings (the window).

The steps run one after another on a thread through corpus_integrum.main, as the command line does, and stop at the
first that fails. Step names are the command line's English keys; only their display is translated."""
import os
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QHBoxLayout, QLineEdit, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QSpinBox)

import corpus_integrum as cli
from integrum import __version__

from .i18n import noop, tr
from .shell import Page, Section
from .widgets import Banner, Card, OptionRow, PathField, field_row, label
from .worker import DONE, FAILED, _Stream

OUTPUT_MOD = "Corpus Integrum Output"
# The order they run in (the guide's "Steps"); each needs what the ones before it wrote into the work folder.
STEPS = ("corpus", "vanilla", "model", "mapping", "survey", "generate", "bake", "check")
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
PAGE_RUN = 2


def default_work():
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return str(Path(base) / "Corpus Omnia" / "Corpus Integrum work")


class StepWorker(QThread):
    """steps: [(step, argv)]. Signals: log(text, is_error), step(index, name), ended(index, name, code)."""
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
                except SystemExit as e:
                    rc = e.code if isinstance(e.code, int) else 1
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
    ran_out = None              # the output folder of the last run started, for its result banner
    def __init__(self, win, name, guide):
        super().__init__(name, tr("NPC Style Unifier"), __version__, guide=guide)
        self.win = win              # the window: its folder, profile, worker count and what was found
        self.worker = None
        self.ran = []
        self.failed = False
        self.set_pages([(tr("Setup"), self.build_setup()), (tr("Steps"), self.build_steps()),
                        (tr("Run"), self.build_run())])
        self.on_show[PAGE_RUN] = self.refresh
        for f in (self.work, self.out_dir, self.corpus, self.skqe):
            f.changed.connect(lambda _: self.refresh())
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
            "list as a folder of its own (kind = \"folder\" and its path). Choose Corpus Renovatum's output "
            "folder below too."))
        self.no_manager.hide()
        c = p.add(Card(tr("What to learn from")))
        self.corpus = PathField(tr("Choose a corpus list"), tr("Corpus lists (*.toml)"))
        c.add(field_row(tr("Corpus list"), self.corpus,
                        tr("The face mods whose heads the model may learn from, by their names in MO2 or Vortex. "
                           "corpus_integrum.example.toml, beside the exe, shows how to write one.")))
        self.skqe = PathField(tr("SkQE's own folder"), tr("SkQE database (*.db)"))
        c.add(field_row(tr("SkQE plugin database"), self.skqe,
                        tr("skyrim.db, built by SkQE from your load order: the race, sex and weight of every NPC "
                           "come from it. Rebuild it after changing NPC mods.")))
        f = p.add(Card(tr("Folders")))
        self.work = PathField(default_work())
        f.add(field_row(tr("Work folder"), self.work,
                        tr("Holds what each step makes for the next: several gigabytes. Keep one work folder per "
                           "corpus list.")))
        self.renovatum = PathField(tr("Found in your mods by itself"))
        f.add(field_row(tr("Corpus Renovatum's output"), self.renovatum,
                        tr("The folder Corpus Renovatum wrote its heads into. Mod Organizer 2 and Vortex find it by "
                           "themselves; with no mod manager, choose it here.")))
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
        g = p.add(Card(tr("The new faces")))
        self.style = QLineEdit("blend")
        g.add(field_row(tr("Style"), self.style,
                        tr("blend for the average of every face mod in the corpus, or one face mod's name for its "
                           "look alone.")))
        self.detail = QDoubleSpinBox()
        self.detail.setRange(0.0, 2.0)
        self.detail.setSingleStep(0.1)
        self.detail.setValue(1.0)
        self.detail.setFixedWidth(110)
        g.add(field_row(tr("Detail"), self.detail,
                        tr("How much free sculpting detail to draw: 1 is as varied as the corpus, 0 is none. Use "
                           "about 0.5 with a small corpus.")))
        self.remake = g.add(OptionRow(tr("New faces for the corpus's own NPCs too"),
                                      tr("Normally they keep their face mod's face, carried onto High Poly Head+.")))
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
        if f and not f.error and not self.busy():   # a running job keeps the folder it was started with
            from .window import default_output, follow_default
            self.auto_out = follow_default(self.out_dir, self.auto_out, default_output(f, OUTPUT_MOD))
        chosen = [n for n in STEPS if self.step_rows[n].isChecked()]
        self.summary.setText("\n".join("•  " + tr(TITLES[n]) for n in chosen) if chosen else tr("Nothing is selected."))
        try:
            self.steps()
            why = ""
        except ValueError as e:
            why = str(e)
        self.run_btn.setEnabled(not why and not self.busy())
        self.why_not.setText(why)

    def steps(self):
        """[(step, argv)] for the chosen steps, or raises ValueError with a sentence for the user."""
        w = self.win
        if not w.folder.text():
            raise ValueError(tr("Choose your game in Corpus Omnia's Settings."))
        f = w.found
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
        common = [*w.source_args(), "--work", self.work_dir(), "--workers", str(w.workers.value())]
        if self.renovatum.text():
            common += ["--renovatum", self.renovatum.text()]
        if self.skqe.text():
            common += ["--skqe", self.skqe.text()]
        if self.out_dir.text():
            common += ["--out", self.out_dir.text()]
        out = []
        for n in chosen:
            a = [n, *common]
            if n in ("corpus", "mapping"):
                a += ["--corpus", self.corpus.text()]
            if n == "survey":
                if self.count.value():
                    a += ["--count", str(self.count.value())]
                if self.sex.currentData():
                    a += ["--sex", self.sex.currentData()]
                if self.source.text().strip():
                    a += ["--source", self.source.text().strip()]
            if n == "generate":
                a += ["--style", self.style.text().strip() or "blend", "--detail", f"{self.detail.value():g}"]
                if self.remake.isChecked():
                    a.append("--remake-corpus-npcs")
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
        self.work.setText(s.get("work", ""))
        self.out_dir.setText(s.get("output", ""))
        self.auto_out = s.get("output", "") if s.get("output_auto") else None
        self.corpus.setText(s.get("corpus", ""))
        self.skqe.setText(s.get("skqe", ""))
        self.renovatum.setText(s.get("renovatum", ""))
        for n, row in self.step_rows.items():
            row.setChecked(n in s.get("steps", STEPS))
        self.count.setValue(int(s.get("count", 0)))
        self.sex.setCurrentIndex(max(0, self.sex.findData(s.get("sex", ""))))
        self.source.setText(s.get("source", ""))
        self.style.setText(s.get("style", "blend"))
        self.detail.setValue(float(s.get("detail", 1.0)))
        self.remake.setChecked(bool(s.get("remake", False)))
        self.refresh()

    def settings(self):
        from .window import same_path
        return {"work": self.work.text(), "output": self.out_dir.text(),
                "output_auto": same_path(self.out_dir.text(), self.auto_out), "corpus": self.corpus.text(),
                "skqe": self.skqe.text(), "renovatum": self.renovatum.text(), "steps": [n for n in STEPS if self.step_rows[n].isChecked()],
                "count": self.count.value(), "sex": self.sex.currentData(), "source": self.source.text(),
                "style": self.style.text(), "detail": self.detail.value(), "remake": self.remake.isChecked()}
