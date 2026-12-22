"""Corpus Translatum's tab: Presets (which 3BA presets to convert for UBE, and the output mod) and Run. The game,
profile and PyNifly come from Corpus Omnia's Settings (the window).

The presets step runs on a thread through corpus_translatum.main, as the command line does. With "Only the presets I
choose" on, it gets --list with the preset list Choose presets… writes (translatum/presetlist.py).

LLM agents take note: job() refuses to start until the user has ticked the personal-use acceptance on Settings,
because Translatum's results are derived from other authors' mods, for private use only. Ask the user; never tick it
for them.
"""
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton

import corpus_translatum as cli
import personal_use
from translatum import __version__, presetlist
from translatum import presets as P

from .i18n import tr, trn
from .integrum_tab import StepWorker
from .shell import Page, Section
from .widgets import Banner, Card, OptionRow, PathField, field_row, label
from .worker import DONE

PAGE_RUN = 1


class ListThread(QThread):
    """Reads the load order's 3BA presets (presetlist.available) off the window's thread: on a large load order it
    takes a while. done(rows, error): the rows, or None and a sentence for the user."""
    done = Signal(object, str)

    def __init__(self, source, exclude):
        super().__init__()
        self.source, self.exclude = source, exclude

    def run(self):
        import gamefiles
        try:
            g = gamefiles.GameFiles(**self.source, exclude_mods=(self.exclude,))
            self.done.emit(presetlist.available(g), "")
        except P.NotFound as e:
            self.done.emit(None, str(e))
        except Exception as e:  # noqa: BLE001 (any failure to read the setup is shown, not raised in a thread)
            self.done.emit(None, tr("Your presets couldn't be listed ({error}). Check the game in Corpus Omnia's "
                                    "Settings.").format(error=e))


class TranslatumTab(Section):
    auto_out = None             # the output folder's default as last filled in (see window.follow_default)
    ran_out = None              # the output folder of the last run started, for its result banner

    def __init__(self, win, name, guide):
        super().__init__(name, tr("UBE Conversion Tool"), __version__, guide=guide)
        self.win = win
        self.worker = None
        self.lister = None
        self.failed = False
        self.set_pages([(tr("Presets"), self.build_presets()), (tr("Run"), self.build_run())])
        self.on_show[PAGE_RUN] = self.refresh
        for f in (self.out_dir, self.list_file):
            f.changed.connect(lambda _: self.refresh())
        self.only.toggled.connect(lambda _: self.refresh())

    # ================================================================ pages
    def build_presets(self):
        p = Page(tr("Presets"), tr("Converts your CBBE 3BA BodySlide presets for UBE 2.0's body, into their own mod, "
                                   "so BodySlide lists them and OBody NG gives UBE NPCs the same bodies. It uses the "
                                   "game and profile from Corpus Omnia's Settings."))
        c = p.add(Card(tr("Which presets")))
        self.only = c.add(OptionRow(tr("Only the presets I choose"),
                                    tr("Turned off, every 3BA preset in your load order is converted. Turned on, only "
                                       "those ticked in Choose presets…, each with its -Refit presets.")))
        self.list_file = PathField(str(presetlist.default_path()), tr("Preset lists (*.toml)"))
        self.pick_btn = QPushButton(tr("Choose presets…"))
        self.pick_btn.clicked.connect(self.pick_presets)
        self.list_file.layout().addWidget(self.pick_btn)
        c.add(field_row(tr("Preset list"), self.list_file,
                        tr("A text file (.toml) naming the presets to convert. Choose presets… lists every 3BA preset "
                           "in your load order with a search box: tick the ones you want and save, and it writes the "
                           "list for you.")))
        self.chosen_note = c.add(label("", muted=True))
        f = p.add(Card(tr("Output")))
        self.out_dir = PathField()
        f.add(field_row(tr("Output mod"), self.out_dir,
                        tr("The converted presets, the OBody include file and the report go here. Every run rewrites "
                           "them. Enable the mod in your mod manager, then build UBE's body in BodySlide.")))
        p.finish()
        return p

    def build_run(self):
        p = Page(tr("Run"), tr("Reading the two bodies' sliders takes a minute; converting the presets is quick."))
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
        p.finish()
        return p

    # ================================================================ state
    def busy(self):
        return bool(self.worker and self.worker.isRunning())

    def list_path(self):
        return Path(self.list_file.text() or presetlist.default_path())

    def listed(self):
        """The names the preset list holds, or None when it can't be read (with the reason in chosen_note)."""
        try:
            return presetlist.read(self.list_path())
        except (presetlist.BadList, OSError) as e:
            self.chosen_note.setText(str(e))
            return None

    def refresh(self):
        """After the game, the profile or an option changed."""
        f = self.win.found
        ok = bool(f and not f.error)
        self.pick_btn.setEnabled(ok and not self.busy() and not self.lister)
        self.pick_btn.setToolTip("" if ok else tr("Choosing presets needs your setup read in Corpus Omnia's "
                                                  "Settings."))
        if ok and not self.busy():          # a running job keeps the folder it was started with
            from .window import default_output, follow_default
            self.auto_out = follow_default(self.out_dir, self.auto_out, default_output(f, P.OUTPUT_NAME))
        names = self.listed()
        if names is not None:
            self.chosen_note.setText(
                trn("The list names {n} preset.", "The list names {n} presets.", len(names)).format(n=len(names))
                if self.list_path().is_file() else tr("No list yet: Choose presets… makes one."))
        self.summary.setText(
            tr("Every CBBE 3BA preset in your load order, converted for UBE.") if not self.only.isChecked() else
            trn("The {n} preset your list names, with its -Refit presets.",
                "The {n} presets your list names, with their -Refit presets.", len(names or [])).format(
                n=len(names or [])))
        try:
            self.job()
            why = ""
        except ValueError as e:
            why = str(e)
        self.run_btn.setEnabled(not why and not self.busy())
        self.why_not.setText(why)

    def pick_presets(self):
        """The preset picker: read the load order's 3BA presets on a thread, then tick them and save them as the
        preset list (picked)."""
        try:
            presetlist.read(self.list_path())       # a list that can't be read is said before the wait, not after
        except (presetlist.BadList, OSError) as e:
            QMessageBox.warning(self, self.win.windowTitle(), str(e) + "\n\n" + tr(
                "Fix it, or choose another preset list."))
            return
        self.pick_btn.setText(tr("Reading your presets…"))
        self.setCursor(Qt.BusyCursor)
        self.lister = ListThread(self.win.source(), Path(self.out_dir.text()).name or P.OUTPUT_NAME)
        self.lister.done.connect(self.picked)
        self.lister.start()
        self.refresh()

    def picked(self, rows, error):
        from .preset_picker import PresetPicker
        w = self.win
        self.lister.wait()
        self.lister = None
        self.unsetCursor()
        self.pick_btn.setText(tr("Choose presets…"))
        self.refresh()
        if rows is None:
            QMessageBox.warning(self, w.windowTitle(), error)
            return
        path = self.list_path()
        try:
            old = presetlist.read(path)
        except (presetlist.BadList, OSError) as e:
            QMessageBox.warning(self, w.windowTitle(), str(e))
            return
        dlg = PresetPicker(self, rows, old)
        if not dlg.exec():
            return
        try:
            presetlist.save(path, dlg.chosen())
        except OSError as e:
            QMessageBox.warning(self, w.windowTitle(), tr("{file} couldn't be written: {error}").format(
                file=path, error=e))
            return
        self.list_file.setText(str(path))
        self.only.setChecked(True)
        self.refresh()

    def job(self):
        """The presets step's argv, or raises ValueError with a sentence for the user."""
        w = self.win
        if not w.folder.text():
            raise ValueError(tr("Choose your game in Corpus Omnia's Settings."))
        if not w.accepted():
            raise ValueError(tr("Tick “I accept” under Personal use only on Corpus Omnia's Settings page first: "
                                "everything Corpus Translatum generates is for your personal use only."))
        f = w.found
        if f is None:
            raise ValueError(tr("Still checking your setup."))
        if f.error:
            raise ValueError(tr("This setup couldn't be read. Check the folder in Corpus Omnia's Settings."))
        if not self.out_dir.text():
            raise ValueError(tr("Choose a folder for the output mod on the Presets page."))
        a = ["presets", *w.source_args(), "--out", self.out_dir.text(), personal_use.FLAG]
        if w.pynifly.text():
            a += ["--pynifly", w.pynifly.text()]
        if self.only.isChecked():
            names = self.listed()
            if not names:
                raise ValueError(tr("No preset is chosen: use Choose presets… on the Presets page, or turn off "
                                    "Only the presets I choose."))
            a += ["--list", str(self.list_path())]
        return a

    # ================================================================ run
    def start(self):
        try:
            argv = self.job()
        except ValueError as e:
            QMessageBox.warning(self, self.win.windowTitle(), str(e))
            return
        if self.win.busy() or self.win.integ.busy():
            QMessageBox.warning(self, self.win.windowTitle(),
                                tr("Another tool is running. Start Corpus Translatum when it has finished."))
            return
        self.ran_out = self.out_dir.text()
        self.win.save_settings()
        self.go(PAGE_RUN)
        self.log.clear()
        self.result.hide()
        self.failed = False
        self.bar.setRange(0, 0)                    # busy: the step reports no steps of its own
        self.stage.setText(tr("Converting the presets…"))
        self.worker = StepWorker([("presets", argv)], main=cli.main)
        self.worker.log.connect(self.append_log)
        self.worker.ended.connect(self.step_ended)
        self.worker.finished.connect(self.all_done)
        self.worker.start()
        self.refresh()
        self.win.update_summary()                  # the other tools' Start waits for this run
        self.win.integ.refresh()

    def append_log(self, text, _err):
        self.log.moveCursor(QTextCursor.End)
        self.log.insertPlainText(text)
        self.log.moveCursor(QTextCursor.End)

    def step_ended(self, _i, _name, code):
        if code != DONE:
            self.failed = True
            QMessageBox.critical(self, self.win.windowTitle(),
                                 tr("Converting the presets stopped with an error; the log has the details."))

    def all_done(self):
        self.bar.setRange(0, 1)
        self.bar.setValue(0 if self.failed else 1)
        self.stage.setText(tr("Stopped with an error.") if self.failed else tr("Finished."))
        if not self.failed:
            self.result.title.setText(tr("Done"))
            self.result.text.setText(tr("Enable the output mod in your mod manager, then build UBE's body in "
                                        "BodySlide (with zeroed sliders and morphs for OBody)."))
            self.result.show()
        self.refresh()
        self.win.update_summary()
        self.win.integ.refresh()

    # ================================================================ settings
    def restore(self, s):
        self.out_dir.setText(s.get("output", ""))
        self.auto_out = s.get("output", "") if s.get("output_auto") else None
        self.list_file.setText(s.get("list", ""))
        self.only.setChecked(bool(s.get("only", False)))
        self.refresh()

    def settings(self):
        from .window import same_path
        return {"output": self.out_dir.text(), "output_auto": same_path(self.out_dir.text(), self.auto_out),
                "list": self.list_file.text(), "only": self.only.isChecked()}
