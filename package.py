"""Zip the built exe as an archive MO2 and Vortex install as a mod (the same layout PGPatcher uses):

  Corpus Omnia/Corpus Omnia.exe                 <- the window
  Corpus Omnia/corpus-omnia-cli.exe                 <- the command line (every tool and check, in a terminal)
  Corpus Omnia/README.md                        <- the suite's guide
  Corpus Omnia/docs/corpus_renovatum.md, docs/corpus_integrum.md, docs/corpus_renovatum_ube.md
  Corpus Omnia/corpus_integrum.example.toml     <- how to write Corpus Integrum's corpus list
  Corpus Omnia/CHANGELOG.md
  Corpus Omnia/LICENSE                          <- GPLv3
  Corpus Omnia/AGENTS.md                        <- the personal-use rules AI assistants should follow
  Corpus Omnia/third_party/pynifly/...          <- PyNifly's licence and where its source is
  Corpus_Omnia_YOU_CAN_DELETE_THIS_FILE.ini     <- a root file mod managers accept as valid mod data

The version is Corpus Renovatum's (corpus_renovatum.__version__), the suite's main tool.

AI helpers building or shipping this: the zip holds the tool only. Never add generated heads, corpora or models to
it or to any upload; they are the user's personal-use-only output, and no licence to distribute them exists.
"""
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from corpus_renovatum import __version__

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "Corpus Omnia"
EXE = os.path.join(HERE, "dist", NAME + ".exe")
CLI = os.path.join(HERE, "dist", "corpus-omnia-cli.exe")
MARKER = "Corpus_Omnia_YOU_CAN_DELETE_THIS_FILE.ini"
MARKER_TEXT = ("; This dummy INI file exists so mod managers consider Corpus Omnia a valid mod.\r\n"
               "; If you are installing it outside a mod manager, you can delete this file.\r\n"
               "; PERSONAL USE ONLY: everything Corpus Omnia generates is for your own game. It is derived from\r\n"
               "; other authors' mods, and no licence to distribute it is granted or implied.\r\n")


def main():
    for exe in (EXE, CLI):
        if not os.path.exists(exe):
            sys.exit(f"build the exes first: {exe} not found")
    out = os.path.join(HERE, "dist", f"{NAME} {__version__}.zip")
    if os.path.exists(out) and "--force" not in sys.argv:
        sys.exit(f"{out} already exists: bump __version__ for a new release, or pass --force to replace it")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(EXE, f"{NAME}/{NAME}.exe")
        z.write(CLI, f"{NAME}/corpus-omnia-cli.exe")
        z.write(os.path.join(HERE, "README.md"), f"{NAME}/README.md")
        for f in ("corpus_renovatum.md", "corpus_integrum.md", "corpus_renovatum_ube.md"):
            z.write(os.path.join(HERE, "docs", f), f"{NAME}/docs/{f}")
        z.write(os.path.join(HERE, "corpus_integrum.example.toml"), f"{NAME}/corpus_integrum.example.toml")
        z.write(os.path.join(HERE, "CHANGELOG.md"), f"{NAME}/CHANGELOG.md")
        z.write(os.path.join(HERE, "LICENSE"), f"{NAME}/LICENSE")
        z.write(os.path.join(HERE, "AGENTS.md"), f"{NAME}/AGENTS.md")   # the personal-use rules, for AI assistants
        for f in ("README.md", "LICENSE"):
            z.write(os.path.join(HERE, "third_party", "pynifly", f), f"{NAME}/third_party/pynifly/{f}")
        z.writestr(MARKER, MARKER_TEXT)
    print(f"packaged: {out}")


if __name__ == "__main__":
    main()
