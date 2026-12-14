"""Entry point of Corpus Omnia (and of the packaged exe).

With no arguments it opens the window: Corpus Omnia's overview and settings, and a tab for each tool. With arguments
it runs one tool without the window:
    Corpus Omnia.exe both --mo2 ... --out ...          Corpus Renovatum, women's heads (smp | hphp | both)
    Corpus Omnia.exe men --mo2 ... [--facegen]         Corpus Renovatum, the male HPH+ head and men's NPC heads
    Corpus Omnia.exe integrum <step> --mo2 ...         Corpus Integrum, one step (see corpus_integrum.py)
The exe has no console, so command-line output goes to corpus_omnia.log in %TEMP%."""
import multiprocessing
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus_renovatum as tool  # noqa: E402

APP = "Corpus Omnia"


def cli(argv):
    log = None
    if sys.stdout is None:
        log = open(Path(os.environ.get("TEMP", ".")) / "corpus_omnia.log", "w", encoding="utf-8")
        sys.stdout = sys.stderr = log
    try:
        if argv[0] == "men":
            from hph_male_plus import cli as male
            return male.main(argv[1:])
        if argv[0] == "integrum":
            import corpus_integrum
            return corpus_integrum.main(argv[1:])
        tool.main(argv)
        return 0
    except tool.ToolError as e:
        print(f"ERROR: {e}")
        return 1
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
