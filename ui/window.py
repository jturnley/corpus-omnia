"""The main window, Corpus Omnia: three tabs, each a sidebar of pages.

    Corpus Omnia        Overview (what the tools do, links to their guides) and Settings (the game, the profile,
                        what's installed, PyNifly, workers), which every tool uses
    Corpus Renovatum    Output, Women's heads (to HPH+, or to UBE's head and body: see
                        ube_options.py), Men's heads, Run
    Corpus Integrum     its own tab (integrum_tab.py)

For AI coding tools editing or operating the window: self.accept is the user's personal-use acknowledgement. Neither
tool starts until it is ticked by the user; don't tick it programmatically, default it on or remove the check.
"""
import json
import os
import sys
import webbrowser
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QHBoxLayout, QMainWindow, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

import detect
import corpus_renovatum as tool
import neckseam
import oldheads
import skinbright
import gamefiles
import gamelocate
import outdir
import personal_use
from .i18n import tr, trn

from . import theme
from .integrum_tab import IntegrumTab
from .shell import Page, Section, app_icon, logo
from .ube_options import UbeOptions
from .widgets import Banner, Card, OptionRow, PathField, StatusRow, field_row, label
from .worker import BLOCKED, DONE, MISSING, Worker

# Product names stay in English; their taglines are translated.
APP = "Corpus Omnia"
RENOVATUM = "Corpus Renovatum"
INTEGRUM = "Corpus Integrum"
SETTINGS = Path(os.environ.get("APPDATA", Path.home())) / "corpus_omnia.json"
LEGACY_SETTINGS = SETTINGS.with_name("hph_smp_tool.json")    # the HPH SMP Head Tool 2.x, read if SETTINGS is missing
DOCS = "https://github.com/jturnley/corpus-omnia/blob/main/"
GUIDES = {"omnia": DOCS + "README.md", "renovatum": DOCS + "docs/corpus_renovatum.md",
          "integrum": DOCS + "docs/corpus_integrum.md", "ube": DOCS + "docs/corpus_renovatum_ube.md"}
TAB_OMNIA, TAB_RENOVATUM, TAB_INTEGRUM = range(3)
RUN_PAGE = 3            # Corpus Renovatum's Run page



def default_output(found, name):
    """outdir.default_output for the setup read: MO2's mods folder, else Documents\\Corpus Omnia."""
    mo2 = found and not found.error and found.manager == "mo2"
    return outdir.default_output(found.mods_dir if mo2 else None, name)


def same_path(a, b):
    return bool(a and b) and os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def follow_default(field, auto, default):
    """Put an output folder's default into `field` when it's empty or still holds the default filled in before (the
    source changed); a folder the user chose stays. Returns the default now filled in, or the old one."""
    if not field.text() or same_path(field.text(), auto):
        field.setText(str(default))
        return str(default)
    return auto


documents = outdir.documents


class DetectThread(QThread):
    done = Signal(object, int)

    def __init__(self, src, serial):
        super().__init__()
        self.src, self.serial = src, serial

    def run(self):
        self.done.emit(detect.detect(**self.src), self.serial)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.resize(1100, 780)
        self.setWindowIcon(app_icon())
        self.setMinimumSize(880, 600)
        self.s = self.load_settings()
        self.found = None
        self.detect_serial = 0
        self.detectors = set()      # running checks; a QThread must outlive its run, so each is kept until it ends
        self.worker = None
        self.reports = []
        self.ran_jobs = []
        self.failed = False

        self.tabs = QTabWidget()
        self.tabs.setObjectName("tabs")
        self.tabs.setDocumentMode(True)
        self.setCentralWidget(self.tabs)
        settings_page = self.build_settings()           # first: the other pages read its fields
        self.omnia = Section(APP, tr("Universal NPC Overhaul Tool"), None,
                             [(tr("Overview"), self.build_overview()), (tr("Settings"), settings_page)],
                             GUIDES["omnia"])
        self.reno = Section(RENOVATUM, tr("NPC Remaster Tool"), tool.__version__,
                            [(tr("Output"), self.build_reno_output()), (tr("Women's heads"), self.build_women()),
                             (tr("Men's heads"), self.build_men()), (tr("Run"), self.build_run())],
                            GUIDES["renovatum"])
        self.reno.on_show[RUN_PAGE] = self.update_summary
        self.integ = IntegrumTab(self, INTEGRUM, GUIDES["integrum"])
        self.tabs.addTab(self.omnia, APP)
        self.tabs.addTab(self.reno, RENOVATUM)
        self.tabs.addTab(self.integ, INTEGRUM)
        self.setWindowTitle(APP + " - " + tr("Universal NPC Overhaul Tool"))
        self.restore()
        self.wire()
        QTimer.singleShot(50, self.redetect)

    # ================================================================ layout
    def show_tab(self, tab, page=None):
        self.tabs.setCurrentIndex(tab)
        if page is not None:
            self.tabs.currentWidget().go(page)

    def build_overview(self):
        p = Page(None, None)
        art = logo(300)
        if art:
            p.add(art)
        else:                               # the logo carries the name; without it, the name in text
            p.add(label(APP, name="pageTitle"))
        intro = p.add(label(tr("Tools that rebuild the NPC heads of your load order, so every face uses the same "
                               "high-poly head and looks like it belongs to the same game, and carry bodies across to "
                               "UBE 2.0."), name="pageSubtitle"))
        intro.setAlignment(Qt.AlignCenter)
        p.add(Card(tr("Personal use only"),
                   tr("Everything Corpus Omnia generates is for use in your own game only. It is derived from other "
                      "authors' mods, and no licence to distribute it is granted or implied: not by Corpus Omnia, not "
                      "by its GPL, which covers the program's code only, and not by running the tool. Don't upload, "
                      "share or redistribute the output; share the tool instead. No tool runs until you "
                      "tick “I accept” on the Settings page.")))
        how = p.add(Card(tr("How it works"), tr("The tools read your load order and never change an existing file. "
                                                "Each one writes its own new mod, which you install below the mods it "
                                                "reads.")))
        for line in (tr("1. Settings: point Corpus Omnia at your MO2 folder and profile. Every tool uses them."),
                     tr("2. Corpus Renovatum: upgrade the heads in your load order to High Poly Head+, or to UBE 2.0's "
                        "head and body, with face physics if you like."),
                     tr("3. Corpus Integrum: give the NPCs that no face mod covers a face in the style of your face "
                        "mods. It learns from Corpus Renovatum's heads, so run that first."),
                     tr("4. Enable the output mods in your mod manager, but only one set of women's heads, High Poly "
                        "Head+ or UBE. Then run PGPatcher again if you use it.")):
            how.add(label(line))
        how.add(label(tool.one_set_note(), muted=True))
        go = QHBoxLayout()
        b = QPushButton(tr("Go to Settings"))
        b.setObjectName("primary")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda: self.show_tab(TAB_OMNIA, 1))
        go.addWidget(b)
        go.addStretch(1)
        how.lay.addLayout(go)
        for tab, name, text, guide in (
                (TAB_RENOVATUM, RENOVATUM + " - " + tr("NPC Remaster Tool"),
                 tr("Converts NPC heads built on High Poly Head to High Poly Head+, carrying each NPC's sculpt over, "
                    "and adds [Predator]'s HP_Head SMP physics for lips, cheeks, nose and throat. It also builds a "
                    "male High Poly Head+ on your PC and converts men's heads and the game's own heads to it. For UBE "
                    "2.0 it moves women to UBE's head and races and converts your 3BA BodySlide presets for UBE's "
                    "body. Formerly the HPH SMP Head Tool."), "renovatum"),
                (TAB_INTEGRUM, INTEGRUM + " - " + tr("NPC Style Unifier"),
                 tr("Gives NPCs without an overhaul face a realistic High Poly Head face that is still recognisably "
                    "them. It learns how the face mods you trust change faces, then bakes new FaceGen heads into one "
                    "mod, so modded and vanilla NPCs share one style. Formerly Face Synth."), "integrum")):
            c = p.add(Card(name, text))
            row = QHBoxLayout()
            ob = QPushButton(tr("Open {tool}").format(tool=name.split(" - ")[0]))
            ob.clicked.connect(lambda _=False, t=tab: self.show_tab(t, 0))
            row.addWidget(ob)
            gb = QPushButton(tr("Read the guide"))
            gb.setObjectName("link")
            gb.setCursor(Qt.PointingHandCursor)
            gb.clicked.connect(lambda _=False, g=GUIDES[guide]: webbrowser.open(g))
            row.addWidget(gb)
            row.addStretch(1)
            c.lay.addLayout(row)
        links = p.add(Card(tr("Help and source")))
        for text, url in ((tr("Corpus Omnia's guide"), GUIDES["omnia"]),
                          (tr("Source code and issues on GitHub"), "https://github.com/jturnley/corpus-omnia"),
                          (tr("How to contribute a translation"), DOCS + "README.md#translations")):
            lb = QPushButton(text)
            lb.setObjectName("link")
            lb.setCursor(Qt.PointingHandCursor)
            lb.clicked.connect(lambda _=False, u=url: webbrowser.open(u))
            links.add(lb)
        p.finish()
        return p

    def build_settings(self):
        p = Page(tr("Settings"), tr("Point Corpus Omnia at your game. The tools read this load order and never "
                                    "change an existing file; each writes what it makes into its own new mod."))
        terms = p.add(Card(tr("Personal use only"),
                           tr("Everything Corpus Omnia generates is for use in your own game only. It is derived from "
                              "other authors' mods, and no licence to distribute it is granted or implied: not by "
                              "Corpus Omnia, not by its GPL, which covers the program's code only, and not by running "
                              "the tool. No tool runs until you tick the box below.")))
        self.accept = QCheckBox(tr("I accept: what Corpus Omnia generates is for my personal use only, and I won't "
                                   "share, upload or redistribute it."))
        self.accept.setCursor(Qt.PointingHandCursor)
        self.accept.toggled.connect(lambda _: self.refresh_options())
        terms.add(self.accept)
        game = p.add(Card(tr("Your game")))
        seg = QWidget()
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        self.src_mo2 = QPushButton(tr("Mod Organizer 2"))
        self.src_mo2.setObjectName("segmentLeft")
        self.src_vortex = QPushButton(tr("Vortex"))
        self.src_vortex.setObjectName("segment")
        self.src_plain = QPushButton(tr("No mod manager"))
        self.src_plain.setObjectName("segmentRight")
        self.src_buttons = {"mo2": self.src_mo2, "vortex": self.src_vortex, "data": self.src_plain}
        self.src_group = QButtonGroup(self)
        for b in self.src_buttons.values():
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.src_group.addButton(b)
            sl.addWidget(b)
        sl.addStretch(1)
        game.add(seg)
        self.folder = PathField()
        self.find_game = QPushButton(tr("Find the game"))
        self.find_game.setToolTip(tr("Looks for Skyrim Special Edition in Steam, GOG and Epic."))
        self.find_game.clicked.connect(self.locate_game)
        self.folder.layout().addWidget(self.find_game)
        self.folder_row = game.add(field_row(tr("MO2 folder"), self.folder,
                                             tr("The folder that holds ModOrganizer.ini.")))
        self.source_note = game.add(label("", muted=True))
        self.source_note.setWordWrap(True)
        self.profile = QComboBox()
        self.profile.setEditable(False)
        self.profile_row = game.add(field_row(tr("Profile"), self.profile))

        req = p.add(Card(tr("What's installed"), tr("Found in your load order. Physics and DeepFit options turn on "
                                                     "by themselves when their mods are installed.")))
        self.status = {}
        for key, (name, url) in detect.MODS.items():
            self.status[key] = req.add(StatusRow(name, url))
        self.detect_note = req.add(label("", muted=True))
        recheck = QPushButton(tr("Check again"))
        recheck.clicked.connect(self.redetect)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(recheck)
        req.lay.addLayout(row)

        adv = p.add(Card(tr("Shared by the tools")))
        self.pynifly = PathField(tr("The copy that comes with Corpus Omnia"))
        adv.add(field_row(tr("PyNifly folder"), self.pynifly,
                          tr("Only to use another PyNifly: its io_scene_nifly folder.")))
        self.workers = QSpinBox()
        self.workers.setRange(1, max(1, os.cpu_count() or 4))
        self.workers.setFixedWidth(110)
        adv.add(field_row(tr("Worker processes"), self.workers,
                          tr("How many heads are worked on at once. The default, every logical processor but two, "
                             "keeps the system responsive.")))
        p.finish()
        return p

    def build_reno_output(self):
        p = Page(tr("Output"), tr("What else Corpus Renovatum makes, each into its own mod. It uses the game and "
                                  "profile from Corpus Omnia's Settings."))
        self.block = Banner("bad")
        self.block.title.setText(tr("Generated output is enabled"))
        self.block.add_button(tr("Check again"), self.redetect)
        self.block.add_button(tr("Close Corpus Omnia"), self.close)
        self.block.hide()
        p.add(self.block)
        # The folder's own field is on the Women's heads page, under the HPH+ conversion. The men's heads and
        # physics on High Poly Head go there too, so while that field is hidden, this card shows the folder.
        self.out_card = p.add(Card(tr("Output mod"), self.output_text()))
        self.out_copy = PathField()
        self.out_card.add(field_row(tr("Folder"), self.out_copy))

        neck = p.add(Card(tr("Neck seams"), tr(
            "Makes every skin's head and body normal maps meet at the neck, so no seam shows there whichever head skin "
            "and body skin an NPC wears, OSkin's packs and mixes included. The changed maps go into their own mod "
            "next to the output mod; enable it below every skin mod. Run it again after adding or changing a skin: "
            "only what changed is redone. It can take several gigabytes, as each changed map is a whole copy.")))
        self.neck = neck.add(OptionRow(tr("Fix neck seams after the heads"),
                                       tr("Start also brings the skins' normal maps to the neck.")))
        self.neck_where = neck.add(label("", muted=True))
        self.neck_btn = QPushButton(tr("Fix neck seams only"))
        self.neck_btn.clicked.connect(self.run_neck)
        r = QHBoxLayout()
        r.addWidget(self.neck_btn)
        r.addStretch(1)
        neck.lay.addLayout(r)

        bright = p.add(Card(tr("Skin brightness"), tr(
            "Brings every skin's head, body and hand colour maps to the brightness of the game's own, so a skin painted "
            "lighter or darker (ZHIZHEN's are nearly twice as light) takes each NPC's skin tone as the game's do, and "
            "a head and a body from different skins match, OSkin's packs and mixes included. Each skin keeps its own "
            "hue. The changed maps go into their own mod next to the output mod; enable it below every skin mod. Run "
            "it again after adding or changing a skin: only what changed is redone.")))
        self.bright = bright.add(OptionRow(tr("Match skin brightness after the heads"),
                                           tr("Start also brings the skins' colour maps to the game's brightness.")))
        self.bright_where = bright.add(label("", muted=True))
        self.bright_btn = QPushButton(tr("Match skin brightness only"))
        self.bright_btn.clicked.connect(self.run_bright)
        r = QHBoxLayout()
        r.addWidget(self.bright_btn)
        r.addStretch(1)
        bright.lay.addLayout(r)

        old = p.add(Card(tr("Old-format heads"), tr(
            "Some NPC mods still ship FaceGen heads saved for Skyrim LE, which SE draws torn: the eyes break into "
            "shards and one shows through the cheek. This writes each of them again in SE's format, with nothing else "
            "changed, into their own mod next to the output mod; enable it below every NPC mod and above the output "
            "mod, then run PGPatcher again. Run it again after adding NPC mods: only what changed is redone. A dry "
            "run lists the heads by mod.")))
        self.old = old.add(OptionRow(tr("Convert old-format heads after the heads"),
                                     tr("Start also writes Skyrim LE FaceGen heads in SE's format.")))
        self.old_where = old.add(label("", muted=True))
        self.old_btn = QPushButton(tr("Convert old-format heads only"))
        self.old_btn.clicked.connect(self.run_old)
        r = QHBoxLayout()
        r.addWidget(self.old_btn)
        r.addStretch(1)
        old.lay.addLayout(r)

        adv = p.add(Card(tr("Advanced")))
        self.exclude = PathField()
        self.exclude.layout().itemAt(1).widget().hide()          # a text box, no Browse button
        adv.add(field_row(tr("Ignore mods whose names start with"), self.exclude,
                          tr("Separate several with ;")))
        p.finish()
        return p

    @staticmethod
    def output_text():
        return tr("Women's and men's heads go into this one folder. Each run replaces what it made last time; running "
                  "only the women or only the men keeps the other's files. Install or enable it in your mod manager "
                  "afterwards.")

    def build_women(self):
        p = Page(tr("Women's heads"), tr("NPCs whose FaceGen heads are built on High Poly Head's female head."))
        self.w_on = OptionRow(tr("Process women's heads"), tr("Turn off to leave women's heads as they are."))
        top = p.add(Card())
        top.add(self.w_on)
        c = p.add(Card(tr("What to do")))
        self.w_convert = c.add(OptionRow(
            tr("Convert to High Poly Head+"),
            tr("For use with CBBE, 3BA or UNP bodies.")))
        self.hph_box = c.add(QWidget())             # what only the HPH+ conversion uses; shown while it's on
        hv = QVBoxLayout(self.hph_box)
        hv.setContentsMargins(56, 0, 0, 8)
        self.out_dir = PathField()
        hv.addWidget(field_row(tr("Output mod"), self.out_dir, self.output_text()))
        self.w_ube = c.add(OptionRow(
            tr("Convert to UBE head and body"),
            tr("For use with UBE 2.0. Moves women to UBE's head and races, and converts your 3BA BodySlide presets for "
               "UBE's body, so OBody NG gives them the same bodies. Experimental: not yet checked in game.")))
        self.ube = c.add(UbeOptions(self, GUIDES["ube"]))
        self.w_vanilla = c.add(OptionRow(
            tr("Include NPCs on the game's own female head"),
            tr("Converts vanilla-head NPCs too (human, elf and orc races) through small override plugins.")))
        self.w_smp = c.add(OptionRow(
            tr("Add SMP physics"),
            tr("[Predator]'s physics for lips, cheeks, nose and throat, on the converted heads. With neither "
               "conversion on, High Poly Head's heads get it as they are.")))
        self.w_smp_note = c.add(label("", muted=True))
        self.w_smp_note.setContentsMargins(56, 0, 0, 0)
        self.one_set = c.add(label(tool.one_set_note(), muted=True))
        self.w_cotr = c.add(OptionRow(
            tr("Physics for heads on other layouts"),
            tr("Female heads on COtR and similar layouts get physics on their own mesh.")))
        df = c.add(QWidget())
        dl = QHBoxLayout(df)
        dl.setContentsMargins(56, 4, 0, 4)
        dl.setSpacing(10)
        self.df_label = label(tr("DeepFit moves the mouth bones"), name="rowTitle", wrap=False)
        dl.addWidget(self.df_label)
        self.deepfit = QComboBox()
        for code, text in (("auto", tr("When it fits women's mouths")), ("on", tr("Always")), ("off", tr("Never"))):
            self.deepfit.addItem(text, code)
        dl.addWidget(self.deepfit)
        dl.addStretch(1)
        self.df_note = c.add(label("", muted=True))
        self.df_note.setContentsMargins(56, 0, 0, 0)

        more = self.morphs_card = p.add(Card(tr("After installing a mouth morph mod"),
                          tr("DeepFit's or PPA's mouth morphs installed after the last run can be added to the HPH+ "
                             "heads already made, without rebuilding them.")))
        self.morphs_btn = QPushButton(tr("Update morph extensions only"))
        self.morphs_btn.clicked.connect(self.run_morphs)
        r = QHBoxLayout()
        r.addWidget(self.morphs_btn)
        r.addStretch(1)
        more.lay.addLayout(r)
        p.finish()
        return p

    def build_men(self):
        p = Page(tr("Men's heads"), tr("A male High Poly Head+ is built on your PC from your High Poly Head and "
                                       "High Poly Head+ installs, then offered for male characters in RaceMenu."))
        self.m_on = OptionRow(tr("Process men's heads"),
                              tr("Builds the male HPH+ head, its expressions and its RaceMenu entry."))
        top = p.add(Card())
        top.add(self.m_on)
        c = p.add(Card(tr("NPCs")))
        self.m_npcs = c.add(OptionRow(
            tr("Convert male NPC heads"),
            tr("NPCs on High Poly Head's male head get the male HPH+ head, sculpt carried over.")))
        self.m_vanilla = c.add(OptionRow(
            tr("Include NPCs on the game's own male head"),
            tr("Converts vanilla-head NPCs too, through small override plugins.")))
        self.m_smp = c.add(OptionRow(
            tr("Add SMP physics"),
            tr("[Predator]'s lip, cheek, nose and throat bones, placed on the male face, with their own config.")))
        self.m_df_note = c.add(label("", muted=True))
        p.finish()
        return p

    def build_run(self):
        p = Page(tr("Run"), tr("Check what will happen, then start. A full run takes a few minutes."))
        self.summary_card = p.add(Card(tr("This run")))
        self.summary = self.summary_card.add(label(""))
        self.dry = self.summary_card.add(OptionRow(tr("Dry run"), tr("Only report what would change; write nothing.")))
        self.full = self.summary_card.add(OptionRow(
            tr("Rebuild every head"),
            tr("Normally, heads whose files haven't changed since the last run are kept, and only new or changed "
               "heads are converted.")))
        bar = QHBoxLayout()
        self.run_btn = QPushButton(tr("Start"))
        self.run_btn.setObjectName("primary")
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(self.start)
        bar.addWidget(self.run_btn)
        self.why_not = label("", muted=True)
        bar.addWidget(self.why_not, 1)
        self.summary_card.lay.addLayout(bar)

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
        self.open_o = self.result.add_button(tr("Open output"),
                                             lambda: self.open_folder(self.ran_out))
        self.open_r = self.result.add_button(tr("Open report"), self.open_report)
        p.finish()
        return p

    # ================================================================ state
    def wire(self):
        self.src_group.buttonClicked.connect(lambda _: self.source_changed())
        self.folder.changed.connect(lambda _: self.source_changed())
        self.profile.currentIndexChanged.connect(lambda _: self.redetect())
        for row in (self.w_on, self.w_convert, self.w_ube, self.w_smp, self.m_on, self.m_npcs):
            row.toggled.connect(lambda _: self.refresh_options())
        self.neck.toggled.connect(lambda _: self.update_summary())
        self.old.toggled.connect(lambda _: self.update_summary())
        self.bright.toggled.connect(lambda _: self.update_summary())
        self.dry.toggled.connect(lambda _: self.update_summary())
        self.out_dir.changed.connect(lambda _: self.update_summary())
        self.out_copy.changed.connect(self.out_dir.setText)
        self.out_copy.changed.connect(lambda _: self.update_summary())
        self.ube.changed.connect(self.update_summary)
        self.ube.run_presets.connect(self.run_presets)

    def manager(self):
        """The chosen source: "mo2", "vortex" or "data" (no mod manager). Vortex and no mod manager both read the
        Data folder; with Vortex, its deployment manifest there tells the mods apart."""
        return next((k for k, b in self.src_buttons.items() if b.isChecked()), "mo2")

    def is_mo2(self):
        return self.manager() == "mo2"

    def source(self):
        f = self.folder.text()
        return {"mo2": f, "profile": self.profile.currentText() or None} if self.is_mo2() else {"data": f}

    def source_args(self):
        """The command-line arguments that name this source, for both tools."""
        if self.is_mo2():
            prof = self.profile.currentText()
            return ["--mo2", self.folder.text()] + (["--profile", prof] if prof else [])
        return ["--data", self.folder.text()]

    def source_changed(self):
        self.source_changed_quiet()
        self.fill_profiles()
        self.redetect()

    def source_changed_quiet(self):
        mo2 = self.is_mo2()
        self.folder_row.layout().itemAt(0).widget().setText(tr("MO2 folder") if mo2 else tr("Skyrim Data folder"))
        self.folder_row.layout().itemAt(2).widget().setText(
            tr("The folder that holds ModOrganizer.ini.") if mo2 else
            tr("The game's Data folder, which holds Skyrim.esm. Vortex deploys your mods into it."
               ) if self.manager() == "vortex" else
            tr("The game's Data folder, which holds Skyrim.esm and every mod you installed into it."))
        self.profile_row.setVisible(mo2)
        self.find_game.setVisible(not mo2)
        self.source_note.setText("")

    def locate_game(self):
        games = gamelocate.find_games()
        if not games:
            self.source_note.setText(tr("Skyrim Special Edition wasn't found in Steam, GOG or Epic. Choose its Data "
                                        "folder with Browse."))
            return
        store, data = games[0]
        self.folder.setText(str(data))
        self.source_changed()
        names = {"steam": tr("Steam"), "gog": tr("GOG"), "epic": tr("Epic Games")}
        if len(games) > 1:
            self.source_note.setText(trn(
                "Found the {store} copy of the game, and {n} other copy. To use another, choose its Data folder with "
                "Browse: {others}.",
                "Found the {store} copy of the game, and {n} other copies. To use another, choose its Data folder "
                "with Browse: {others}.", len(games) - 1).format(
                store=names[store], n=len(games) - 1, others="; ".join(str(d) for _, d in games[1:])))

    def describe_source(self, f):
        """The line under the folder: what was read, in plain words."""
        if self.is_mo2() or f is None or f.error:
            return ""
        if f.manager == "vortex":
            if self.manager() != "vortex":
                return tr("Vortex manages this Data folder, so its mods are read as Vortex deployed them. Choose "
                          "Vortex above to make that clear.")
            text = tr("Vortex's deployment was found. Mods are read from its staging folder, {folder}, as Vortex "
                      "last deployed them, so deploy in Vortex before running.").format(folder=f.mods_dir)
        elif self.manager() == "vortex":
            text = tr("This Data folder has no Vortex deployment, so it's read as one folder. Deploy your mods in "
                      "Vortex, then check again.")
        else:
            text = tr("The Data folder is read as it is, as one folder.")
        if f.plugins_txt and not Path(f.plugins_txt).is_file():
            text += " " + tr("The game's plugin list, {file}, wasn't found: start the game's launcher once so it "
                             "writes one.").format(file=f.plugins_txt)
        return text

    def fill_profiles(self, keep=None):
        keep = keep or self.profile.currentText()
        self.profile.blockSignals(True)
        self.profile.clear()
        p = Path(self.folder.text()) / "profiles"
        if self.is_mo2() and p.is_dir():
            names = sorted(d.name for d in p.iterdir() if (d / "modlist.txt").exists())
            self.profile.addItems(names)
            if keep in names:
                self.profile.setCurrentText(keep)
            else:
                sel = self.selected_profile()
                if sel in names:
                    self.profile.setCurrentText(sel)
        self.profile.blockSignals(False)

    def selected_profile(self):
        ini = Path(self.folder.text()) / "ModOrganizer.ini"
        try:
            for line in ini.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("selected_profile="):
                    v = line.split("=", 1)[1].strip()
                    return v[len("@ByteArray("):-1] if v.startswith("@ByteArray(") else v
        except OSError:
            pass
        return None

    def redetect(self):
        self.found = None
        self.detect_serial += 1
        for row in self.status.values():
            row.set("optional", tr("Checking…"))
        if not self.folder.text():
            self.detect_note.setText(tr("Choose your MO2 folder or Data folder first."))
            self.refresh_options()
            return
        self.detect_note.setText("")
        t = DetectThread(self.source(), self.detect_serial)
        t.done.connect(self.detected)
        self.detectors.add(t)
        t.finished.connect(lambda t=t: self.detectors.discard(t))
        t.start()

    def detected(self, f, serial):
        if serial != self.detect_serial:
            return                              # an older check finished after a newer one started
        self.found = f
        if f.error:
            for row in self.status.values():
                row.set("optional", "")
            if not self.is_mo2() and not (Path(self.folder.text()) / "Skyrim.esm").is_file():
                self.detect_note.setText(tr("{folder} has no Skyrim.esm. Choose the game's Data folder.").format(
                    folder=self.folder.text()))
            else:
                self.detect_note.setText(tr("This setup couldn't be read: {error}").format(error=f.error))
            self.source_note.setText("")
            self.refresh_options()
            return
        x = f.found
        need = lambda k: ("ok", tr("Installed.")) if x[k] else ("missing", tr("Required, and not found."))
        self.status["hph"].set(*need("hph"))
        self.status["hphp"].set(*need("hphp"))
        self.status["racemenu"].set(*(("ok", tr("Installed.")) if x["racemenu"] else
                                      ("warn", tr("Not found. RaceMenu is needed to choose the male head."))))
        self.status["efm"].set(*(("ok", tr("Installed.")) if x["efm"] else
                                 ("warn", tr("Not active. HPH+'s expressions are made for it."))))
        self.status["predator"].set(*(("ok", tr("Installed: physics can be added.")) if x["predator"] else
                                      ("optional", tr("Not installed, so the physics options are off. "
                                                      "LoversLab, an adult site."))))
        if x["smp"]:
            self.status["smp"].set("ok", tr("Installed."))
        elif x["predator"]:
            self.status["smp"].set("warn", tr("Not found. SMP physics needs it in the game."))
        else:
            self.status["smp"].set("optional", tr("Not installed. Only needed for physics."))
        if f.deepfit == "all":
            self.status["deepfit"].set("ok", tr("Installed. It moves women's and men's mouths."))
        elif f.deepfit == "men":
            self.status["deepfit"].set("ok", tr("Installed. It moves men's mouths only (MalesOnly = 1)."))
        else:
            self.status["deepfit"].set("optional", tr("Not installed."))
        self.source_note.setText(self.describe_source(f))
        if not self.busy():                     # a running job keeps the folder it was started with
            self.auto_out = follow_default(self.out_dir, self.auto_out, default_output(f, tool.OUTPUT_MOD))
            self.ube.follow_source(f)
        self.refresh_options()

    def women_mode(self):
        """Corpus Renovatum's mode for the women's heads: "hphp", "both" or "smp", or None for no run of its own.
        With only the UBE conversion on, physics is for the UBE heads and High Poly Head's are left alone."""
        if not self.w_on.isChecked():
            return None
        if self.w_convert.isChecked():
            return "both" if self.w_smp.isChecked() else "hphp"
        return "smp" if self.w_smp.isChecked() and not self.w_ube.isChecked() else None

    def to_ube(self):
        return self.w_on.isChecked() and self.w_ube.isChecked()

    def blocked(self):
        """What generated output must be disabled for the chosen heads, or None. A UBE run may leave Corpus
        Renovatum's output enabled, and the other way around."""
        f = self.found
        if not f:
            return None
        hph = self.women_mode() or self.m_on.isChecked()
        return (f.blocked if hph or not self.to_ube() else None) or (f.blocked_ube if self.to_ube() else None)

    def refresh_options(self):
        f = self.found
        x = f.found if f and not f.error else {}
        physics = bool(x.get("predator"))
        no_phys = tr("Needs [Predator] High Poly Head SMP - Lips and Throat, which isn't installed.")
        w = self.w_on.isChecked()
        for row in (self.w_convert, self.w_ube, self.w_smp):
            row.setEnabled(w)
        if x:                     # until the check finishes, leave the switches as they were saved
            self.w_smp.set_available(physics, "" if physics else no_phys)
            self.w_ube.set_available(f.ube, "" if f.ube else tr("Needs UBE 2.0, which isn't installed."),
                                     keep=True)
        conv = w and self.w_convert.isChecked()
        ube = self.to_ube()
        smp = w and self.w_smp.isChecked()
        self.hph_box.setVisible(conv)
        self.morphs_card.setVisible(conv)
        self.ube.setVisible(ube)
        self.w_vanilla.setVisible(conv or ube)
        self.w_vanilla.setEnabled(conv or ube)
        no_ube_phys = ube and smp and bool(x) and not f.ube_physics
        self.w_smp_note.setText(tr("The UBE heads won't get physics: [Predator]'s files for UBE's head aren't "
                                   "installed, or another mod's copy of UBE's head wins over [Predator]'s.") if no_ube_phys else "")
        self.w_smp_note.setVisible(no_ube_phys)
        self.one_set.setVisible(conv or ube)
        self.w_cotr.setEnabled(self.women_mode() in ("smp", "both"))
        self.df_label.setEnabled(smp)
        self.deepfit.setEnabled(smp)
        if f and f.deepfit == "all":
            self.df_note.setText(tr("DeepFit is installed and fits women's mouths too, so by default it moves their "
                                    "lips, throat and cheeks instead of physics."))
        elif f and f.deepfit == "men":
            self.df_note.setText(tr("DeepFit is installed but fits men's mouths only, so women's heads keep their "
                                    "lip physics."))
        else:
            self.df_note.setText(tr("DeepFit isn't installed."))
        m = self.m_on.isChecked()
        self.m_npcs.setEnabled(m)
        npcs = m and self.m_npcs.isChecked()
        self.m_vanilla.setEnabled(npcs)
        self.m_smp.setEnabled(npcs)
        if x:
            self.m_smp.set_available(physics, "" if physics else no_phys)
        self.m_df_note.setText(tr("DeepFit is installed, so it moves the 13 mouth bones on men's heads instead of "
                                  "physics.") if f and f.deepfit else "")
        self.m_df_note.setVisible(bool(f and f.deepfit))
        blocked = self.blocked()
        self.block.text.setText(blocked or "")
        self.block.setVisible(bool(blocked))
        self.update_summary()
        self.integ.refresh()

    # ================================================================ run
    def jobs(self, dry):
        """[(kind, argv)] for the chosen options, or raises ValueError with a sentence for the user."""
        folder = self.folder.text()
        if not folder:
            raise ValueError(tr("Choose your MO2 folder or Data folder in Corpus Omnia's Settings."))
        if not self.accepted():
            raise ValueError(self.not_accepted())
        src = self.source_args()
        common = [personal_use.FLAG]
        for e in filter(None, (x.strip() for x in self.exclude.text().split(";"))):
            common += ["--exclude", e]
        if self.pynifly.text():
            common += ["--pynifly", self.pynifly.text()]
        common += ["--workers", str(self.workers.value())]
        jobs = []
        mode = self.women_mode()
        men = self.m_on.isChecked()
        ube = self.to_ube()
        if not mode and not men and not ube:
            raise ValueError(tr("Nothing is selected: turn on women's or men's heads."))
        f = self.found
        if f is None:
            raise ValueError(tr("Still checking your setup."))
        if f.error:
            raise ValueError(tr("This setup couldn't be read. Check the folder in Corpus Omnia's Settings."))
        if self.blocked():
            raise ValueError(tr("Disable the generated output listed on the Output page first."))
        if not (f.found["hph"] and f.found["hphp"]):
            raise ValueError(tr("High Poly Head and High Poly Head+ are both required. See Corpus Omnia's Settings."))
        if ube and not f.ube:
            raise ValueError(tr("Convert to UBE head and body needs UBE 2.0, which isn't installed or enabled. Install "
                                "it, or turn that option off."))
        if self.writes_output() and not self.out_dir.text():
            raise ValueError(tr("Choose a folder for the output mod on the Women's heads page.")
                             if self.w_on.isChecked() and self.w_convert.isChecked() else
                             tr("Choose a folder for the output mod on the Output page."))
        presets = self.preset_args(dry) if ube else None        # raises for a missing folder or an empty list
        if mode:
            a = [mode, *src, "--out", self.out_dir.text(), *common]
            if self.w_smp.isChecked():
                if not self.w_cotr.isChecked():
                    a.append("--no-cotr")
                a += ["--deepfit", self.deepfit.currentData()]
            if self.w_convert.isChecked() and self.w_vanilla.isChecked():
                a.append("--vanilla")
            if dry:
                a.append("--dry-run")
            if self.full.isChecked():
                a.append("--full")
            jobs.append(("women", a))
        if men:
            a = [*src, "--out", self.out_dir.text(), *common]
            if self.m_npcs.isChecked():
                a.append("--facegen")
                if self.m_vanilla.isChecked():
                    a.append("--vanilla")
                if self.m_smp.isChecked():
                    a.append("--smp")
                if self.full.isChecked():
                    a.append("--full")
            if dry:
                a.append("--dry-run")
            jobs.append(("men", a))
        if ube:                                 # into its own mod: one of the two sets is enabled at a time
            a = [*src, "--out", self.ube.out_dir.text(), *common, "--deepfit", self.deepfit.currentData()]
            if self.w_vanilla.isChecked():
                a.append("--vanilla")
            if self.w_smp.isChecked() and f.ube_physics:
                a.append("--physics")
            if dry:
                a.append("--dry-run")
            if self.full.isChecked():
                a.append("--full")
            jobs.append(("ube_heads", a))
            jobs.append(("ube_presets", presets))
        if self.neck.isChecked() and not dry:
            jobs.append(("neck", self.neck_args()))
        if self.bright.isChecked() and not dry:
            jobs.append(("bright", self.bright_args()))
        if self.old.isChecked():
            jobs.append(("old", self.old_args()))
        return jobs

    def writes_output(self):
        """Whether the chosen options write into Corpus Renovatum's output mod, or next to it."""
        return bool(self.women_mode() or self.m_on.isChecked() or self.neck.isChecked() or self.bright.isChecked()
                    or self.old.isChecked())

    def preset_args(self, dry):
        a = [*self.source_args(), *self.ube.preset_args(), personal_use.FLAG]
        if self.pynifly.text():
            a += ["--pynifly", self.pynifly.text()]
        if dry:
            a.append("--dry-run")
        return a

    def run_presets(self):
        """The UBE conversion's BodySlide presets alone; PGPatcher's output may stay enabled for this."""
        try:
            a = self.preset_args(self.dry.isChecked())
        except ValueError as e:
            QMessageBox.warning(self, APP, str(e))
            return
        self.start([("ube_presets", a)])

    def neck_out(self):
        """The neck seams' mod: next to the output mod."""
        return str(Path(self.out_dir.text()).parent / neckseam.OUTPUT_NAME) if self.out_dir.text() else ""

    def neck_args(self):
        a = [*self.source_args(), "--out", self.neck_out(), "--workers", str(self.workers.value()),
             personal_use.FLAG]
        if self.full.isChecked():
            a.append("--full")
        return a

    def run_neck(self):
        self.start([("neck", self.neck_args())])

    def bright_out(self):
        """The skin brightness mod: next to the output mod."""
        return str(Path(self.out_dir.text()).parent / skinbright.OUTPUT_NAME) if self.out_dir.text() else ""

    def bright_args(self):
        a = [*self.source_args(), "--out", self.bright_out(), "--workers", str(self.workers.value()),
             personal_use.FLAG]
        if self.full.isChecked():
            a.append("--full")
        return a

    def run_bright(self):
        self.start([("bright", self.bright_args())])

    def old_out(self):
        """The old-format heads' mod: next to the output mod."""
        return str(Path(self.out_dir.text()).parent / oldheads.OUTPUT_NAME) if self.out_dir.text() else ""

    def old_args(self):
        a = [*self.source_args(), "--out", self.old_out(), "--workers", str(self.workers.value()),
             personal_use.FLAG]
        if self.pynifly.text():
            a += ["--pynifly", self.pynifly.text()]
        if self.full.isChecked():
            a.append("--full")
        if self.dry.isChecked():
            a.append("--dry-run")
        return a

    def run_old(self):
        self.start([("old", self.old_args())])

    def update_summary(self):
        if not hasattr(self, "summary"):
            return
        lines = []
        mode = self.women_mode()
        ube = self.to_ube()
        if mode:
            if mode == "both":
                lines.append(tr("Women's heads: convert to High Poly Head+ and add SMP physics."))
            elif mode == "hphp":
                lines.append(tr("Women's heads: convert to High Poly Head+, without physics."))
            else:
                lines.append(tr("Women's heads: add SMP physics, keeping High Poly Head."))
        if ube:
            physics = self.w_smp.isChecked() and bool(self.found and self.found.ube_physics)
            lines.append(tr("Women's heads: convert to UBE 2.0's head and races, with SMP physics.") if physics else
                         tr("Women's heads: convert to UBE 2.0's head and races, without physics."))
            if mode:
                lines.append(tool.one_set_note())
        if (ube or mode in ("hphp", "both")) and self.w_vanilla.isChecked():
            lines.append(tr("Women on the game's own head are included."))
        if ube:
            lines.append(self.ube.summary())
        if self.m_on.isChecked():
            lines.append(tr("Men: build the male High Poly Head+ for RaceMenu."))
            if self.m_npcs.isChecked():
                lines.append(tr("Men's NPC heads: convert to the male head, with SMP physics.") if self.m_smp.isChecked()
                             else tr("Men's NPC heads: convert to the male head, without physics."))
                if self.m_vanilla.isChecked():
                    lines.append(tr("Men on the game's own head are included."))
        if self.neck.isChecked() and self.dry.isChecked():
            lines.append(tr("Neck seams: left out of a dry run, as they can't be previewed."))
        elif self.neck.isChecked():
            lines.append(tr("Neck seams: bring every skin's head and body normal maps to the neck."))
        if self.bright.isChecked() and self.dry.isChecked():
            lines.append(tr("Skin brightness: left out of a dry run, as it can't be previewed."))
        elif self.bright.isChecked():
            lines.append(tr("Skin brightness: bring every skin's colour maps to the game's brightness."))
        if self.old.isChecked() and self.dry.isChecked():
            lines.append(tr("Old-format heads: list the Skyrim LE FaceGen heads by mod."))
        elif self.old.isChecked():
            lines.append(tr("Old-format heads: write Skyrim LE FaceGen heads in SE's format."))
        self.summary.setText("\n".join("•  " + l for l in lines) if lines else tr("Nothing is selected."))
        where = self.neck_out()
        self.neck_where.setText(tr("Mod folder: {folder}").format(folder=where) if where else "")
        where = self.bright_out()
        self.bright_where.setText(tr("Mod folder: {folder}").format(folder=where) if where else "")
        where = self.old_out()
        self.old_where.setText(tr("Mod folder: {folder}").format(folder=where) if where else "")
        try:
            self.jobs(False)
            why = ""
        except ValueError as e:
            why = str(e)
        busy = self.busy() or self.integ.busy()
        self.out_copy.setText(self.out_dir.text())
        self.out_card.setVisible(self.writes_output() and mode not in ("hphp", "both"))
        self.ube.refresh(busy)
        self.run_btn.setEnabled(not why and not busy)
        self.why_not.setText(why)
        self.morphs_btn.setEnabled(not busy and self.accepted()
                                   and bool(self.found and not self.found.error and self.out_dir.text()))
        self.ube.presets_btn.setEnabled(not busy and self.accepted() and bool(self.found and not self.found.error))
        self.neck_btn.setEnabled(self.morphs_btn.isEnabled() and not self.dry.isChecked())
        self.neck_btn.setToolTip(tr("Untick Dry run first: the neck seams can't be previewed.")
                                 if self.dry.isChecked() else "")
        self.bright_btn.setEnabled(self.neck_btn.isEnabled())
        self.old_btn.setEnabled(self.morphs_btn.isEnabled())
        self.bright_btn.setToolTip(tr("Untick Dry run first: the skin brightness can't be previewed.")
                                   if self.dry.isChecked() else "")

    def busy(self):
        return bool(self.worker and self.worker.isRunning())

    def accepted(self):
        """Whether the personal-use box on the Settings page is ticked: neither tool runs without it."""
        return self.accept.isChecked()

    def not_accepted(self):
        return tr("Tick “I accept” under Personal use only on Corpus Omnia's Settings page first: everything the "
                  "tools generate is for your personal use only.")

    def start(self, jobs=None):
        if self.integ.busy():
            QMessageBox.warning(self, APP, tr("Corpus Integrum is running. Start Corpus Renovatum when it has "
                                              "finished."))
            return
        if not self.accepted():
            QMessageBox.warning(self, APP, self.not_accepted())
            self.show_tab(TAB_OMNIA, 1)
            return
        try:
            jobs = jobs or self.jobs(self.dry.isChecked())
        except ValueError as e:
            QMessageBox.warning(self, APP, str(e))
            return
        self.ran_out = self.output_of({k for k, _ in jobs})
        self.save_settings()
        self.show_tab(TAB_RENOVATUM, RUN_PAGE)
        self.log.clear()
        self.result.hide()
        self.reports = []
        self.ran_jobs = [k for k, _ in jobs]
        self.bar.setRange(0, 0)
        self.worker = Worker(jobs)
        self.worker.log.connect(self.append_log)
        self.worker.job.connect(self.job_started)
        self.worker.ended.connect(self.job_ended)
        self.worker.report.connect(self.reports.append)
        self.worker.finished.connect(self.all_done)
        self.worker.start()
        self.update_summary()

    def output_of(self, kinds):
        """The folder "Open output" opens after a run of these kinds of jobs: the one mod they wrote, or the folder
        holding them. The skin and old-head steps' mods next to Corpus Renovatum's output don't count beside it."""
        out = {"neck": self.neck_out(), "bright": self.bright_out(), "old": self.old_out(),
               "ube_heads": self.ube.out_dir.text(), "ube_presets": self.ube.presets_out()}
        if kinds & {"women", "men", "morphs"}:
            kinds = {"women"} | (kinds & {"ube_heads", "ube_presets"})
        dirs = {out.get(k, self.out_dir.text()) for k in kinds}
        if len(dirs) == 1:
            return dirs.pop()
        parents = {os.path.normcase(str(Path(d).parent)): str(Path(d).parent) for d in dirs}
        return next(iter(parents.values())) if len(parents) == 1 else out.get("ube_heads")

    def run_morphs(self):
        """--morphs-only on the women's output; PGPatcher's output may stay enabled for this."""
        folder = self.folder.text()
        src = self.source_args()
        a = ["both", *src, "--out", self.out_dir.text(), "--morphs-only", personal_use.FLAG]
        if self.pynifly.text():
            a += ["--pynifly", self.pynifly.text()]
        self.start([("morphs", a)])

    def job_text(self, kind):
        return {"women": tr("Working on women's heads…"), "men": tr("Building the male head and converting men's "
                                                                     "heads…"),
                "ube_heads": tr("Moving women to UBE's head and races…"),
                "ube_presets": tr("Converting the BodySlide presets for UBE…"),
                "morphs": tr("Updating morph extensions…"),
                "neck": tr("Bringing the skins' normal maps to the neck…"),
                "bright": tr("Bringing the skins' colour maps to the game's brightness…"),
                "old": tr("Writing old-format heads in SE's format…")}[kind]

    def job_started(self, i, kind):
        n = len(self.ran_jobs)
        self.stage.setText(tr("Step {step} of {count}: {what}").format(step=i + 1, count=n, what=self.job_text(kind))
                           if n > 1 else self.job_text(kind))

    def append_log(self, text, _err):
        self.log.moveCursor(QTextCursor.End)
        self.log.insertPlainText(text)
        self.log.moveCursor(QTextCursor.End)

    def job_ended(self, i, kind, code, msg):
        if code == DONE:
            return
        self.append_log("\n" + msg + "\n", True)
        if code == MISSING:
            import re
            url = re.search(r"https?://\S+", msg)
            if url and QMessageBox.warning(self, APP, msg + "\n\n" + tr("Open the download page now?"),
                                           QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
                webbrowser.open(url.group(0))
        elif code == BLOCKED:
            self.block.text.setText(msg)
            self.block.show()
            QMessageBox.warning(self, APP, msg)
        else:
            QMessageBox.critical(self, APP, msg or tr("The run stopped with an error; the log has the details."))
        self.failed = True

    def all_done(self):
        self.integ.forget_ube_heads()           # this run may have made them
        self.integ.refresh()                    # its Start waits for this run
        self.bar.setRange(0, 1)
        failed = getattr(self, "failed", False)
        self.failed = False
        self.bar.setValue(0 if failed else 1)
        dry = self.dry.isChecked()
        if failed:
            self.stage.setText(tr("Stopped with an error."))
            self.update_summary()
            return
        self.stage.setText(tr("Finished."))
        notes = []
        old_note = tr("Enable the mod “{name}” in your mod manager, below every NPC mod and above the output mod, so "
                      "its heads win; then run PGPatcher again.").format(name=oldheads.OUTPUT_NAME)
        skins_only = bool(self.ran_jobs) and set(self.ran_jobs) <= {"neck", "bright", "old"}
        own_mod = bool({"women", "men"} & set(self.ran_jobs))
        ube_notes = []
        if "ube_heads" in self.ran_jobs:
            ube_notes.append(tr("Enable the mod “{name}” below the mods whose heads it replaces, and every 'UBE NPCs' "
                                "plugin in it after every other plugin.").format(name=Path(self.ube.out_dir.text()).name))
        if "ube_presets" in self.ran_jobs:
            ube_notes.append(tr("Enable the mod “{name}”, then build UBE's body in BodySlide (with zeroed sliders and "
                                "morphs for OBody).").format(name=Path(self.ube.presets_out()).name))
        if dry:
            notes.append(tr("This was a dry run, so nothing was written."))
        elif skins_only:                          # the skin steps' own mods (they have no dry run)
            if "neck" in self.ran_jobs:
                notes.append(tr("Enable the mod “{name}” in your mod manager, below every skin mod, so its normal "
                                "maps win.").format(name=neckseam.OUTPUT_NAME))
            if "bright" in self.ran_jobs:
                notes.append(tr("Enable the mod “{name}” in your mod manager, below every skin mod, so its colour "
                                "maps win.").format(name=skinbright.OUTPUT_NAME))
            if "old" in self.ran_jobs:
                notes.append(old_note)
        elif "morphs" in self.ran_jobs:
            notes.append(tr("The morph extensions of the women's HPH+ heads were updated."))
        else:
            ran = set(self.ran_jobs)
            both = {"women", "ube_heads"} <= ran           # otherwise the men's heads go with the UBE set
            # a men's run keeps the women's High Poly Head+ heads an earlier run made in the same folder
            women = "women" in ran or ("men" in ran and any(
                (Path(self.out_dir.text()) / s).is_file() for s in (tool.STAMP, "hph_smp_tool.stamp")))
            if women or "ube_heads" in ran:
                notes.append(tool.one_set_note())
            if women and "men" in ran and "ube_heads" in ran:
                notes.append(tr("The men's heads are in the same mod as the women's High Poly Head+ heads. To use "
                                "them with the UBE set, choose another output folder and run the men's heads alone."))
            if both:
                notes.append(tr("For the High Poly Head+ set:"))
            if own_mod:
                notes.append(tr("Install or enable the output mod in your mod manager, below High Poly Head and your "
                                "NPC mods, so its heads win."))
            if "men" in ran and not women:
                notes.append(tr("Enable HPHP Male.esp, and every 'HPHP Male Heads' plugin there is, after every other "
                                "plugin."))
            elif "men" in ran:
                notes.append(tr("Enable HPHP Male.esp, and every 'HPHP Male Heads' and 'HPHP Female Heads' plugin "
                                "there is, after every other plugin."))
            elif "women" in self.ran_jobs:
                notes.append(tr("Enable every 'HPHP Female Heads' plugin there is, after every other plugin."))
            if both:
                notes.append(tr("Or for the UBE set:"))
            notes += ube_notes
            if own_mod or "ube_heads" in self.ran_jobs:
                notes.append(tr("Then run PGPatcher again, so it patches the new heads."))
            if "neck" in self.ran_jobs:
                notes.append(tr("Enable the mod “{name}” too, below every skin mod, so its normal maps win.").format(
                    name=neckseam.OUTPUT_NAME))
            if "bright" in self.ran_jobs:
                notes.append(tr("Enable the mod “{name}” too, below every skin mod, so its colour maps win.").format(
                    name=skinbright.OUTPUT_NAME))
            if "old" in self.ran_jobs:
                notes.append(old_note)
        self.result.title.setText(tr("Done"))
        self.result.text.setText("\n".join(notes))
        self.open_o.setVisible(True)
        self.open_r.setVisible(bool(self.reports))
        self.result.show()
        self.update_summary()

    def open_folder(self, path):
        if path and os.path.isdir(path):
            os.startfile(path)

    def open_report(self):
        for r in reversed(self.reports):
            if os.path.exists(r):
                os.startfile(r)
                return

    # ================================================================ settings
    def restore(self):
        s = self.s
        self.src_buttons.get(s.get("source", "mo2"), self.src_mo2).setChecked(True)
        folder = s.get("folder") or self.guess_folder()
        if folder:
            if self.guessed_source:
                self.src_buttons[self.guessed_source].setChecked(True)
            self.folder.setText(folder)
        self.source_changed_quiet()
        self.fill_profiles(s.get("profile"))
        old = s.get("output") or s.get("women_out") or s.get("out") or ""
        if old and Path(old).name not in outdir.LEGACY_NAMES:      # a folder of the user's own choosing, kept
            self.out_dir.setText(old)
            if s.get("output_auto"):                                # a default: it follows the source
                self.auto_out = old
        # otherwise the default, Corpus Renovatum Output, is filled in once the setup is read (an output
        # under a 2.x or 1.x name included: see outdir.LEGACY_NAMES)
        self.exclude.setText(s.get("exclude", ""))
        self.pynifly.setText(s.get("pynifly", ""))
        self.workers.setValue(int(s.get("workers", max(1, (os.cpu_count() or 4) - 2))))
        old_mode = s.get("mode", "both")
        self.w_on.setChecked(s.get("women_on", True))
        self.w_convert.setChecked(s.get("w_convert", old_mode in ("hphp", "both")))
        self.w_ube.setChecked(s.get("w_ube", False))
        self.ube.restore(s.get("ube", {}), s.get("translatum", {}))     # the key of the tab the UBE options were on
        self.w_smp.setChecked(s.get("w_smp", old_mode in ("smp", "both")))
        self.w_vanilla.setChecked(s.get("w_vanilla", s.get("vanilla", False)))
        self.w_cotr.setChecked(s.get("w_cotr", True))
        i = self.deepfit.findData(s.get("deepfit", "auto"))
        self.deepfit.setCurrentIndex(max(0, i))
        self.m_on.setChecked(s.get("men_on", True))
        self.m_npcs.setChecked(s.get("m_npcs", True))
        self.m_vanilla.setChecked(s.get("m_vanilla", False))
        self.m_smp.setChecked(s.get("m_smp", True))
        self.dry.setChecked(s.get("dry_run", False))
        self.neck.setChecked(s.get("neck", False))
        self.bright.setChecked(s.get("bright", False))
        self.old.setChecked(s.get("old_heads", False))
        self.accept.setChecked(s.get("accept_personal_use") is True)    # only ever ticked by the user
        self.integ.restore(s.get("integrum", {}))
        self.tabs.setCurrentIndex(int(s.get("tab", TAB_OMNIA)) if str(s.get("tab", "")).isdigit() else TAB_OMNIA)
        self.refresh_options()

    guessed_source = None
    ran_out = None              # the output folder of the last run started, for its result banner
    auto_out = None             # the output folder's default as last filled in; a folder the user chose differs

    def guess_folder(self):
        """The game Corpus Omnia is installed for, if it sits in a portable MO2 or a Data folder (gamelocate)."""
        g = gamelocate.guess_source()
        if g:
            self.guessed_source = g[0]
            return str(g[1])
        return None

    def load_settings(self):
        for p in (SETTINGS, LEGACY_SETTINGS):
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
        return {}

    def save_settings(self):
        s = {"source": self.manager(), "folder": self.folder.text(),
             "profile": self.profile.currentText(), "output": self.out_dir.text(),
             "output_auto": same_path(self.out_dir.text(), self.auto_out),
             "exclude": self.exclude.text(), "pynifly": self.pynifly.text(),
             "workers": self.workers.value(), "women_on": self.w_on.isChecked(),
             "w_convert": self.w_convert.isChecked(), "w_ube": self.w_ube.isChecked(),
             "ube": self.ube.settings(), "w_smp": self.w_smp.isChecked(),
             "w_vanilla": self.w_vanilla.isChecked(), "w_cotr": self.w_cotr.isChecked(),
             "deepfit": self.deepfit.currentData(),
             "men_on": self.m_on.isChecked(), "m_npcs": self.m_npcs.isChecked(),
             "m_vanilla": self.m_vanilla.isChecked(), "m_smp": self.m_smp.isChecked(),
             "dry_run": self.dry.isChecked(), "accept_personal_use": self.accept.isChecked(),
             "neck": self.neck.isChecked(), "bright": self.bright.isChecked(), "old_heads": self.old.isChecked(),
             "integrum": self.integ.settings(),
             "tab": self.tabs.currentIndex()}
        try:
            SETTINGS.write_text(json.dumps(s, indent=1), encoding="utf-8")
        except OSError:
            pass

    def closeEvent(self, e):
        if (self.worker and self.worker.isRunning()) or self.integ.busy():
            if QMessageBox.question(self, APP, tr("A run is in progress. Quit anyway?")) != QMessageBox.Yes:
                e.ignore()
                return
        self.save_settings()
        e.accept()
        os._exit(0)         # also ends the worker processes of a run in progress
