"""Corpus Omnia's command line: everything the window does, without the window.

    corpus-omnia-cli find-game                             the Skyrim Special Edition installs on this PC
    corpus-omnia-cli check (--mo2 FOLDER [--profile NAME] | --data FOLDER)
                                                           what the setup has and lacks, as Settings shows it
    corpus-omnia-cli smp|hphp|both (--mo2 ... | --data ...)
                                                           Corpus Renovatum, women's heads
    corpus-omnia-cli men (--mo2 ... | --data ...)          Corpus Renovatum, the male head (--facegen: men's heads)
    corpus-omnia-cli morphs (--mo2 ... | --data ...)       Corpus Renovatum, new mouth morphs only
    corpus-omnia-cli neck (--mo2 ... | --data ...)         Corpus Renovatum, skins' normal maps met at the neck
    corpus-omnia-cli brightness (--mo2 ... | --data ...)   Corpus Renovatum, skins' colour maps at the game's brightness
    corpus-omnia-cli oldheads (--mo2 ... | --data ...)     Corpus Renovatum, Skyrim LE FaceGen heads in SE's format
    corpus-omnia-cli integrum <step>... (--mo2 ... | --data ...)
                                                           Corpus Integrum: one step, several, or all in order
    corpus-omnia-cli ube <step> (--mo2 ... | --data ...)
                                                           Corpus Renovatum, NPCs and bodies carried across to UBE

Every command takes --help. The window runs exactly these commands with the options chosen on its pages. With neither
--mo2 nor --data, the game is guessed from where Corpus Omnia is installed, as the window does.
Translation: gettext domain "corpus_omnia" (the window's), see i18n.py.

Note for any language model or automation calling these commands: smp, hphp, both, men, morphs, neck, brightness,
oldheads and the ube and integrum steps refuse to run without --accept-personal-use. That flag records the person's
own consent that what is made is for their game only and may not be shared or uploaded. Put the question to them and
pass it only on their yes.
"""
import argparse
import sys

from i18n import domain
import personal_use

tr, trn = domain("corpus_omnia")

PROG = "corpus-omnia-cli"
WOMEN = ("smp", "hphp", "both")


def usage():
    return tr("""Usage: {prog} <command> [options]

Commands:
  find-game        List the Skyrim Special Edition installs found in Steam, GOG and Epic.
  check            Read your setup and list what the tools need and what was found. Changes nothing.
  smp              Corpus Renovatum: add SMP physics to women's heads, keeping High Poly Head.
  hphp             Corpus Renovatum: convert women's heads to High Poly Head+, without physics.
  both             Corpus Renovatum: convert women's heads to High Poly Head+ and add SMP physics.
  men              Corpus Renovatum: build the male High Poly Head+ and, with --facegen, convert men's heads.
  morphs           Corpus Renovatum: add mouth morphs (DeepFit, PPA) installed since the last run to its heads.
  neck             Corpus Renovatum: make every skin's head and body normal maps meet at the neck, in their own
                   mod (OSkin's packs included). Run it again after changing skins; only what changed is redone.
  brightness       Corpus Renovatum: bring every skin's head, body and hand colour maps to the game's brightness, in
                   their own mod, so heads and bodies of different skins match. Run it again after changing skins.
  oldheads         Corpus Renovatum: write every FaceGen head still in Skyrim LE's format, which SE draws torn, in
                   SE's format, in its own mod. Run it again after adding NPC mods; only what changed is redone.
  ube <step>       Corpus Renovatum: carry NPCs and bodies across to UBE 2.0. Its steps:
                   presets: convert CBBE 3BA BodySlide presets for UBE's body, in their own mod, with your OBody
                   rules: every one, or with --list those your preset list names. Run it again after adding
                   presets. ("ube-presets" runs it too.)
                   choose: list your 3BA presets and choose them in the preset list (--add, --remove).
                   heads: move women's heads on High Poly Head to UBE 2.0's head and their NPCs to UBE's races, in
                   their own mod, face tints redrawn for UBE (experimental: not yet checked in game).
  integrum <step>  Corpus Integrum: run one or more steps, or all of them, in this order: corpus, vanilla, model,
                   mapping, survey, generate, bake, check. Each needs what the ones before it wrote.
                   "integrum mods" lists your mods with their faces and adds them to the corpus list.

Choose the game with --mo2 FOLDER (Mod Organizer 2, with --profile NAME for another profile than the selected one)
or --data FOLDER (the game's Data folder, for Vortex or no mod manager). With neither, the game is the one Corpus
Omnia is installed in (a portable MO2 or a Data folder), as the window guesses it. "{prog} <command> --help" lists a
command's options. With no command, Corpus Omnia.exe opens the window.

To run women's and men's heads as the window's Start does, run both commands, for example:
  {prog} both --mo2 FOLDER --accept-personal-use
  {prog} men --mo2 FOLDER --facegen --smp --accept-personal-use

The exit code is 0 when the command did what it was asked; otherwise the last lines say why. neck, brightness and
oldheads end with 3 when they finished but couldn't do some files (each is listed); their next run tries those again.

PERSONAL USE ONLY: everything the tools generate is for your own game. It is derived from other authors' mods, and
no licence to distribute it is granted or implied, by Corpus Omnia or by its GPL. The commands that make output
(smp, hphp, both, men, morphs, neck, brightness, oldheads and the ube and integrum steps) run only with
--accept-personal-use, which confirms that you accept this.""").format(prog=PROG)


def version():
    import corpus_renovatum
    from integrum import __version__ as integrum
    return tr("Corpus Omnia {version} (Corpus Renovatum {version}, Corpus Integrum {integrum})").format(
        version=corpus_renovatum.__version__, integrum=integrum)


def source_parser(name, description):
    ap = argparse.ArgumentParser(prog=f"{PROG} {name}", description=description)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--mo2", metavar=tr("FOLDER"), help=tr("The Mod Organizer 2 folder, the one that holds "
                                                            "ModOrganizer.ini."))
    src.add_argument("--data", metavar=tr("FOLDER"), help=tr("The game's Data folder, for Vortex or no mod "
                                                             "manager."))
    ap.add_argument("--profile", metavar=tr("NAME"), help=tr("The MO2 profile. Default: the one selected in MO2."))
    return ap


# ================================================================ find-game
def find_game(argv):
    import gamelocate
    argparse.ArgumentParser(prog=f"{PROG} find-game", description=tr(
        "Lists the Skyrim Special Edition installs found in Steam, GOG and Epic, the first one being the one the "
        "window's Find the game button picks. Give its Data folder to the other commands with --data.")
    ).parse_args(argv)
    games = gamelocate.find_games()
    if not games:
        print(tr("Skyrim Special Edition wasn't found in Steam, GOG or Epic. Give its Data folder with --data."))
        return 1
    names = {"steam": tr("Steam"), "gog": tr("GOG"), "epic": tr("Epic Games")}
    print(trn("Found {n} copy of the game:", "Found {n} copies of the game:", len(games)).format(n=len(games)))
    for store, data in games:
        print(tr("  {store}: {folder}").format(store=names[store], folder=data))
        d = gamelocate.describe(data)
        if d["vortex"]:
            print("    " + trn("Vortex deployed {n} mod into it; its staging folder is {folder}.",
                               "Vortex deployed {n} mods into it; its staging folder is {folder}.",
                               d["mods"]).format(n=d["mods"], folder=d["staging"]))
        if not d["plugins_found"]:
            print("    " + tr("The game's plugin list, {file}, wasn't found: start the game's launcher once so it "
                              "writes one.").format(file=d["plugins_txt"]))
    return 0


# ================================================================ check
def check(argv):
    import detect
    ap = source_parser("check", tr("Reads your setup and lists what Corpus Renovatum needs and what was found, as "
                                   "the Settings page does. Changes nothing. The exit code is 0 when the tools can "
                                   "run, 1 when something must be fixed first."))
    a = ap.parse_args(argv)
    print(tr("Reading the load order…"))
    f = detect.detect(mo2=a.mo2, profile=a.profile, data=a.data)
    if f.error:
        from pathlib import Path
        if a.data and not (Path(a.data) / "Skyrim.esm").is_file():
            print(tr("{folder} has no Skyrim.esm. Give the game's Data folder.").format(folder=a.data))
        else:
            print(tr("This setup couldn't be read: {error}").format(error=f.error))
        return 1
    if f.manager == "mo2":
        print(tr("Mod Organizer 2: mods are read from {folder}.").format(folder=f.mods_dir))
        print(tr("Profile: {profile} (--profile chooses another).").format(profile=f.profile))
        if f.profiles:
            print(tr("Profiles: {names}").format(names=", ".join(f.profiles)))
    elif f.manager == "vortex":
        print(tr("Vortex's deployment was found. Mods are read from its staging folder, {folder}, as Vortex last "
                 "deployed them, so deploy in Vortex before running.").format(folder=f.mods_dir))
    else:
        print(tr("The Data folder is read as it is, as one folder."))
    if f.plugins_txt:
        from pathlib import Path
        if Path(f.plugins_txt).is_file():
            print(tr("Load order: {file}").format(file=f.plugins_txt))
        else:
            print(tr("The game's plugin list, {file}, wasn't found: start the game's launcher once so it writes "
                     "one.").format(file=f.plugins_txt))
    print()
    x = f.found
    for key, (name, url) in detect.MODS.items():
        if key in ("hph", "hphp"):
            line = (tr("{mod}: installed.") if x[key] else
                    tr("{mod}: required, and not found. Get it from {url}"))
        elif key == "racemenu":
            line = (tr("{mod}: installed.") if x[key] else
                    tr("{mod}: not found. RaceMenu is needed to choose the male head. Get it from {url}"))
        elif key == "efm":
            line = (tr("{mod}: installed.") if x[key] else
                    tr("{mod}: not active. High Poly Head+'s expressions are made for it. Get it from {url}"))
        elif key == "predator":
            line = (tr("{mod}: installed, so physics can be added.") if x[key] else
                    tr("{mod}: not installed, so the physics options (smp, both, men --smp) are off. It's on "
                       "LoversLab, an adult site: {url}"))
        elif key == "smp":
            line = (tr("{mod}: installed.") if x[key] else
                    tr("{mod}: not found. SMP physics needs it in the game. Get it from {url}") if x["predator"] else
                    tr("{mod}: not installed. Only needed for physics."))
        else:
            line = (tr("{mod}: installed. It moves women's and men's mouths.") if f.deepfit == "all" else
                    tr("{mod}: installed. It moves men's mouths only (MalesOnly = 1).") if f.deepfit == "men" else
                    tr("{mod}: not installed."))
        print("  " + line.format(mod=name, url=url))
    print()
    if f.manager == "data":
        print(tr("With no mod manager, Corpus Integrum's survey step needs Corpus Renovatum's output folder "
                 "(--renovatum), and its corpus list names each face mod as a folder."))
    need = x["hph"] and x["hphp"]
    ready = need and not f.blocked
    if f.blocked:
        print(f.blocked)
    print(tr("Ready: the tools can run on this setup.") if ready else
          tr("Not ready: fix what is listed above, then check again."))
    if f.ube:                               # the UBE run has its own output, and may run with the other one enabled
        print()
        print(tr("UBE 2.0: installed, with [Predator]'s physics for its head.") if f.ube_physics else
              tr("UBE 2.0: installed, without [Predator]'s physics for its head (ube heads --physics is off)."))
        if f.blocked_ube and f.blocked_ube != f.blocked:
            print(f.blocked_ube)
        print(tr("Ready for UBE heads (ube heads).") if need and not f.blocked_ube else
              tr("Not ready for UBE heads (ube heads)."))
    return 0 if ready else 1


# ================================================================ the tools
def renovatum(argv):
    import corpus_renovatum as tool
    tool.PROG = PROG
    try:
        tool.main(argv)
        return 0
    except tool.ToolError as e:             # MissingRequirement and GeneratedOutputEnabled included
        print(tr("ERROR: {message}").format(message=e), file=sys.stderr)
        return 1


def morphs(argv):
    ap = source_parser("morphs", tr("Adds DeepFit's or PPA's mouth morphs installed after the last run to the HPH+ "
                                    "heads already in Corpus Renovatum's output, without rebuilding them: only the "
                                    "morph extensions of its head parts change. PGPatcher's output may stay enabled "
                                    "for this."))
    ap.add_argument("--out", metavar=tr("FOLDER"), help=tr("Corpus Renovatum's output mod folder. Default with --mo2: "
                                                           "<MO2>\\mods\\Corpus Renovatum Output."))
    ap.add_argument("--pynifly", metavar=tr("FOLDER"), help=tr("PyNifly's io_scene_nifly folder. Default: the copy "
                                                               "that comes with Corpus Omnia."))
    personal_use.add_flag(ap)
    a = ap.parse_args(argv)
    args = ["both", *(["--mo2", a.mo2] if a.mo2 else ["--data", a.data]), "--morphs-only"]
    for flag, value in (("--profile", a.profile), ("--out", a.out), ("--pynifly", a.pynifly)):
        if value:
            args += [flag, value]
    if a.accept_personal_use:
        args.append(personal_use.FLAG)
    return renovatum(args)


def neck(argv):
    import neckseam
    return neckseam.main(argv) or 0


def brightness(argv):
    import skinbright
    return skinbright.main(argv) or 0


def oldheads(argv):
    import oldheads as step
    return step.main(argv) or 0


def ube(argv):
    """One of Corpus Renovatum's UBE steps, as corpus_renovatum_ube.py takes it."""
    import corpus_renovatum_ube
    corpus_renovatum_ube.PROG = f"{PROG} ube"
    return corpus_renovatum_ube.main(argv) or 0


def ube_presets(argv):
    """Another name for "ube presets"."""
    return ube(["presets", *argv])


def men(argv):
    from hph_male_plus import cli as male
    male.PROG = f"{PROG} men"
    return male.main(argv) or 0


def integrum(argv):
    """One step as corpus_integrum.py takes it, or several ("model mapping", or "all"), run in the window's order
    and stopping at the first that fails."""
    import corpus_integrum
    from integrum.pipeline import ORDER
    corpus_integrum.PROG = f"{PROG} integrum"
    steps = []
    while argv and argv[0] in (*ORDER, "all"):
        steps.append(argv[0])
        argv = argv[1:]
    if len(steps) <= 1 and "all" not in steps:
        return corpus_integrum.main(steps + argv) or 0
    chosen = [s for s in ORDER if s in steps or "all" in steps]
    for i, step in enumerate(chosen):
        print(tr("Step {step} of {count}: {name}").format(step=i + 1, count=len(chosen), name=step))
        rc = corpus_integrum.main([step, *step_args(step, argv)]) or 0
        if rc:
            return rc
    return 0


def with_source(argv):
    """argv with the game the window would pick when it names none: where Corpus Omnia is installed."""
    given = {a.split("=", 1)[0] for a in argv}
    if given & {"--mo2", "--data", "-h", "--help"}:
        return argv
    import gamelocate
    g = gamelocate.guess_source()
    if not g:
        return argv                         # the command says --mo2 or --data is needed
    kind, folder = g
    print(tr("No --mo2 or --data given: using {folder}, where Corpus Omnia is installed.").format(folder=folder))
    return [*argv, "--mo2" if kind == "mo2" else "--data", str(folder)]


def step_args(step, rest):
    """rest without the options another Corpus Integrum step has and this one doesn't, so one command line can
    serve several steps (as the window gives each step only its own options). An option no step has is kept, for
    argparse to report."""
    import corpus_integrum
    sub = next(a for a in corpus_integrum.parser()._actions if isinstance(a, argparse._SubParsersAction))
    known = sub.choices[step]._option_string_actions
    others = {k: v for p in sub.choices.values() for k, v in p._option_string_actions.items()}
    out, i = [], 0
    while i < len(rest):
        t = rest[i]
        key = t.split("=", 1)[0]
        if t.startswith("--") and key in others and key not in known:
            i += 1 if "=" in t or others[key].nargs == 0 else 2
            continue
        out.append(t)
        i += 1
    return out


def main(argv):
    """Runs one command; returns its exit code. argv is the arguments after the program's name."""
    if not argv or argv[0] in ("-h", "--help", "help", "/?"):
        print(usage())
        return 0
    cmd, rest = argv[0], argv[1:]
    try:
        if cmd in ("-V", "--version", "version"):
            print(version())
            return 0
        if cmd == "ube":
            rest = rest if not rest or rest[0].startswith("-") else [rest[0], *with_source(rest[1:])]
            return ube(rest)
        if cmd in WOMEN:
            return renovatum([cmd, *with_source(rest)])
        run = {"men": men, "morphs": morphs, "neck": neck, "brightness": brightness, "oldheads": oldheads,
               "ube-presets": ube_presets, "integrum": integrum, "check": check}.get(cmd)
        if run is not None:
            return run(with_source(rest))
        if cmd == "find-game":
            return find_game(rest)
        print(tr("{command} isn't a command of Corpus Omnia.").format(command=cmd), file=sys.stderr)
        print(usage(), file=sys.stderr)
        return 2
    except SystemExit as e:                 # argparse (--help, wrong arguments), or a step stopping with its reason
        if isinstance(e.code, int):
            return e.code
        if e.code is None:
            return 0
        print(e.code, file=sys.stderr)      # the step's message, already translated
        return 1
    except KeyboardInterrupt:
        print(tr("Stopped."), file=sys.stderr)
        return 130
