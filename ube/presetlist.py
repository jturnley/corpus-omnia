"""The preset list: which of the load order's 3BA BodySlide presets the presets step converts.

A list is a small TOML file, one [[preset]] table per chosen preset, its name exactly as BodySlide shows it:

    [[preset]]
    name = "Bombshell"

The window's Choose presets… and "corpus-omnia-cli ube choose" write it; "ube presets --list" converts
only what it names (without --list, every 3BA preset). Names are matched without regard to case. A -Refit preset
("<Base>-Refit Push") isn't listed on its own: it goes with its base preset, since OBody pairs them by name. The
additive "Female-Refit…" presets have no base and are listed like any other. Names the list holds that aren't
installed stay in it until they are taken out.

The list is written whole each time (it holds nothing else). Nothing here depends on translated text.
"""
import os
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

from ube import presets as P
from i18n import tr, trn

HEADER = """\
# Corpus Renovatum's UBE preset list: the CBBE 3BA BodySlide presets to convert for UBE 2.0's body.
# Each [[preset]] names one, exactly as BodySlide shows it; its -Refit presets go with it. Written by Corpus Omnia's
# Choose presets... and by "corpus-omnia-cli ube choose"; edit it by hand if you like.
"""


class BadList(ValueError):
    """The list can't be read; the message says why."""


def _home():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Corpus Omnia"


def old_path():
    """Where the list was kept before the UBE steps became Corpus Renovatum's; see default_path."""
    return _home() / "Corpus Translatum" / "presets.toml"


def default_path():
    """Where the window and "ube choose" keep the list unless told otherwise. A list still at old_path() is moved
    here, once: a list already here is never replaced."""
    path, old = _home() / "Corpus Renovatum" / "ube_presets.toml", old_path()
    if not path.exists() and old.is_file():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            os.rename(old, path)
        except OSError:
            return path if path.exists() else old
        try:
            old.parent.rmdir()                  # only when nothing else is in it
        except OSError:
            pass
    return path


def read(path):
    """The names a list holds, in its order; [] for a list that doesn't exist yet. Raises BadList."""
    path = Path(path)
    if not path.exists():
        return []
    try:
        cfg = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except tomllib.TOMLDecodeError as e:
        raise BadList(tr("{file} isn't a valid preset list: {error}").format(file=path, error=e)) from e
    out = []
    for entry in cfg.get("preset", []):
        name = entry.get("name") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not name.strip():
            raise BadList(tr("{file}: every [[preset]] needs a name.").format(file=path))
        out.append(name)
    return out


def _str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def save(path, names):
    """Write the list with these names (duplicates, by case, dropped)."""
    path = Path(path)
    seen, lines = set(), [HEADER]
    for n in names:
        if n.lower() not in seen:
            seen.add(n.lower())
            lines.append(f"[[preset]]\nname = {_str(n)}\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(lines), encoding="utf-8")
    os.replace(tmp, path)


def base_of(name):
    """The preset a -Refit preset goes with ("<Base>-Refit…" -> "<Base>"), or None for any other preset and for the
    additive "Female-Refit…" and "Male-Refit…"."""
    _, additive = P.refit_name(name)
    pos = name.lower().find("-refit")
    return None if pos < 0 or additive else name[:pos]


def chosen(name, wanted):
    """Whether preset `name` is converted under a list of `wanted` names (lowercase): it is listed, or it is a
    -Refit preset whose base is."""
    if name.lower() in wanted:
        return True
    base = base_of(name)
    return base is not None and base.lower() in wanted


def ba_slider_names(g):
    """The names of 3BA's body sliders, from its slider set alone (no shape data read). Raises NotFound."""
    osp_name, shape = P.BA_SET
    osp = g.find(f"{P.SETS_DIR}\\{osp_name}")
    if osp is None:
        raise P.NotFound(tr("BodySlide's slider set {file} isn't installed.").format(file=f"{P.SETS_DIR}\\{osp_name}"))
    root = ET.fromstring(osp.read_bytes().decode("utf-8-sig")).find("SliderSet")
    return {sl.get("name") for sl in root.findall("Slider")
            if sl.get("zap") != "true" and sl.get("uv") != "true"
            and any(d.get("target") == shape for d in sl.findall("Data"))}


def available(g):
    """The 3BA presets in the load order the list can name: [{"name", "file", "mod", "refits"}], sorted by name.
    -Refit presets are counted under their base ("refits") rather than listed; one whose base isn't installed is
    listed itself. The same name in several files is listed once, from the first file."""
    table = {"ba_defaults": dict.fromkeys(ba_slider_names(g))}
    found, refits = {}, []
    for rel, path in sorted(P.find_presets(g).items()):
        try:
            root = ET.fromstring(path.read_bytes().decode("utf-8-sig"))
        except (OSError, UnicodeDecodeError, ET.ParseError):
            continue
        for p in root.findall("Preset"):
            name = p.get("name") or ""
            if not name or not P.is_3ba(p, table):
                continue
            row = {"name": name, "file": Path(rel).name, "mod": g.origin(path) or "", "refits": 0}
            if base_of(name) is not None:
                refits.append(row)
            else:
                found.setdefault(name.lower(), row)
    for r in refits:
        base = found.get(base_of(r["name"]).lower())
        if base is not None:
            base["refits"] += 1
        else:
            found.setdefault(r["name"].lower(), r)
    return sorted(found.values(), key=lambda r: r["name"].lower())


def run(args, out=print):
    """"ube choose": list the presets, or add and remove them in the list. Returns the exit code."""
    import gamefiles
    path = Path(args.list) if args.list else default_path()
    try:
        names = read(path)
    except BadList as e:
        out(str(e))
        return 1
    try:
        g = gamefiles.GameFiles(mo2=args.mo2, profile=args.profile, data=args.data,
                                exclude_mods=(P.OUTPUT_NAME,))
        rows = available(g)
    except P.NotFound as e:
        out(str(e))
        return 1
    except (OSError, ValueError) as e:
        out(tr("This setup couldn't be read: {error}").format(error=e))
        return 1
    by_lower = {r["name"].lower(): r["name"] for r in rows}
    changed = False
    adds = list(args.add)
    for text in args.add_matching:
        adds += [r["name"] for r in rows if text.lower() in r["name"].lower() or text.lower() in r["mod"].lower()]
    for n in adds:
        real = by_lower.get(n.lower())
        if real is None:
            out(tr("{preset} isn't a 3BA preset in your load order; it wasn't added.").format(preset=n))
            continue
        if real.lower() not in {x.lower() for x in names}:
            names.append(real)
            changed = True
    for n in args.remove:
        keep = [x for x in names if x.lower() != n.lower()]
        if len(keep) == len(names):
            out(tr("{preset} isn't in the list.").format(preset=n))
        else:
            names, changed = keep, True
    if changed:
        save(path, names)
        out(trn("Saved {file}: {n} preset chosen.", "Saved {file}: {n} presets chosen.", len(names)).format(
            file=path, n=len(names)))
    if changed and not args.search:
        return 0
    wanted = {x.lower() for x in names}
    shown = [r for r in rows if not args.search or args.search.lower() in r["name"].lower()
             or args.search.lower() in r["mod"].lower()]
    for r in shown:
        mark = "[x]" if r["name"].lower() in wanted else "[ ]"
        extra = (" " + tr("(+{n} refit)").format(n=r["refits"])) if r["refits"] else ""
        out(f"{mark} {r['name']}{extra}   {r['mod']} / {r['file']}")
    missing = [x for x in names if x.lower() not in by_lower]
    for x in missing:
        out("[x] " + tr("{preset} (not installed)").format(preset=x))
    out(trn("{shown} of {total} 3BA presets shown; {n} chosen in {file}.",
            "{shown} of {total} 3BA presets shown; {n} chosen in {file}.", len(names)).format(
        shown=len(shown), total=len(rows), n=len(names), file=path) if path.exists() else
        tr("{shown} of {total} 3BA presets shown. No preset list yet: the presets step converts every one. "
           "--add makes the list.").format(shown=len(shown), total=len(rows)))
    return 0


def parser(prog="corpus-omnia-cli ube choose"):
    import argparse
    ap = argparse.ArgumentParser(prog=prog, description=tr(
        "Lists the CBBE 3BA BodySlide presets in your load order, ticked when the preset list names them, or adds "
        "and removes them in the list. \"ube presets --list\" then converts only those. Makes nothing else, so "
        "it needs no --accept-personal-use."))
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--mo2", metavar=tr("FOLDER"), help=tr("The Mod Organizer 2 folder, the one that holds "
                                                            "ModOrganizer.ini."))
    src.add_argument("--data", metavar=tr("FOLDER"), help=tr("The game's Data folder, for Vortex or no mod "
                                                             "manager."))
    ap.add_argument("--profile", metavar=tr("NAME"), help=tr("The MO2 profile. Default: the one selected in MO2."))
    ap.add_argument("--list", metavar=tr("FILE"), help=tr(
        "The preset list to show or change. Default: the window's, %LOCALAPPDATA%\\Corpus Omnia\\Corpus Renovatum\\"
        "ube_presets.toml.").replace("%", "%%"))
    ap.add_argument("--search", metavar=tr("TEXT"), help=tr("Only list presets whose name or mod contains this "
                                                            "text."))
    ap.add_argument("--add", nargs="+", default=[], metavar=tr("PRESET"), help=tr(
        "Put these presets in the list, by their names as BodySlide shows them."))
    ap.add_argument("--add-matching", nargs="+", default=[], metavar=tr("TEXT"), help=tr(
        "Put every 3BA preset whose name or mod contains this text in the list."))
    ap.add_argument("--remove", nargs="+", default=[], metavar=tr("PRESET"), help=tr(
        "Take these presets out of the list."))
    return ap


def main(argv=None, prog=None):
    a = (parser(prog) if prog else parser()).parse_args(argv)
    return run(a)
