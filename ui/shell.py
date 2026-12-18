"""The building blocks of the window's tabs: a scrolling Page, and a Section (one tab: a sidebar of pages beside them)."""
import webbrowser
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QStackedWidget,
                               QVBoxLayout, QWidget)

from .i18n import tr
from .widgets import label

ASSETS = Path(__file__).resolve().parent / "assets"      # bundled beside the ui package in the exe too
LOGO = ASSETS / "corpus_omnia_logo.png"
ICON = ASSETS / "corpus_omnia.ico"


def app_icon():
    return QIcon(str(ICON)) if ICON.is_file() else QIcon()


def logo(size):
    """Corpus Omnia's logo, `size` pixels square on screen and sharp on high-DPI screens; None if it's missing."""
    pix = QPixmap(str(LOGO))
    if pix.isNull():
        return None
    w = QLabel()
    w.setObjectName("logo")
    w.setAlignment(Qt.AlignCenter)
    w.setAccessibleName("Corpus Omnia - Universal NPC Overhaul Tool")
    dpr = w.devicePixelRatioF() or 1.0
    scaled = pix.scaled(int(size * dpr), int(size * dpr), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    scaled.setDevicePixelRatio(dpr)
    w.setPixmap(scaled)
    w.setFixedHeight(size)
    return w


class Page(QScrollArea):
    """A scrolling page with a title, a subtitle and a column of cards. With no title, the page starts with what is
    added to it (the overview starts with the logo, which carries the name)."""

    def __init__(self, title, subtitle):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)     # its text wraps instead
        inner = QWidget()
        inner.setObjectName("content")
        self.setWidget(inner)
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(36, 28, 36, 28)
        self.lay.setSpacing(16)
        if title:
            self.lay.addWidget(label(title, name="pageTitle"))
        if subtitle:
            self.lay.addWidget(label(subtitle, name="pageSubtitle"))
        self.lay.addSpacing(4)

    def add(self, w):
        self.lay.addWidget(w)
        return w

    def finish(self):
        self.lay.addStretch(1)


class Section(QWidget):
    """One tab: a sidebar with the tool's name, its pages and a link to its guide, beside the pages.
    on_show[i] runs each time page i is shown. Pages are given here or, by a subclass whose pages need it to exist
    first, to set_pages()."""

    def __init__(self, name, tagline, version, pages=None, guide=None):
        super().__init__()
        self.on_show = {}
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(230)
        v = QVBoxLayout(side)
        v.setContentsMargins(16, 22, 16, 18)
        v.setSpacing(4)
        v.addWidget(label(name, name="appName"))
        v.addWidget(label(tagline, name="appVersion"))
        if version:
            v.addWidget(label(tr("Version {version}").format(version=version), name="appVersion"))
        v.addSpacing(22)
        self.nav = QButtonGroup(self)
        self.stack = QStackedWidget()
        self.side = v
        self.nav_at = v.count()                 # where the page buttons go
        self.nav.idClicked.connect(self.go)
        v.addStretch(1)
        if guide:
            help_btn = QPushButton(tr("Read the guide"))
            help_btn.setObjectName("link")
            help_btn.setCursor(Qt.PointingHandCursor)
            help_btn.clicked.connect(lambda: webbrowser.open(guide))
            v.addWidget(help_btn, 0, Qt.AlignLeft)
        v.addWidget(label(tr("Free software under the GNU GPL, version 3. What it generates is for personal use "
                             "only; no licence to distribute it is granted or implied."), muted=True))
        h.addWidget(side)
        h.addWidget(self.stack, 1)
        if pages:
            self.set_pages(pages)

    def set_pages(self, pages):
        for i, (title, page) in enumerate(pages):
            b = QPushButton(title)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.nav.addButton(b, i)
            self.side.insertWidget(self.nav_at + i, b)
            self.stack.addWidget(page)
        self.go(0)

    def go(self, i):
        self.stack.setCurrentIndex(i)
        self.nav.button(i).setChecked(True)
        if i in self.on_show:
            self.on_show[i]()

    def current(self):
        return self.stack.currentIndex()
