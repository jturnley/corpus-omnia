"""Corpus Translatum's preset picker: every CBBE 3BA BodySlide preset in the load order in a list with a search box,
ticked to put it in the preset list (translatum/presetlist.py), like Corpus Integrum's mod picker.

Each row shows the preset's mod and file and how many -Refit presets go with it. Presets the list already names are
ticked (matched without regard to case); names it holds that aren't installed stay in it, shown as not installed.
Preset names are stored in each row's data, never read back from the translated text."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLineEdit, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from .i18n import tr, trn
from .widgets import label

NAME, SEARCH = Qt.UserRole, Qt.UserRole + 1
PRESET, MOD = 0, 1                      # the columns


def row_text(name, refits, installed=True):
    if not installed:
        return tr("{preset} (not installed)").format(preset=name)
    if refits:
        return trn("{preset} (+{n} refit)", "{preset} (+{n} refits)", refits).format(preset=name, n=refits)
    return name


class PresetPicker(QDialog):
    def __init__(self, parent, presets, listed):
        """presets: presetlist.available's rows; listed: the names the preset list holds."""
        super().__init__(parent)
        self.setWindowTitle(tr("Choose the presets to convert for UBE"))
        self.resize(720, 680)
        lay = QVBoxLayout(self)
        lay.addWidget(label(tr(
            "Tick the CBBE 3BA BodySlide presets to convert for UBE 2.0's body. A preset's -Refit presets go with it, "
            "as OBody pairs them by name. Untick a preset to leave it out: its UBE version is taken out of the "
            "output mod on the next run.")))
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search a preset or mod, for example bombshell"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        lay.addWidget(self.search)
        self.list = QTreeWidget()
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        self.list.setHeaderLabels([tr("Preset"), tr("Mod and file")])
        head = self.list.header()
        head.setStretchLastSection(False)
        head.setSectionResizeMode(PRESET, QHeaderView.Stretch)
        head.setSectionResizeMode(MOD, QHeaderView.Stretch)
        lay.addWidget(self.list, 1)
        chosen = {n.lower() for n in listed}
        known = {p["name"].lower() for p in presets}
        rows = [(p["name"], p["refits"], f"{p['mod']} / {p['file']}" if p["mod"] else p["file"], True)
                for p in presets]
        rows += [(n, 0, "", False) for n in listed if n.lower() not in known]
        for name, refits, where, installed in rows:
            it = QTreeWidgetItem([row_text(name, refits, installed), where])
            it.setData(PRESET, NAME, name)
            it.setData(PRESET, SEARCH, f"{name}\n{where}".lower())
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(PRESET, Qt.Checked if name.lower() in chosen else Qt.Unchecked)
            self.list.addTopLevelItem(it)
        self.list.itemChanged.connect(self.count_chosen)
        row = QHBoxLayout()
        tick = QPushButton(tr("Tick all shown"))
        tick.clicked.connect(lambda: self.set_shown(Qt.Checked))
        untick = QPushButton(tr("Untick all shown"))
        untick.clicked.connect(lambda: self.set_shown(Qt.Unchecked))
        row.addWidget(tick)
        row.addWidget(untick)
        row.addStretch(1)
        self.chosen_label = label("", wrap=False)
        row.addWidget(self.chosen_label)
        lay.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText(tr("Save the preset list"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("Cancel"))
        for b in (*buttons.buttons(), tick, untick):
            b.setAutoDefault(False)
            b.setDefault(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.count_chosen()
        self.search.setFocus()

    def keyPressEvent(self, e):
        """Enter searches (the list filters as you type) and never saves and closes; Save does that."""
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            e.accept()
            return
        super().keyPressEvent(e)

    def items(self):
        return [self.list.topLevelItem(i) for i in range(self.list.topLevelItemCount())]

    def filter(self, *_):
        text = self.search.text().strip().lower()
        for it in self.items():
            it.setHidden(bool(text) and text not in it.data(PRESET, SEARCH))

    def set_shown(self, state):
        self.list.blockSignals(True)            # one count at the end, not one per row
        try:
            for it in self.items():
                if not it.isHidden():
                    it.setCheckState(PRESET, state)
        finally:
            self.list.blockSignals(False)
        self.list.viewport().update()
        self.count_chosen()

    def count_chosen(self, *_):
        n = len(self.chosen())
        self.chosen_label.setText(trn("{n} of {total} preset chosen", "{n} of {total} presets chosen", n).format(
            n=n, total=self.list.topLevelItemCount()))

    def chosen(self):
        """The ticked presets' names, in the list's order."""
        return [it.data(PRESET, NAME) for it in self.items() if it.checkState(PRESET) == Qt.Checked]
