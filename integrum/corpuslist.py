"""Corpus lists from a list of installed mods: which mods are installed, how many faces each gives the corpus step,
and adding or removing the plain [[mod]] entries of a corpus list (corpus.toml).

An existing list is edited in place: a removed mod's [[mod]] block is cut out, new ones are added after the last
[[mod]] block, and every other line (settings, related races, folder and pack entries, [[pool]] tables, comments)
stays as it was. Before the file is replaced, the result is read back and compared with the old list: if anything
but the plain mod entries differs, nothing is written (BadList). Only a new list gets the default settings.

The window's mod picker and the command line's "mods" both use this. Mod names are the mod manager's own (MO2's left
pane, Vortex's staging folder names), matched without regard to case as Windows folders are; nothing here depends on
translated text.
"""
import csv
import os
import re
import tomllib
from pathlib import Path

from .shared import MEN_REPORTS, RENOVATUM_OUTPUTS, RENOVATUM_STAMPS, WOMEN_REPORTS, report

# What the corpus step can learn from (see corpus.hphp_heads): heads Corpus Renovatum converted to HPH+ from HPH
LEARNABLE = ((WOMEN_REPORTS, "kind", "HPH"), (MEN_REPORTS, "layout", "HPH male"))

NEW_LIST = """\
# Corpus Integrum's corpus list: the mods whose NPC faces the face model may learn from. Names are mod names exactly
# as Mod Organizer 2's left pane shows them (with Vortex, the folder names in its staging folder).
# Started by Corpus Omnia's mod picker; corpus_integrum.example.toml explains every setting. Choose mods... and
# "corpus-omnia-cli integrum mods" add and remove [[mod]] entries and leave the rest of this file as it is.

[settings]
base = "HPH+"
max_share_per_mod = 0.4
min_group_size = 40

[related]
human = ["NordRace", "ImperialRace", "BretonRace", "RedguardRace", "ElderRace"]
elf = ["HighElfRace", "WoodElfRace", "DarkElfRace", "OrcRace"]
"""


class BadList(ValueError):
    """A corpus list that can't be read or safely changed. args: (code, detail); message() gives the sentence."""


def message(path, e):
    """The sentence for a BadList (or an OSError while writing), in the user's language."""
    from .i18n import tr
    code = e.args[0] if isinstance(e, BadList) else "os"
    detail = e.args[1] if isinstance(e, BadList) and len(e.args) > 1 else str(e)
    text = {
        "not_tables": tr("{path} can't be used as a corpus list: its mod entries aren't [[mod]] tables."),
        "no_name": tr("{path} can't be used as a corpus list: a [[mod]] entry has no name."),
        "not_utf8": tr("{path} can't be used as a corpus list: it isn't saved as UTF-8 text."),
        "not_toml": tr("{path} can't be used as a corpus list: it isn't valid TOML ({detail})."),
        "unsafe": tr("{path} wasn't changed: it couldn't be edited safely. Add or remove its [[mod]] entries by "
                     "hand."),
        "os": tr("{path} couldn't be saved ({detail})."),
    }[code]
    return text.format(path=path, detail=detail)


# ---------------------------------------------------------------- mods and faces

def installed_mods(g):
    """[(mod, enabled)] for a gamefiles.GameFiles, in the mod manager's order (highest priority first): MO2's mods
    enabled or not in the profile, Vortex's deployed mods. Left out: MO2's overwrite folder and separators, and
    Corpus Renovatum's and Corpus Integrum's own outputs (by name, or by Corpus Renovatum's stamp file). [] with no
    mod manager."""
    if not g.mods_dir:
        return []
    from .pipeline import OUTPUT_MOD
    leave = {n.lower() for n in (*RENOVATUM_OUTPUTS, OUTPUT_MOD)}
    order = [(n, True) for n, _ in g.enabled_roots]
    if g.manager == "mo2":
        try:
            lines = (Path(g.profiles_dir) / g.profile / "modlist.txt").read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        if lines:
            order = [(ln[1:], ln[0] == "+") for ln in lines if ln[:1] in ("+", "-") and len(ln) > 1]
    out = []
    for name, on in order:
        low = name.lower()
        if name.startswith("<") or low.endswith("_separator") or low in leave:
            continue
        if any(os.path.isfile(os.path.join(g.mods_dir, name, s)) for s in RENOVATUM_STAMPS):
            continue                   # Corpus Renovatum's output under another name (Vortex names it by archive)
        out.append((name, on))
    return out


def face_counts(renovatum_dir):
    """{mod: number of its heads the corpus step can learn from}, read from Corpus Renovatum's reports in
    `renovatum_dir`. {} when it has none (no run yet) or they can't be read."""
    counts = {}
    if not renovatum_dir:
        return counts
    for names, col, kind in LEARNABLE:
        path = report(renovatum_dir, names)
        if path is None:
            continue
        try:
            with open(path, encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    if row.get("status") == "ok" and row.get(col) == kind and row.get("source"):
                        counts[row["source"]] = counts.get(row["source"], 0) + 1
        except (OSError, UnicodeDecodeError, csv.Error):
            continue
    return counts


# ---------------------------------------------------------------- reading

def _check(cfg):
    mods = cfg.get("mod", [])
    if not isinstance(mods, list) or not all(isinstance(m, dict) for m in mods):
        raise BadList("not_tables")
    if any(not isinstance(m.get("name"), str) or not m["name"] for m in mods):
        raise BadList("no_name")
    return cfg


def read(path):
    """(text, list as tomllib reads it) of the corpus list at `path`; ("", {}) when there's none. Raises BadList for a
    file that isn't a corpus list that can be read."""
    path = Path(path)
    if not path.is_file():
        return "", {}
    try:
        text = path.read_bytes().decode("utf-8-sig")
        return text, _check(tomllib.loads(text))
    except UnicodeDecodeError:
        raise BadList("not_utf8") from None
    except tomllib.TOMLDecodeError as e:
        raise BadList("not_toml", str(e)) from None


def listed(cfg):
    """The plain mod entries of a corpus list (not folders or packs), in its order."""
    return [m["name"] for m in cfg.get("mod", []) if not m.get("kind")]


def _plain(m):
    return isinstance(m, dict) and not m.get("kind")


def _without_plain(cfg):
    out = dict(cfg)
    mods = [m for m in cfg.get("mod", []) if not _plain(m)]
    if mods:
        out["mod"] = mods
    else:
        out.pop("mod", None)
    return out


# ---------------------------------------------------------------- choosing

def plan(before, chosen, installed):
    """(kept, added): the list's plain entries to keep, in its order and spelling, and the new mods to add, in the mod
    manager's order (then the rest as given). `chosen`: every mod that should be listed, any case; `installed`: mod
    names in the mod manager's order."""
    want = {c.lower() for c in chosen}
    kept = [b for b in before if b.lower() in want]
    added, seen = [], {b.lower() for b in before}
    for m in [*installed, *chosen]:
        if m.lower() in want and m.lower() not in seen:
            added.append(m)
            seen.add(m.lower())
    return kept, added


# ---------------------------------------------------------------- writing

def _str(s):
    out = ['"']
    for ch in str(s):
        if ch in '"\\':
            out.append("\\" + ch)
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return "".join(out) + '"'


_HEADER = re.compile(r"^[ \t]*\[(\[)?[ \t]*([^\[\]#]*?)[ \t]*\](\])?[ \t]*(#.*)?$")


def _blocks(lines):
    """[(table name, array table, first line, end line)] for the file's top-level tables; the lines before the first
    header are the block (None, False, 0, n). A header inside a multi-line string isn't one."""
    out, start, name, arr, in_str = [], 0, None, False, None
    for i, line in enumerate(lines):
        if in_str is None:
            m = _HEADER.match(line.rstrip("\r\n"))
            if m and bool(m.group(1)) == bool(m.group(3)):
                out.append((name, arr, start, i))
                start, name, arr = i, m.group(2).strip().strip("\"'"), bool(m.group(1))
        for q in ('"""', "'''"):
            if line.count(q) % 2 and in_str in (None, q):
                in_str = None if in_str == q else q
    out.append((name, arr, start, len(lines)))
    return out


def edit(text, kept, added):
    """The corpus list `text` with only the plain [[mod]] entries named in `kept` left (any case) and `added`
    appended after the last [[mod]] block. Raises BadList if the result doesn't read back as exactly that."""
    old = _check(tomllib.loads(text))
    keep = {k.lower() for k in kept}
    nl = "\r\n" if "\r\n" in text else "\n"           # new lines follow the file's own line ends
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += nl
    out, last_mod, first_gone = [], None, None
    for name, arr, a, b in _blocks(lines):
        chunk = lines[a:b]
        if name == "mod" and arr:
            try:
                entry = tomllib.loads("".join(chunk)).get("mod", [{}])[0]
            except tomllib.TOMLDecodeError:
                raise BadList("unsafe") from None
            if _plain(entry) and str(entry.get("name", "")).lower() not in keep:
                # comments and blank lines at a block's end introduce the next table: they stay
                tail = len(chunk)
                while tail > 1 and (not chunk[tail - 1].strip() or chunk[tail - 1].lstrip().startswith("#")):
                    tail -= 1
                if first_gone is None:
                    first_gone = len(out)          # where new entries go if no [[mod]] block stays
                out.extend(chunk[tail:])
                continue
            out.extend(chunk)
            last_mod = len(out)
        else:
            out.extend(chunk)
    new = [f"[[mod]]{nl}name = {_str(m)}{nl}{nl}" for m in added]
    at = last_mod if last_mod is not None else first_gone
    if at is None:
        out = out + ([nl] if out and out[-1].strip() else []) + new
    else:
        out = out[:at] + ([nl] if at and out[at - 1].strip() else []) + new + out[at:]
    result = "".join(out).rstrip("\r\n") + nl
    try:
        back = _check(tomllib.loads(result))
    except (tomllib.TOMLDecodeError, BadList):
        raise BadList("unsafe") from None
    expect = [b for b in listed(old) if b.lower() in keep] + list(added)
    if listed(back) != expect or _without_plain(back) != _without_plain(old):
        raise BadList("unsafe")
    return result


def save(path, chosen, installed=()):
    """Make the corpus list at `path` name exactly the mods in `chosen` (its folder and pack entries untouched),
    editing it in place, or starting a new one. Returns (kept, added, removed) mod lists, or None when nothing needed
    to change (the file isn't written)."""
    path = Path(path)
    text, old = read(path)
    before = listed(old)
    kept, added = plan(before, chosen, installed)
    removed = [b for b in before if b not in kept]
    if not text:
        if not added:
            return None
        text = NEW_LIST
    elif not added and not removed:
        return None
    result = edit(text, kept, added)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(result.encode("utf-8"))      # as built: write_text would turn \n into \r\n
        tmp.replace(path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return kept, added, removed


def label(name, faces, enabled):
    """How a mod shows in the mods listing: with its face count, or as disabled or not installed (`enabled` None).
    The window's picker has its own copy, in the window's translation domain."""
    from .i18n import tr, trn
    if enabled is None:
        return tr("{mod} (not installed)").format(mod=name)
    if not enabled:
        return tr("{mod} (disabled in this profile)").format(mod=name)
    if faces:
        return trn("{mod} ({n} face)", "{mod} ({n} faces)", faces).format(mod=name, n=faces)
    return name


# ---------------------------------------------------------------- command line

def run(args, out=print):
    """The command line's "mods": list the mods (--search, --with-faces), or change the corpus list (--add,
    --add-matching, --remove). Returns the exit code."""
    from .i18n import tr, trn
    from .shared import NoModsFolder, game_files, renovatum_dir, source_key
    g = game_files(source_key(args))
    if not g.mods_dir:
        raise NoModsFolder()
    mods = installed_mods(g)
    names = [n for n, _ in mods]
    enabled = {n.lower(): on for n, on in mods}
    counts = face_counts(renovatum_dir(args, g))
    path = Path(args.corpus)
    try:
        _, old = read(path)
    except BadList as e:
        out(message(path, e))
        return 2
    before = listed(old)
    in_list = {b.lower() for b in before}
    if not (args.add or args.add_matching or args.remove):
        text = (args.search or "").lower()
        shown = 0
        for name in names + [b for b in before if b.lower() not in enabled]:
            n = counts.get(name, 0)
            if (text and text not in name.lower()) or (args.with_faces and not n):
                continue
            mark = "[x]" if name.lower() in in_list else "[ ]"
            out(f"{mark} {label(name, n, enabled.get(name.lower()))}")
            shown += 1
        out(trn("{n} mod shown.", "{n} mods shown.", shown).format(n=shown) + " " + trn(
            "{path} lists {n} mod, marked [x].", "{path} lists {n} mods, marked [x].", len(before)).format(
            path=path, n=len(before)))
        return 0
    by_lower = {n.lower(): n for n in names}
    chosen = list(before)
    for name in args.add:
        real = by_lower.get(name.lower())
        if real is None:
            out(tr("{mod} isn't one of your mods. Check its name with the mods command (it must match MO2's left "
                   "pane or Vortex's staging folder).").format(mod=name))
            return 2
        chosen.append(real)
    for text in args.add_matching:
        chosen += [n for n in names if text.lower() in n.lower() and (counts.get(n) or not args.with_faces)]
    gone = {r.lower() for r in args.remove}
    unknown = [r for r in args.remove if r.lower() not in in_list]
    if unknown:
        out(tr("Not in the corpus list, so not removed: {mods}").format(mods=", ".join(unknown)))
    chosen = [c for c in chosen if c.lower() not in gone]
    try:
        done = save(path, chosen, names)
    except (BadList, OSError) as e:
        out(message(path, e))
        return 2
    if done is None:
        out(tr("{path} already lists these mods, so it wasn't changed.").format(path=path))
        return 0
    kept, added, removed = done
    out(trn("{n} mod added.", "{n} mods added.", len(added)).format(n=len(added)) + " "
        + trn("{n} mod removed.", "{n} mods removed.", len(removed)).format(n=len(removed)) + " "
        + trn("{path} now lists {n} mod.", "{path} now lists {n} mods.", len(kept) + len(added)).format(
            path=path, n=len(kept) + len(added)))
    return 0
