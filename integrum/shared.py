"""Access to Corpus Renovatum, whose load-order, NIF and plugin code (gamefiles.GameFiles, heads (PyNifly, Topology,
VanillaFit, closest_on_mesh), npcs, trifile) Corpus Integrum reuses rather than copies: its modules sit in the folder
above this package, or are bundled in the exe. Also the names of its output mod and reports, under their 2.x names
too."""
import importlib
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)


def default_work():
    """The folder for intermediate files, shared by the window and the command line."""
    import os
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "Corpus Omnia" / "Corpus Integrum work"
HPH_TOOL = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))

# Corpus Renovatum's output mod, then its 2.x name (until the user renames it in MO2)
RENOVATUM_OUTPUTS = ("Corpus Renovatum Output", "HPHP_Tool_Output")
# Its reports, one row per FaceGen head it looked at: the women's (new name, 2.x name), then the men's
WOMEN_REPORTS = ("corpus_renovatum_report.csv", "hph_smp_report.csv")
MEN_REPORTS = ("hph_male_plus_facegen.csv",)


MEN_STAMP = "hph_male_plus_output.txt"       # the same for its men's heads
RENOVATUM_STAMPS = ("corpus_renovatum.stamp", "hph_smp_tool.stamp")   # at its root: outdir.MARKERS, LEGACY_FILES


UBE_MARK = "Target: UBE"             # in the stamp of Corpus Renovatum's UBE heads (corpus_renovatum.UBE_STAMP)


def is_ube_output(folder):
    """Whether `folder` is an output of Corpus Renovatum's UBE heads step: its stamp says so."""
    try:
        return UBE_MARK in (Path(folder) / RENOVATUM_STAMPS[0]).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def ube_output(mods_dir, enabled=()):
    """The UBE heads mod in `mods_dir`, by its stamp whatever its name: the enabled one with the highest priority
    (`enabled`: mod names, highest first), else the first by name; None when there is none."""
    try:
        found = sorted((d for d in Path(mods_dir).iterdir() if is_ube_output(d)), key=lambda d: d.name.lower())
    except OSError:
        return None
    rank = {m.lower(): i for i, m in enumerate(enabled)}
    return min(found, key=lambda d: rank.get(d.name.lower(), len(rank)), default=None)


def renovatum_output(mods_dir, enabled=()):
    """Corpus Renovatum's output folder in `mods_dir`: the first of RENOVATUM_OUTPUTS that exists; else a mod holding
    its stamp file (Vortex names a mod after the archive it was installed from, "Corpus Renovatum Output-1-0" and
    the like), an enabled one first (`enabled`: mod names, highest priority first); else the new name."""
    mods_dir = Path(mods_dir)
    for n in RENOVATUM_OUTPUTS:
        if (mods_dir / n).is_dir():
            return mods_dir / n
    try:
        stamped = sorted((d for d in mods_dir.iterdir() if d.is_dir() and any((d / s).is_file() for s in RENOVATUM_STAMPS)
                          and not is_ube_output(d)),
                         key=lambda d: d.name.lower())
    except OSError:
        stamped = []
    rank = {m.lower(): i for i, m in enumerate(enabled)}
    stamped.sort(key=lambda d: rank.get(d.name.lower(), len(rank)))
    return stamped[0] if stamped else mods_dir / RENOVATUM_OUTPUTS[0]


class NoSource(Exception):
    """Neither --mo2 nor --data was given."""


class NoModsFolder(Exception):
    """A step needs mods by name (MO2 or Vortex) but the game has no mod manager."""


def source_key(args):
    """The game a step reads, as a plain tuple a worker process can take: ("mo2", folder, profile) or ("data",
    Data folder, None). A Data folder is read through Vortex's deployment when Vortex manages it."""
    if getattr(args, "data", None):
        return ("data", str(args.data), None)
    if getattr(args, "mo2", None):
        return ("mo2", str(args.mo2), getattr(args, "profile", None))
    raise NoSource()


def game_files(key, **kw):
    """gamefiles.GameFiles for a source_key."""
    gamefiles = hph("gamefiles")
    kind, folder, profile = key
    src = {"data": folder} if kind == "data" else {"mo2": folder, "profile": profile}
    return gamefiles.GameFiles(**src, **kw)


def renovatum_dir(args, g):
    """Corpus Renovatum's output folder: --renovatum, else found by name in the mods folder (MO2 or Vortex's staging
    folder). None when there's no mods folder and no --renovatum."""
    if getattr(args, "renovatum", None):
        return Path(args.renovatum)
    return renovatum_output(g.mods_dir, [n for n, _ in g.enabled_roots]) if g.mods_dir else None


def renovatum_dirs(args, g):
    """Every folder with heads Corpus Renovatum made: its main output (High Poly Head+, women and men; renovatum_dir),
    then its UBE heads (--ube-heads, else found by their stamp), then enabled mods with men's heads only (made into a
    folder of their own, to go with the UBE set), each only when there is one to look in. The person
    keeps one set of women's heads enabled at a time; the steps look at which one the game uses, head by head."""
    main = renovatum_dir(args, g)
    if getattr(args, "ube_heads", None):
        ube = Path(args.ube_heads)
    else:
        ube = ube_output(g.mods_dir, [n for n, _ in g.enabled_roots]) if g.mods_dir else None
    men = [Path(root) for name, root in g.enabled_roots if (Path(root) / MEN_STAMP).is_file()
           and not any((Path(root) / s).is_file() for s in RENOVATUM_STAMPS)] if g.mods_dir else []
    out = []
    for d in (main, beside_men(main, g.mods_dir, [n for n, _ in g.enabled_roots]), ube, *men):
        if d is not None and not any(_same_folder(d, x) for x in out):
            out.append(Path(d))
    return out


def beside_men(main, mods_dir, enabled=()):
    """Corpus Renovatum's output with the women's heads, when the folder it is said to be in (`main`) holds men's heads
    only (made into a folder of their own); None otherwise, or when there is none."""
    if not main or not mods_dir or not (Path(main) / MEN_STAMP).is_file() \
            or any((Path(main) / s).is_file() for s in RENOVATUM_STAMPS):
        return None
    found = renovatum_output(mods_dir, enabled)
    return found if found.is_dir() else None


def _same_folder(a, b):
    import os
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def same_file(a, b):
    """True when two paths hold the same file: one file (a Vortex hard link), or the same bytes (a copy)."""
    import filecmp
    import os
    try:
        if os.path.samefile(a, b):
            return True
        return os.path.getsize(a) == os.path.getsize(b) and filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


def report(output_dir, names):
    """The first of these report files in output_dir that exists, else None."""
    return next((Path(output_dir) / n for n in names if (Path(output_dir) / n).is_file()), None)


def hph(module):
    """Import one of Corpus Renovatum's modules, for example hph("gamefiles")."""
    path = HPH_TOOL / (module.replace(".", "/") + ".py")      # "hph_male_plus.facegen" is a package module
    if not FROZEN and not path.is_file():
        raise FileNotFoundError(path)
    if str(HPH_TOOL) not in sys.path:
        sys.path.append(str(HPH_TOOL))
    mod = importlib.import_module(module)
    if module == "heads":
        mod.load_pynifly()          # every NIF read or write goes through it
    return mod
