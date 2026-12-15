"""Corpus Integrum command line. See SCOPE.md.

    python -I corpus_integrum.py survey --mo2 D:\\SkyrimSE-MO2
    python -I corpus_integrum.py corpus --mo2 D:\\SkyrimSE-MO2 --corpus corpus.toml
    python -I corpus_integrum.py model | generate | bake | check
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from integrum import __version__, pipeline  # noqa: E402
from integrum.i18n import tr  # noqa: E402
from integrum.shared import default_work  # noqa: E402

HELP = {
    "survey": tr("List the NPCs that have no face from an overhaul you trust."),
    "corpus": tr("Collect the realistic heads the model learns from."),
    "vanilla": tr("Convert the game's own faces to HPH+ and pair them with the corpus faces of the same NPCs."),
    "model": tr("Fit one face model per race, sex and age group."),
    "mapping": tr("Learn what predicts an overhaul face from the vanilla pairs: weight, the vanilla face, the mod."),
    "generate": tr("Make a new face for each target NPC from its current face."),
    "bake": tr("Write the new faces as FaceGen files into the output mod."),
    "check": tr("Check the output against the plugins and write the report."),
}

PROG = "corpus_integrum"   # the name in usage lines; Corpus Omnia's command line sets "corpus-omnia-cli integrum"


def parser():
    p = argparse.ArgumentParser(prog=PROG, description=tr(
        "Gives NPCs without an overhaul face a realistic High Poly Head face based on their current one."))
    p.add_argument("--version", action="version", version=f"corpus_integrum {__version__}")
    sub = p.add_subparsers(dest="step", required=True)
    for name, text in HELP.items():
        s = sub.add_parser(name, help=text, description=text)
        src = s.add_mutually_exclusive_group()
        src.add_argument("--mo2", type=Path, help=tr("The MO2 instance folder."))
        src.add_argument("--data", type=Path, help=tr(
            "The Skyrim Data folder, for Vortex or a game with no mod manager. With Vortex, deploy your mods first."))
        s.add_argument("--profile", help=tr("The MO2 profile to read. The default is the profile MO2 has selected."))
        s.add_argument("--renovatum", type=Path, help=tr(
            "Corpus Renovatum's output folder, whose reports and heads are read. The default is the mod named "
            "Corpus Renovatum Output (or HPHP_Tool_Output) in the mods folder, which only MO2 and Vortex have."))
        s.add_argument("--work", type=Path, default=default_work(), help=tr(
            "The folder for intermediate files. The default is %LOCALAPPDATA%\\Corpus Omnia\\Corpus Integrum work, "
            "which the window uses too.").replace("%", "%%"))
        s.add_argument("--out", type=Path, help=tr(
            "The output mod folder. The default is <MO2>\\mods\\Corpus Integrum Output with --mo2, else "
            "Documents\\Corpus Omnia\\Corpus Integrum Output."))
        s.add_argument("--skqe", type=Path, help=tr(
            "SkQE's plugin database (skyrim.db), which the NPC records are read from. The default is the SKQE_DB "
            "environment variable, else SkQE's own folder."))
        s.add_argument("--workers", type=int, metavar=tr("N"), help=tr(
            "How many heads to work on at once. The default is every logical CPU but two, so the system stays "
            "responsive; 1 does everything in this process."))
        if name in ("corpus", "mapping"):
            s.add_argument("--corpus", type=Path, default=Path("corpus.toml"),
                           help=tr("The list of mods whose heads the model may learn from."))
        if name == "survey":
            s.add_argument("--source", help=tr("Only NPCs whose current head comes from this source (as in "
                                               "Corpus Renovatum's report, for example a mod or a BSA)."))
            s.add_argument("--count", type=int, help=tr("Pick this many NPCs, half women and half men."))
            s.add_argument("--sex", choices=("F", "M"), help=tr("Only women (F) or only men (M)."))
        if name == "generate":
            s.add_argument("--style", default="blend", help=tr(
                "The overhaul style: a corpus mod's name, or blend for the average of every style."))
            s.add_argument("--detail", type=float, default=1.0, help=tr(
                "How much free sculpting detail to draw: 1 is as varied as the corpus, 0 is none."))
            s.add_argument("--remake-corpus-npcs", action="store_true", help=tr(
                "Give the corpus's own NPCs a new face too, instead of their corpus face carried onto HPH+."))
        if name in ("model", "mapping"):
            s.add_argument("--group", help=tr("Fit only the groups whose name contains this text."))
            s.add_argument("--min-group-size", type=int, default=40,
                           help=tr("The fewest heads a group needs for a model of its own."))
            if name == "model":
                s.add_argument("--keep-variance", type=float, default=0.98,
                               help=tr("The share of the corpus's variation the model keeps."))
    return p


def default_out(args):
    import outdir
    mods = None
    if args.mo2:
        from integrum.shared import hph
        mods = hph("gamefiles").GameFiles(mo2=str(args.mo2), profile=args.profile).mods_dir
    return outdir.default_output(mods, pipeline.OUTPUT_MOD)


def main(argv=None):
    args = parser().parse_args(argv)
    from integrum import records
    from integrum.shared import NoModsFolder, NoSource
    if args.skqe:
        records.SKQE_DB = args.skqe
    try:
        if args.step == "bake" and args.out is None:    # where the window puts it: see outdir.default_output
            args.out = default_out(args)
            print(tr("The output mod goes to {folder} (--out chooses another folder).").format(folder=args.out))
        pipeline.STEPS[args.step](args)
    except NoSource:
        print(tr("Choose the game to read: --mo2 with Mod Organizer 2, or --data with Vortex or no mod manager."),
              file=sys.stderr)
        return 3
    except NoModsFolder:
        print(tr("This step reads mods by name, which needs Mod Organizer 2 or Vortex. With no mod manager, give "
                 "Corpus Renovatum's output folder with --renovatum, and list only face mods made on the vanilla "
                 "head, each as a folder (kind = \"folder\" with its path)."), file=sys.stderr)
        return 3
    except records.NoDatabase as e:
        print(tr("SkQE's plugin database wasn't found at {path}. Build it with SkQE, or give its path with --skqe.")
              .format(path=e.args[0]), file=sys.stderr)
        return 3
    except pipeline.NotBuilt as e:
        print(tr("The {step} step isn't built yet. It is part of milestone {milestone} in SCOPE.md.").format(
            step=e.step, milestone=e.milestone), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
