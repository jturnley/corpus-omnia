"""The options under "Convert to UBE head and body" on Corpus Renovatum's Women's heads page: the UBE output folder and
which 3BA BodySlide presets to convert for UBE's body. The window shows them only while that switch is on, and runs the
two steps (heads and presets in the ube package, see worker.py) with its own; the game, profile and PyNifly come from
Corpus Omnia's Settings.

The heads go into the output folder and the presets into their own mod next to it, as every step owns the mod it
writes. With "Only the presets I choose" on, the presets step gets --list with the preset list Choose presets… writes
(ube/presetlist.py).
"""
import webbrowser
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QPushButton, QVBoxLayout, QWidget

import outdir
from ube import presetlist
from ube import presets as P

from .i18n import tr, trn
from .widgets import OptionRow, PathField, field_row, label


class ListThread(QThread):
    """Reads the load order's 3BA presets (presetlist.available) off the window's thread: on a large load order it
    takes a while. done(rows, error): the rows, or None and a sentence for the user."""
    done = Signal(object, str)

    def __init__(self, source):
        super().__init__()
        self.source = source

    def run(self):
        import gamefiles
        try:
            g = gamefiles.GameFiles(**self.source, exclude_mods=(P.OUTPUT_NAME,))
            self.done.emit(presetlist.available(g), "")
        except P.NotFound as e:
            self.done.emit(None, str(e))
        except Exception as e:  # noqa: BLE001 (any failure to read the setup is shown, not raised in a thread)
            self.done.emit(None, tr("Your presets couldn't be listed ({error}). Check the game in Corpus Omnia's "
                                    "Settings.").format(error=e))


class UbeOptions(QWidget):
    """changed: an option changed. run_presets: the "Convert the presets only" button was clicked."""
    changed = Signal()
    run_presets = Signal()
    auto_out = None             # the output folder's default as last filled in (see window.follow_default)

    def __init__(self, win, guide):
        super().__init__()
        self.win = win
        self.lister = None
        v = QVBoxLayout(self)
        v.setContentsMargins(56, 0, 0, 8)
        v.setSpacing(10)
        self.out_dir = PathField()
        v.addWidget(field_row(tr("UBE output mod"), self.out_dir,
                              tr("The UBE heads and the plugins that move their NPCs to UBE's races go here. Enable "
                                 "it below the mods whose heads it replaces, with its plugins last.")))
        self.where = label("", muted=True)
        v.addWidget(self.where)
        self.only = OptionRow(tr("Only the presets I choose"),
                              tr("Turned off, every 3BA preset in your load order is converted. Turned on, only "
                                 "those ticked in Choose presets…, each with its -Refit presets."))
        v.addWidget(self.only)
        self.list_file = PathField(str(presetlist.default_path()), tr("Preset lists (*.toml)"))
        self.pick_btn = QPushButton(tr("Choose presets…"))
        self.pick_btn.clicked.connect(self.pick_presets)
        self.list_file.layout().addWidget(self.pick_btn)
        self.list_row = field_row(tr("Preset list"), self.list_file,
                                  tr("A text file (.toml) naming the presets to convert. Choose presets… lists every "
                                     "3BA preset in your load order with a search box: tick the ones you want and "
                                     "save, and it writes the list for you."))
        v.addWidget(self.list_row)
        self.chosen_note = label("", muted=True)
        v.addWidget(self.chosen_note)
        r = QHBoxLayout()
        self.presets_btn = QPushButton(tr("Convert the presets only"))
        self.presets_btn.clicked.connect(self.run_presets)
        r.addWidget(self.presets_btn)
        gb = QPushButton(tr("Read the UBE guide"))
        gb.setObjectName("link")
        gb.setCursor(Qt.PointingHandCursor)
        gb.clicked.connect(lambda: webbrowser.open(guide))
        r.addWidget(gb)
        r.addStretch(1)
        v.addLayout(r)
        for f in (self.out_dir, self.list_file):
            f.changed.connect(lambda _: self.changed.emit())
        self.only.toggled.connect(lambda _: self.changed.emit())

    # ================================================================ state
    def presets_out(self):
        """The converted presets' mod: next to the UBE output mod."""
        return str(Path(self.out_dir.text()).parent / P.OUTPUT_NAME) if self.out_dir.text() else ""

    def follow_source(self, f):
        """Fill in the output folder's default for the setup read (detect.Found)."""
        from .window import default_output, follow_default
        self.auto_out = follow_default(self.out_dir, self.auto_out, default_output(f, outdir.UBE_HEADS_NAME))

    def list_path(self):
        return Path(self.list_file.text() or presetlist.default_path())

    def listed(self):
        """The names the preset list holds, or None when it can't be read (with the reason in chosen_note)."""
        try:
            return presetlist.read(self.list_path())
        except (presetlist.BadList, OSError) as e:
            self.chosen_note.setText(str(e))
            return None

    def refresh(self, busy):
        """After the game, the profile, an option or a run's state changed (the window's update_summary)."""
        f = self.win.found
        ok = bool(f and not f.error)
        self.pick_btn.setEnabled(ok and not busy and not self.lister)
        self.pick_btn.setToolTip("" if ok else tr("Choosing presets needs your setup read in Corpus Omnia's "
                                                  "Settings."))
        self.list_row.setVisible(self.only.isChecked())
        self.chosen_note.setVisible(self.only.isChecked())
        where = self.presets_out()
        self.where.setText(tr("The converted BodySlide presets go into their own mod next to it: {folder}").format(
            folder=where) if where else "")
        names = self.listed()
        if names is not None:
            self.chosen_note.setText(
                trn("The list names {n} preset.", "The list names {n} presets.", len(names)).format(n=len(names))
                if self.list_path().is_file() else tr("No list yet: Choose presets… makes one."))

    def summary(self):
        """The summary's line for the presets."""
        if not self.only.isChecked():
            return tr("Body: convert every CBBE 3BA BodySlide preset for UBE.")
        n = len(self.listed() or [])
        return trn("Body: convert the {n} BodySlide preset your list names for UBE, with its -Refit presets.",
                   "Body: convert the {n} BodySlide presets your list names for UBE, with their -Refit presets.",
                   n).format(n=n)

    def preset_args(self):
        """The presets step's own options, or raises ValueError with a sentence for the user."""
        if not self.out_dir.text():
            raise ValueError(tr("Choose a folder for the UBE output mod on the Women's heads page."))
        a = ["--out", self.presets_out()]
        if self.only.isChecked():
            if not self.listed():
                raise ValueError(tr("No preset is chosen: use Choose presets… on the Women's heads page, or turn off "
                                    "Only the presets I choose."))
            a += ["--list", str(self.list_path())]
        return a

    # ================================================================ choosing presets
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
        self.lister = ListThread(self.win.source())
        self.lister.done.connect(self.picked)
        self.lister.start()
        self.changed.emit()

    def picked(self, rows, error):
        from .preset_picker import PresetPicker
        w = self.win
        self.lister.wait()
        self.lister = None
        self.unsetCursor()
        self.pick_btn.setText(tr("Choose presets…"))
        self.changed.emit()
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
        self.changed.emit()

    # ================================================================ settings
    def restore(self, s, former):
        """`s`: these options as saved. `former`: the settings of the tab these options were on before, read when `s`
        is empty: its preset list, and the folder its presets went into (a chosen one), whose neighbour is now the
        UBE output."""
        from .window import same_path
        if not s and former:
            s = {"list": former.get("list", ""), "only": former.get("only", False)}
            if former.get("output") and not former.get("output_auto"):
                s["output"] = str(Path(former["output"]).parent / outdir.UBE_HEADS_NAME)
        if same_path(s.get("list"), presetlist.old_path()):         # the old default: default_path moves that list
            s = {**s, "list": ""}
        self.out_dir.setText(s.get("output", ""))
        self.auto_out = s.get("output", "") if s.get("output_auto") else None
        self.list_file.setText(s.get("list", ""))
        self.only.setChecked(bool(s.get("only", False)))

    def settings(self):
        from .window import same_path
        return {"output": self.out_dir.text(), "output_auto": same_path(self.out_dir.text(), self.auto_out),
                "list": self.list_file.text(), "only": self.only.isChecked()}
