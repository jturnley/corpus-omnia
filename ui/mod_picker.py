"""The corpus list's mod picker: every installed mod in a list with a search box, ticked to put it in the corpus list.
Each mod has two ticks, women's faces and men's faces, so men and women can learn from different mods (or only one
sex from any); a mod ticked for one sex only is saved with sex = "F" or "M".

Each mod shows how many faces it gives the corpus step (heads Corpus Renovatum converted from it, from its reports),
so face mods stand out. Mods the list already names are ticked (matched without regard to case); its names that aren't
installed stay in it, shown as not installed. Mod names are stored in each row's data, never read back from the
translated text."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLineEdit,
                               QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from .i18n import tr, trn
from .widgets import label

NAME, FACES = Qt.UserRole, Qt.UserRole + 1
MOD, WOMEN, MEN = 0, 1, 2                      # the columns
SEX_COLUMN = {"F": WOMEN, "M": MEN}


def row_text(name, faces, enabled):
    """A mod's row: with its face count, or as disabled or not installed (`enabled` None)."""
    if enabled is None:
        return tr("{mod} (not installed)").format(mod=name)
    if not enabled:
        return tr("{mod} (disabled in this profile)").format(mod=name)
    if faces:
        return trn("{mod} ({n} face)", "{mod} ({n} faces)", faces).format(mod=name, n=faces)
    return name


class ModPicker(QDialog):
    def __init__(self, parent, mods, counts, listed, sexes=None):
        """mods: [(mod name, enabled)], highest priority first; counts: {mod: faces to learn from}; listed: the mods
        the corpus list already names; sexes: {mod: "F" or "M"} of those that give only one sex's faces."""
        super().__init__(parent)
        self.setWindowTitle(tr("Choose the face mods to learn from"))
        self.resize(640, 680)
        lay = QVBoxLayout(self)
        lay.addWidget(label(tr(
            "Tick the mods that give NPCs new faces. The number beside a mod is how many of its faces Corpus "
            "Renovatum converted to High Poly Head+, which is what Corpus Integrum learns from; a mod without one "
            "adds nothing until Corpus Renovatum has run with it enabled. Tick Women, Men or both: women and men "
            "can learn from different mods, and a sex with no mod ticked keeps its faces.")))
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search, for example nithi"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        lay.addWidget(self.search)
        self.faces_only = QCheckBox(tr("Only mods with faces to learn from"))
        self.faces_only.setChecked(bool(counts))
        self.faces_only.setEnabled(bool(counts))
        self.faces_only.toggled.connect(self.filter)
        lay.addWidget(self.faces_only)
        if not counts:
            lay.addWidget(label(tr("Corpus Renovatum's reports weren't found, so no face counts are shown. Run "
                                   "Corpus Renovatum first, or check its output folder on the Setup page."),
                                muted=True))
        self.list = QTreeWidget()
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        self.list.setHeaderLabels([tr("Mod"), tr("Women"), tr("Men")])
        head = self.list.header()
        head.setStretchLastSection(False)
        head.setSectionResizeMode(MOD, QHeaderView.Stretch)
        for c in (WOMEN, MEN):
            head.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        lay.addWidget(self.list, 1)
        chosen = {m.lower() for m in listed}
        one_sex = {k.lower(): v for k, v in (sexes or {}).items()}
        enabled = {n.lower(): on for n, on in mods}
        rows = list(mods) + [(m, None) for m in listed if m.lower() not in enabled]
        for name, on in rows:
            n = counts.get(name, 0)
            it = QTreeWidgetItem([row_text(name, n, on), "", ""])
            it.setData(MOD, NAME, name)
            it.setData(MOD, FACES, n)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            only = one_sex.get(name.lower())
            for sex, c in SEX_COLUMN.items():
                on_ = name.lower() in chosen and only in (None, sex)
                it.setCheckState(c, Qt.Checked if on_ else Qt.Unchecked)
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
        buttons.button(QDialogButtonBox.Save).setText(tr("Save the corpus list"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("Cancel"))
        for b in (*buttons.buttons(), tick, untick):
            b.setAutoDefault(False)
            b.setDefault(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.filter()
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

    @staticmethod
    def ticked(it):
        return any(it.checkState(c) == Qt.Checked for c in (WOMEN, MEN))

    def filter(self, *_):
        text = self.search.text().strip().lower()
        faces = self.faces_only.isChecked()
        for it in self.items():
            hide = (bool(text) and text not in it.data(MOD, NAME).lower()) or (
                faces and not it.data(MOD, FACES) and not self.ticked(it))
            it.setHidden(hide)

    def set_shown(self, state):
        self.list.blockSignals(True)            # one count at the end, not one per row
        try:
            for it in self.items():
                if not it.isHidden():
                    for c in (WOMEN, MEN):
                        it.setCheckState(c, state)
        finally:
            self.list.blockSignals(False)
        self.list.viewport().update()
        self.count_chosen()

    def count_chosen(self, *_):
        women = sum(1 for it in self.items() if it.checkState(WOMEN) == Qt.Checked)
        men = sum(1 for it in self.items() if it.checkState(MEN) == Qt.Checked)
        self.chosen_label.setText(trn("{n} mod for women", "{n} mods for women", women).format(n=women) + ", "
                                  + trn("{n} mod for men", "{n} mods for men", men).format(n=men))

    def chosen(self):
        """The ticked mods' names (for either sex), in the list's order."""
        return [it.data(MOD, NAME) for it in self.items() if self.ticked(it)]

    def sexes(self):
        """{name: "F", "M" or None (both)} of the ticked mods."""
        out = {}
        for it in self.items():
            women, men = (it.checkState(c) == Qt.Checked for c in (WOMEN, MEN))
            if women or men:
                out[it.data(MOD, NAME)] = None if women and men else ("F" if women else "M")
        return out
