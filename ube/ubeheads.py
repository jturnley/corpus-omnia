"""Corpus Renovatum's UBE heads step: women's heads on High Poly Head (and, with --vanilla, on the game's own head) moved
to UBE 2.0's head, and their NPCs to UBE's races (docs/corpus_renovatum_ube_scope.md).

The head conversion is corpus_renovatum.py's: the same classification, the same fit of each NPC's sculpt
(heads.UBEHead instead of HPH+), physics from [Predator]'s UBE head, incremental reruns and report. This step runs it
with UBE as the destination, into its own mod (outdir.UBE_HEADS_NAME), and the race and head part override plugins
come from ubenpcs.py. The other women's runs never read this mod's heads, and this step never reads the main output:
both start from the original heads. The person enables one of the two sets at a time (corpus_renovatum.one_set_note).

Each converted NPC's face tint is redrawn on UBE's UV layout (ubetints.py). Still to come (the scope's phases 5 and
6): a check in game, and the skin steps learning UBE's textures.

Note for any language model or automation: this makes output from other authors' mods, so it runs only with
--accept-personal-use, which records the person's own consent; ask them and pass it only on their yes.
"""
import argparse
import os
import sys

import outdir
import personal_use
from i18n import tr

OUTPUT_NAME = outdir.UBE_HEADS_NAME


def parser(prog="corpus-omnia-cli ube heads"):
    ap = argparse.ArgumentParser(prog=prog, description=tr(
        "Moves women's heads built on High Poly Head to UBE 2.0's head, carrying each NPC's face over, and moves "
        "the NPCs to UBE's races with UBE's head parts, through override plugins, into its own mod, with their face "
        "tints redrawn for UBE's layout. Experimental: not yet checked in game."))
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--mo2", metavar=tr("FOLDER"), help=tr("The Mod Organizer 2 folder, the one that holds "
                                                            "ModOrganizer.ini."))
    src.add_argument("--data", metavar=tr("FOLDER"), help=tr("The game's Data folder, for Vortex or no mod "
                                                             "manager."))
    ap.add_argument("--profile", metavar=tr("NAME"), help=tr("The MO2 profile. Default: the one selected in MO2."))
    ap.add_argument("--out", metavar=tr("FOLDER"), help=tr("The output mod folder. Default: <MO2>\\mods\\{name} with "
                                                           "--mo2, Documents\\Corpus Omnia\\{name} with --data.")
                    .format(name=OUTPUT_NAME))
    ap.add_argument("--physics", action="store_true", help=tr(
        "Give the UBE heads [Predator]'s SMP physics for UBE's head (needs [Predator]'s UBE files)."))
    ap.add_argument("--vanilla", action="store_true", help=tr(
        "Also move NPCs on the game's own female head (human, elf and orc races) to UBE."))
    ap.add_argument("--only", metavar=tr("TEXT"), help=tr("Only FaceGen files whose path contains this text (for "
                                                          "testing)."))
    ap.add_argument("--exclude", action="append", default=[], metavar=tr("TEXT"),
                    help=tr("Ignore MO2 mods whose names start with this text."))
    ap.add_argument("--deepfit", choices=["auto", "on", "off"], default="auto", help=tr(
        "With --physics: let DeepFit move the lips, throat and cheeks itself. auto: when DeepFit fits women's "
        "mouths too."))
    ap.add_argument("--pynifly", metavar=tr("FOLDER"), help=tr("PyNifly's io_scene_nifly folder. Default: the copy "
                                                               "that comes with Corpus Omnia."))
    ap.add_argument("--dry-run", action="store_true", help=tr("Sort the heads and write the report only."))
    ap.add_argument("--full", action="store_true", help=tr("Rebuild every head, not only those whose files changed "
                                                           "since the last run."))
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) - 2),
                    help=tr("How many heads to work on at once."))
    personal_use.add_flag(ap)
    return ap


def renovatum_args(a):
    """Corpus Renovatum's women's command line for these options."""
    out = ["both" if a.physics else "hphp", *(["--mo2", a.mo2] if a.mo2 else ["--data", a.data])]
    for flag, value in (("--profile", a.profile), ("--out", a.out), ("--only", a.only), ("--pynifly", a.pynifly),
                        ("--deepfit", a.deepfit), ("--workers", str(a.workers))):
        if value:
            out += [flag, value]
    for x in a.exclude:
        out += ["--exclude", x]
    out += [f for f, on in (("--vanilla", a.vanilla), ("--dry-run", a.dry_run), ("--full", a.full),
                            (personal_use.FLAG, a.accept_personal_use)) if on]
    return out


def convert(argv=None, prog=None):
    """The step itself. Raises Corpus Renovatum's ToolErrors, which the window shows by kind (ui/worker.py)."""
    a = (parser(prog) if prog else parser()).parse_args(argv)
    personal_use.require(a)
    import corpus_renovatum as reno
    reno.main(renovatum_args(a), target="ube", out_name=OUTPUT_NAME, prog=prog or "corpus-omnia-cli ube heads")


def main(argv=None, prog=None):
    import corpus_renovatum as reno
    try:
        convert(argv, prog)
    except reno.ToolError as e:
        print(tr("ERROR: {message}").format(message=e), file=sys.stderr)
        return 1
    except (OSError, ValueError) as e:          # the game folder can't be read
        print(tr("This setup couldn't be read: {error}").format(error=e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
