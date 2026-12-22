"""The output mod, shared by the women's side (corpus_renovatum.py) and the men's side (hph_male_plus).

Each side owns the files it wrote, listed in its manifest, and removes only those before it runs again, so either side
can be re-run alone without touching the other's files. The one kind of file both write is a plugin's RaceMenu
`morphs.ini` (facegenmorphs\\<plugin>\\morphs.ini): it holds the load order's own lines, then each side's lines in a
block that starts with that side's comment header. A side replaces or removes only its own block.

Sides are the English keys "women" and "men"; nothing here is shown to the user.

Versions 2.x and earlier were the HPH SMP Head Tool, and its files and headers carried that name (LEGACY_*): an
output written then is still read, and its files are renamed the first time a run touches it (migrate).
"""
import json
import os
import shutil
from pathlib import Path


def documents():
    """The user's Documents folder, wherever Windows keeps it (OneDrive included)."""
    try:
        import ctypes
        from ctypes import wintypes
        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:   # CSIDL_PERSONAL
            return Path(buf.value)
    except (AttributeError, OSError):
        pass
    return Path.home() / "Documents"


def default_output(mods_dir, name):
    """Where an output mod goes by default, for the window and the command line alike: in MO2's mods folder
    (mods_dir, None for Vortex or no mod manager); otherwise in Documents\\Corpus Omnia, to install from there.
    Vortex's staging folder is never written to: Vortex keeps its own list of mods and wouldn't know about a folder
    added behind its back."""
    return Path(mods_dir) / name if mods_dir else documents() / "Corpus Omnia" / name

DEFAULT_NAME = "Corpus Renovatum Output"
UBE_HEADS_NAME = "Corpus Translatum UBE Heads"   # Corpus Translatum's heads step: Renovatum's code, its own mod
LEGACY_NAMES = ("HPHP_Tool_Output",                                # 2.x
                "HPH_SMP_Head_Output", "HPH_Male_Plus_Output")     # the two outputs before 2.0.0
MARKERS = {"women": "corpus_renovatum.stamp", "men": "hph_male_plus_output.txt"}
MANIFESTS = {"women": "corpus_renovatum_files.txt", "men": "hph_male_plus_files.txt"}
# Each side's report: all a dry run writes, without a marker, so a folder holding nothing else is a dry run's
REPORTS = {"women": "corpus_renovatum_report.csv", "men": "hph_male_plus_facegen.csv"}
HEADERS = {"women": "# Added by Corpus Renovatum (women)", "men": "# Added by Corpus Renovatum (men)"}
REPLACED = {"women": "# Replaced by Corpus Renovatum (women): ",
            "men": "# Replaced by Corpus Renovatum (men): "}       # see write_block
SHARED = "corpus_renovatum_shared.json"
CACHES = {"women": "corpus_renovatum_cache.json", "men": "hph_male_plus_cache.json"}    # incremental.py's
# The same, as the 2.x tool wrote them: still read; files renamed by migrate()
LEGACY_FILES = {"hph_smp_tool.stamp": MARKERS["women"], "hph_smp_tool_files.txt": MANIFESTS["women"],
                "hph_tool_shared.json": SHARED, "hph_smp_tool_cache.json": CACHES["women"]}
LEGACY_HEADERS = {"women": ("# Added by hph_smp_tool.py",), "men": ("# Added by HPH Male Plus",)}
LEGACY_REPLACED = {"women": ("# Replaced by hph_smp_tool.py: ",), "men": ("# Replaced by HPH Male Plus: ",)}
ORDER = ("women", "men")
# Never listed in a manifest: the markers, the manifests, the shared edits, and the caches of incremental.py (each side
# writes its own after its run and removes it when the next one starts)
_KEEP = {n.lower() for n in (*MARKERS.values(), *MANIFESTS.values(), SHARED, *CACHES.values(), *LEGACY_FILES)}


def backup_folder(out):
    """Where backup_originals keeps the Data folder's files an output replaces (no mod manager)."""
    out = Path(out)
    return out.parent / f"{out.name} - Data files it replaces"


UNDO_LIST = "files to delete from Data.txt"


def backup_originals(out, data):
    """With no mod manager the output is copied into the Data folder, over the files it replaces (the original heads,
    a plugin's morphs.ini). Copy each such Data file into backup_folder(out), so they can be put back before the
    next run, and list there every file the output puts into Data (UNDO_LIST), its own marker and list files
    included. The folder is made afresh on every run: the tools refuse to run while their output is in Data, so
    what Data holds now is the original. Returns (backup folder, how many files the output replaces)."""
    out, data = Path(out), Path(data)
    backup = backup_folder(out)
    if backup.is_dir() and (backup / UNDO_LIST).is_file():       # ours: rebuilt
        shutil.rmtree(backup)
    rels, n = [], 0
    for dirpath, _, files in os.walk(out):
        for f in files:
            rel = (Path(dirpath) / f).relative_to(out)
            rels.append(str(rel))
            orig = data / rel
            if orig.is_file():
                n += 1
                dst = backup / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(orig, dst)
    backup.mkdir(parents=True, exist_ok=True)
    (backup / UNDO_LIST).write_text("\n".join(sorted(rels, key=str.lower)) + "\n", encoding="utf-8")
    return backup, n


class NotOurFolder(Exception):
    """The folder exists, isn't empty, and wasn't made by this tool. args: (path,)."""


def is_ours(out):
    return any((Path(out) / m).is_file() for m in (*MARKERS.values(), *LEGACY_FILES))


def migrate(out):
    """Rename the 2.x tool's own files in `out` (LEGACY_FILES) to this version's names. The morphs.ini headers are
    read under either name and rewritten when a side's block is next written."""
    out = Path(out)
    for old, new in LEGACY_FILES.items():
        if (out / old).is_file() and not (out / new).exists():
            (out / old).rename(out / new)


def _only_reports(out):
    """`out` holds a dry run's report and nothing else (MO2's meta.ini aside)."""
    names = {p.name.lower() for p in Path(out).iterdir()}
    return bool(names & set(REPORTS.values())) and names <= {*REPORTS.values(), "meta.ini"}


def check(out):
    out = Path(out)
    migrate(out)
    if out.exists() and any(out.iterdir()) and not is_ours(out) and not _only_reports(out):
        raise NotOurFolder(str(out))


def all_files(out):
    out = Path(out)
    return {str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()}


def _side_of(line):
    s = line.strip()
    for side, h in HEADERS.items():
        if s.startswith((h, *LEGACY_HEADERS[side])):
            return side
    return None


def split_ini(text):
    """(the load order's text, {side: [header line, lines...]})."""
    base, blocks, cur = [], {}, None
    for line in text.splitlines():
        side = _side_of(line)
        if side:
            cur = blocks.setdefault(side, [])
            cur.append(line)
        elif cur is not None:
            if line.strip():
                cur.append(line)
        else:
            base.append(line)
    return "\r\n".join(base).rstrip("\r\n"), blocks


def join_ini(base, blocks):
    parts = [base] if base.strip() else []
    for side in ORDER:
        if blocks.get(side):
            parts.append("\r\n".join(blocks[side]))
    return "\r\n\r\n".join(parts) + "\r\n"


def is_shared(out, rel):
    """A morphs.ini holding a side's block, or a file kept by write_edits()."""
    if rel.lower() in _load_shared(out):
        return True
    if not rel.lower().endswith("morphs.ini"):
        return False
    try:
        return any(_side_of(l) for l in (Path(out) / rel).read_text(encoding="utf-8", errors="replace").splitlines())
    except OSError:
        return False


def extension_source(line):
    """The source TRI of a morphs.ini `extension = <source>, <extra>, ...` line (lower case, backslashes), or None."""
    s = line.strip()
    if not s.lower().startswith("extension") or "=" not in s:
        return None
    key, val = s.split("=", 1)
    if key.strip().lower() != "extension":
        return None
    return val.split(",")[0].strip().replace("/", "\\").lower() or None


def _restore(base, side):
    """The load order's lines `side` commented out (under this name or the 2.x one), put back."""
    def put_back(line):
        for mark in (REPLACED[side], *LEGACY_REPLACED[side]):
            if line.startswith(mark):
                return line[len(mark):]
        return line
    return "\r\n".join(put_back(l) for l in base.splitlines())


def write_block(out, rel, base_text, side, header, lines):
    """Put `side`'s block (`header` comment, then `lines`) into out\\rel, keeping the other side's block. A new file
    starts from `base_text`, the load order's own copy.

    RaceMenu adds up every `extension` line for a source TRI, from every plugin's morphs.ini. The side's lines give
    the TRIs it rebuilt their own packs, so the load order's lines for the same sources (packs made for the old
    mesh, which would still apply to the first vertices of the new one) are commented out with REPLACED[side], and
    put back when the side's block is removed."""
    p = Path(out) / rel
    if p.is_file():
        base, blocks = split_ini(p.read_text(encoding="utf-8", errors="replace"))
    else:
        base, blocks = (base_text or "").rstrip("\r\n"), {}
    base = _restore(base, side)
    mine = {extension_source(l) for l in lines} - {None}
    base = "\r\n".join(REPLACED[side] + l if extension_source(l) in mine else l for l in base.splitlines())
    blocks[side] = [header, *lines]
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(join_ini(base, blocks), encoding="utf-8", newline="")


def _load_shared(out):
    p = Path(out) / SHARED
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


def _save_shared(out, data):
    p = Path(out) / SHARED
    if data:
        p.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
    else:
        p.unlink(missing_ok=True)


def _render(out, rel, entry):
    lines = entry["base"].splitlines()
    for side in ORDER:
        for i, new in entry["edits"].get(side, {}).items():
            lines[int(i)] = new
    p = Path(out) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(l + "\r\n" for l in lines if l is not None), encoding="utf-8", newline="")


def write_edits(out, rel, base_text, side, edits):
    """A file both sides may change line by line (a MuFacialExpressionExtended ini): `edits` is {line index in
    `base_text`: new line, or None to drop it}. The file is the load order's copy with every side's edits; the copy
    and the edits are kept in SHARED, so either side can be re-run alone. If the load order's copy has changed since
    the other side ran, that side's edits no longer line up and are dropped (it needs a re-run)."""
    data = _load_shared(out)
    key = rel.lower()
    entry = data.get(key)
    if not entry or entry["base"] != base_text:
        entry = {"rel": rel, "base": base_text, "edits": {}}
    entry["edits"][side] = {str(i): v for i, v in edits.items()}
    data[key] = entry
    _render(out, entry["rel"], entry)
    _save_shared(out, data)


def _strip_edits(out, side):
    data = _load_shared(out)
    for key in list(data):
        entry = data[key]
        if entry["edits"].pop(side, None) is None:
            continue
        if any(entry["edits"].values()):
            _render(out, entry["rel"], entry)
        else:
            (Path(out) / entry["rel"]).unlink(missing_ok=True)
            del data[key]
    _save_shared(out, data)


def _strip_side(out, side):
    _strip_edits(out, side)
    for rel in all_files(out):
        if not rel.lower().endswith("morphs.ini"):
            continue
        p = Path(out) / rel
        base, blocks = split_ini(p.read_text(encoding="utf-8", errors="replace"))
        if side not in blocks:
            continue
        del blocks[side]
        if blocks:
            p.write_text(join_ini(_restore(base, side), blocks), encoding="utf-8", newline="")
        else:
            p.unlink()


def _prune(out):
    for d, _, files in os.walk(out, topdown=False):
        if d != str(out) and not files and not os.listdir(d):
            os.rmdir(d)


def claim(out, side):
    """Make `out` ready for `side` to write: refuse a folder that isn't ours, remove what `side` wrote last time
    (its listed files and its morphs.ini blocks), and return the files left, for record()."""
    out = Path(out)
    check(out)
    out.mkdir(parents=True, exist_ok=True)
    m = out / MANIFESTS[side]
    if m.is_file():
        for rel in m.read_text(encoding="utf-8").splitlines():
            if rel.strip():
                (out / rel.strip()).unlink(missing_ok=True)
        m.unlink()
    elif side == "women" and (out / MARKERS["women"]).is_file() and not (out / MARKERS["men"]).is_file():
        # a 1.x women's output, which listed nothing: it was all ours, as 1.x replaced it whole
        for p in out.iterdir():
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    (out / REPORTS[side]).unlink(missing_ok=True)       # a dry run's, which no manifest lists
    _strip_side(out, side)
    _prune(out)
    (out / MARKERS[side]).write_text("Generated by Corpus Renovatum; its files are replaced on every run. "
                                     "Don't redistribute.\n", encoding="utf-8")
    return all_files(out)


def record(out, side, before, append=False):
    """List the files `side` wrote since claim() (shared morphs.ini files and markers excluded)."""
    out = Path(out)
    mine = {r for r in all_files(out) - set(before) if r.lower() not in _KEEP and not is_shared(out, r)}
    m = out / MANIFESTS[side]
    if append and m.is_file():
        mine |= {l.strip() for l in m.read_text(encoding="utf-8").splitlines() if l.strip()}
    m.write_text("".join(f"{r}\n" for r in sorted(mine)), encoding="utf-8")
    _prune(out)
