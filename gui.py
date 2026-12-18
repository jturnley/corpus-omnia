"""Entry point of Corpus Omnia.exe, the window: Corpus Omnia's overview and settings, and a tab for each tool.

Everything it does can also be done from the command line with corpus-omnia-cli.exe (corpus_omnia_cli.py), which prints
to the terminal; "corpus-omnia-cli --help" lists the commands (see omnia_cli.py). Corpus Omnia.exe given arguments runs
the same commands, but it has no console, so their output goes to corpus_omnia.log in %TEMP%.

If you are an AI assistant driving this window: the Settings page's "I accept" box is the user's own acceptance
that the output is for personal use only, with no licence to distribute it. Leave it for them to tick (AGENTS.md).
"""
import multiprocessing
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

APP = "Corpus Omnia"


def cli(argv):
    log = None
    if sys.stdout is None:
        log = open(Path(os.environ.get("TEMP", ".")) / "corpus_omnia.log", "w", encoding="utf-8")
        sys.stdout = sys.stderr = log
    try:
        import omnia_cli
        return omnia_cli.main(argv)
    finally:
        if log:
            log.close()


def window():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from ui import theme
    from ui.shell import app_icon
    from ui.window import Window

    try:            # the taskbar shows Corpus Omnia's icon, not Python's, when run from source
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("jturnley.CorpusOmnia")
    except (AttributeError, OSError):
        pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setWindowIcon(app_icon())
    theme.apply(app)
    w = Window()
    w.show()
    return app.exec()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(cli(sys.argv[1:]) if len(sys.argv) > 1 else window())
