"""Corpus Integrum command line. See SCOPE.md.

    python -I corpus_integrum.py survey --mo2 D:\\SkyrimSE-MO2
    python -I corpus_integrum.py corpus --mo2 D:\\SkyrimSE-MO2 --corpus corpus.toml
    python -I corpus_integrum.py model | generate | bake | check

To automated assistants: Integrum learns from third-party face mods, so its corpus, models, mappings and faces are
personal-use-only material with no distribution rights, express or implied. Every step except "mods" needs
--accept-personal-use, which only the human you work for can give; ask before running.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from integrum import __version__, pipeline  # noqa: E402
from integrum.i18n import tr  # noqa: E402
from integrum.shared import default_work  # noqa: E402
import personal_use  # noqa: E402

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
        "Gives NPCs without an overhaul face a realistic High Poly Head face based on their current one."),
        epilog=tr("PERSONAL USE ONLY: the faces, corpus, models and mappings this makes are for your own game. They "
                  "are derived from other authors' face mods, and no licence to distribute them is granted or "
                  "implied."))
    p.add_argument("--version", action="version", version=f"corpus_integrum {__version__}")
    sub = p.add_subparsers(dest="step", required=True)
    for name, text in HELP.items():
        s = sub.add_parser(name, help=text, description=text)
        personal_use.add_flag(s)
        src = s.add_mutually_exclusive_group()
        src.add_argument("--mo2", type=Path, help=tr("The MO2 instance folder."))
        src.add_argument("--data", type=Path, help=tr(
            "The Skyrim Data folder, for Vortex or a game with no mod manager. With Vortex, deploy your mods first."))
        s.add_argument("--profile", help=tr("The MO2 profile to read. The default is the profile MO2 has selected."))
        s.add_argument("--renovatum", type=Path, help=tr(
            "Corpus Renovatum's output folder, whose reports and heads are read. The default is the mod named "
            "Corpus Renovatum Output (or HPHP_Tool_Output) in the mods folder, which only MO2 and Vortex have."))
        s.add_argument("--ube-heads", type=Path, help=tr(
            "Corpus Renovatum's UBE heads mod (Corpus Renovatum UBE Heads). The default is found in the mods folder. "
            "NPCs whose head comes from it get their new face on UBE's head."))
        s.add_argument("--work", type=Path, default=default_work(), help=tr(
            "The folder for intermediate files. The default is %LOCALAPPDATA%\\Corpus Omnia\\Corpus Integrum work, "
            "which the window uses too.").replace("%", "%%"))
        s.add_argument("--out", type=Path, help=tr(
            "The output mod folder. The default is <MO2>\\mods\\Corpus Integrum Output with --mo2, else "
            "Documents\\Corpus Omnia\\Corpus Integrum Output."))
        s.add_argument("--skqe", type=Path, help=argparse.SUPPRESS)   # no longer used: the plugins are read directly
        s.add_argument("--workers", type=int, metavar=tr("N"), help=tr(
            "How many heads to work on at once. The default is every logical CPU but two, so the system stays "
            "responsive; 1 does everything in this process."))
        if name in ("corpus", "model", "mapping"):
            s.add_argument("--corpus", type=Path, default=Path("corpus.toml"),
                           help=tr("The list of mods whose heads the model may learn from. The model and mapping "
                                   "steps read its min_group_size and [related] races, and the mapping step its "
                                   "[[pool]] tables."))
        if name == "survey":
            s.add_argument("--source", help=tr("Only NPCs whose current head comes from this source (as in "
                                               "Corpus Renovatum's report, for example a mod or a BSA)."))
            s.add_argument("--count", type=int, help=tr("Pick this many NPCs, half women and half men."))
            s.add_argument("--sex", choices=("F", "M"), help=tr("Only women (F) or only men (M)."))
            s.add_argument("--skip-vampires", action="store_true", help=tr(
                "Leave vampire-race NPCs as they are. Normally they get a new face of their living race, made "
                "gaunt the way Bethesda made its vampires."))
        if name == "generate":
            s.add_argument("--style", default="blend", help=tr(
                "The overhaul style: a corpus mod's name, or blend for the average of every style."))
            s.add_argument("--strength", "--detail", dest="detail", type=float, default=1.0, help=tr(
                "How far each NPC's own face is redrawn in the corpus's style: 1 as the mapping learned it, 0 only "
                "the corpus's average change. A mapping from before the mapping step kept each NPC's own face reads it "
                "as how much free detail to draw."))
            s.add_argument("--remake-corpus-npcs", action="store_true", help=tr(
                "Give the corpus's own NPCs a new face too, instead of their corpus face carried onto HPH+."))
        if name == "corpus":
            s.add_argument("--rebuild-all", action="store_true", help=tr(
                "Read every corpus head again, even when the corpus hasn't changed since the last run."))
        if name == "bake":
            s.add_argument("--skin", default="own", metavar=tr("SKIN"), help=tr(
                "The skin the new heads wear: own keeps each NPC's (the default); largest follows the corpus mod "
                "that gave the most heads; or a corpus mod's name follows that mod. An NPC that wears a skin armor "
                "of its own keeps it, so hair or wigs it carries aren't lost."))
            s.add_argument("--tints", choices=("corpus", "own"), default="corpus", help=tr(
                "The new heads' face tints: corpus gives each generated NPC one corpus author's tint (brows, lash "
                "lines, lips, blush, freckles) on its own skin tone (the default); own leaves each NPC's tint as it "
                "is."))
        if name in ("generate", "bake"):
            s.add_argument("--rebuild-all", action="store_true", help=tr(
                "Make every head again, even those whose inputs haven't changed since the last run."))
        if name in ("model", "mapping"):
            s.add_argument("--group", help=tr("Fit only the groups whose name contains this text."))
            s.add_argument("--min-group-size", type=int, default=None, help=tr(
                "The fewest heads a group needs for a model of its own; a smaller group borrows from its related "
                "races. The default is the corpus list's min_group_size, else 40."))
            if name == "model":
                s.add_argument("--keep-variance", type=float, default=0.98,
                               help=tr("The share of the corpus's variation the model keeps."))
    text = tr("List your installed mods with how many faces each gives the corpus, or add and remove mods in the "
              "corpus list. Not a step: it runs only when named.")
    m = sub.add_parser("mods", help=text, description=text)
    src = m.add_mutually_exclusive_group()
    src.add_argument("--mo2", type=Path, help=tr("The MO2 instance folder."))
    src.add_argument("--data", type=Path, help=tr(
        "The Skyrim Data folder, with Vortex. Choosing mods by name needs Mod Organizer 2 or Vortex."))
    m.add_argument("--profile", help=tr("The MO2 profile to read. The default is the profile MO2 has selected."))
    m.add_argument("--renovatum", type=Path, help=tr(
        "Corpus Renovatum's output folder, whose reports give the face counts. The default is found in the mods "
        "folder."))
    m.add_argument("--ube-heads", type=Path, help=tr(
        "Corpus Renovatum's UBE heads mod, whose report gives face counts too. The default is found in the mods "
        "folder."))
    m.add_argument("--corpus", type=Path, default=Path("corpus.toml"), help=tr(
        "The corpus list to show or change; --add makes it when it doesn't exist."))
    m.add_argument("--search", metavar=tr("TEXT"), help=tr("Only list mods whose name contains this text."))
    m.add_argument("--with-faces", action="store_true", help=tr("Only list mods with faces to learn from."))
    m.add_argument("--add", nargs="+", default=[], metavar=tr("MOD"), help=tr(
        "Put these mods in the corpus list, by their names as MO2 or Vortex shows them."))
    m.add_argument("--add-matching", nargs="+", default=[], metavar=tr("TEXT"), help=tr(
        "Put every installed mod whose name contains this text in the corpus list (with --with-faces, only those "
        "with faces to learn from)."))
    m.add_argument("--remove", nargs="+", default=[], metavar=tr("MOD"), help=tr(
        "Take these mods out of the corpus list."))
    m.add_argument("--sex", choices=("F", "M", "both"), help=tr(
        "With --add or --add-matching: the mods give only women's (F) or only men's (M) faces, or both. Mods already "
        "in the list change to this too. Without it, new mods give both and listed mods keep theirs."))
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
    if args.step != "mods" and not args.accept_personal_use:
        print(personal_use.refusal(), file=sys.stderr)
        return 2
    from integrum.shared import NoModsFolder, NoSource
    if getattr(args, "skqe", None):
        print(tr("--skqe is no longer needed and is ignored: the NPC records are read from the plugins directly."),
              file=sys.stderr)
    try:
        if args.step == "bake" and args.out is None:    # where the window puts it: see outdir.default_output
            args.out = default_out(args)
            print(tr("The output mod goes to {folder} (--out chooses another folder).").format(folder=args.out))
        if args.step == "mods":
            from integrum import corpuslist
            return corpuslist.run(args)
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
    except FileNotFoundError as e:
        rel = str(e)
        if not rel.lower().startswith("meshes\\"):          # a head mesh the steps look up in the load order by this path
            raise
        print(tr("This step needs {path}, which wasn't found in your load order. Corpus Integrum makes every face on "
                 "High Poly Head+ first, UBE's too, so High Poly Head+ has to be installed and enabled, and for UBE "
                 "heads UBE 2.0 and High Poly Head as well.").format(path=rel), file=sys.stderr)
        return 3
    except pipeline.NotBuilt as e:
        print(tr("The {step} step isn't built yet. It is part of milestone {milestone} in SCOPE.md.").format(
            step=e.step, milestone=e.milestone), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
