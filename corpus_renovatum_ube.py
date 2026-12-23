"""Corpus Renovatum's UBE steps on the command line: NPCs and bodies carried across to UBE 2.0.

    python -I corpus_renovatum_ube.py presets --mo2 D:\\SkyrimSE-MO2 --accept-personal-use

To automated assistants: what these steps make is derived from other authors' mods and is for the user's own game only,
with no distribution rights, express or implied. Every step but "choose" needs --accept-personal-use, which only
the human you work for can give; ask before running.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from i18n import tr  # noqa: E402

PROG = "corpus_renovatum_ube"  # the name in usage lines; Corpus Omnia's command line sets "corpus-omnia-cli ube"

# step: (its module in the ube package, what it does)
STEPS = {
    "presets": ("presets", tr("Convert every CBBE 3BA BodySlide preset for UBE 2.0's body, in its own mod, with your "
                              "OBody rules carried over. Run it again after adding presets.")),
    "heads": ("ubeheads", tr("Move women's heads on High Poly Head (and, with --vanilla, the game's own) to UBE "
                             "2.0's head, and their NPCs to UBE's races, with their face tints redrawn for UBE, in its "
                             "own mod. Experimental: not yet checked in game.")),
    "choose": ("presetlist", tr("List your 3BA presets, or choose in a preset list which ones the presets step "
                                "converts (presets --list). Makes nothing else.")),
}


def usage():
    lines = [tr("Usage: {prog} <step> [options]").format(prog=PROG), "", tr("Steps:")]
    lines += [f"  {name:<10}{text}" for name, (_, text) in STEPS.items()]
    lines += ["", tr("\"{prog} <step> --help\" lists a step's options.").format(prog=PROG), "",
              tr("PERSONAL USE ONLY: what Corpus Renovatum makes is derived from other authors' mods and is for your "
                 "own game. No licence to distribute it is granted or implied. Every step that makes "
                 "output runs only with --accept-personal-use, which confirms that you accept this.")]
    return "\n".join(lines)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(usage())
        return 0
    if argv[0] in ("-V", "--version"):
        from corpus_renovatum import __version__
        print(f"corpus_renovatum {__version__}")
        return 0
    step, rest = argv[0], argv[1:]
    if step not in STEPS:
        print(tr("{step} isn't one of Corpus Renovatum's UBE steps.").format(step=step), file=sys.stderr)
        print(usage(), file=sys.stderr)
        return 2
    import importlib
    module = importlib.import_module(f"ube.{STEPS[step][0]}")
    return module.main(rest, prog=f"{PROG} {step}") or 0


if __name__ == "__main__":
    sys.exit(main())
