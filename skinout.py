"""What Corpus Renovatum's skin steps (neck seams, skin brightness) share: finding the winning copy of skin
textures, reading them from loose files or archives, and the output mod each step owns, with its manifest.

Each step writes its own mod. The manifest in the mod's root lists what the last run made from what, and also marks
the folder as that step's: a step never writes into a folder that holds other files but not its manifest. While a
run is going the manifest is only that mark (no files listed), so a run that stops partway leaves nothing the next one
could take as done.

Translation: gettext domain "corpus_renovatum", see i18n.py.
"""
import json
import os
import shutil
import threading
from pathlib import Path

from i18n import tr

PARTIAL = 3                      # exit code of a skin step that finished but couldn't do some maps (each one listed)

FOLDERS = ("textures\\actors\\character", "textures\\oskin")


class RunStopped(Exception):
    """The run can't go on; the message is already a whole translated sentence."""


def find_textures(g, accept, folders=FOLDERS, base=True):
    """{rel: (origin, location)} of the winning copy of every texture under `folders` whose Data-relative path
    `accept(rel)` takes: loose files beat archives, a later archive beats an earlier one, and the base game's texture
    archives come last (left out with base=False). location is a Path for a loose file, (archive path, key) for an
    archived one."""
    import gamefiles
    import skintex
    found = {}
    data = Path(g.game_data) if getattr(g, "game_data", None) else None
    if base and data and data.is_dir():                                 # the base game's, lowest
        for p in sorted(data.glob(skintex.BASE_TEXTURE_ARCHIVES)):
            try:
                files = gamefiles.BSA(p).files
            except (OSError, ValueError):
                continue
            for key in files:
                if key.startswith(folders) and accept(key):
                    found[key] = (p.name, (p, key))
    for folder in folders:
        for key, (bsa, _entry) in g.walk_archives(folder).items():
            if accept(key):
                found[key] = (Path(bsa).name, (Path(bsa), key))
        for key, path in g.walk(folder).items():
            if accept(key):
                found[key] = (g.origin(path), Path(path))
    return found


def base_textures(g, rels):
    """{rel: bytes} of the base game's own copies of these paths (Skyrim - Textures*.bsa), whatever wins."""
    import gamefiles
    import skintex
    want = {r.lower() for r in rels}
    out = {}
    data = Path(g.game_data) if getattr(g, "game_data", None) else None
    if not (data and data.is_dir()):
        return out
    for p in sorted(data.glob(skintex.BASE_TEXTURE_ARCHIVES)):
        try:
            bsa = gamefiles.BSA(p)
            for key in bsa.files:
                if key in want:
                    out[key] = bsa.read(key)
        except (OSError, ValueError):
            continue
    return out


_LOCAL = threading.local()      # the last archive opened, per thread (a run reads sources from several threads)


def read_source(loc):
    if isinstance(loc, tuple):
        import gamefiles
        bsa, key = loc
        last = getattr(_LOCAL, "bsa", None)
        if last is None or last[0] != str(bsa):
            last = _LOCAL.bsa = (str(bsa), gamefiles.BSA(bsa))
        return last[1].read(key)
    return Path(loc).read_bytes()


def quick(loc):
    """Size and time of a loose file, or of the archive an archived one is in, with the key; None when it's gone."""
    p = loc[0] if isinstance(loc, tuple) else loc
    try:
        st = os.stat(p)
    except OSError:
        return None
    return [st.st_size, int(st.st_mtime_ns // 1_000_000)] + ([loc[1]] if isinstance(loc, tuple) else [])


def stamp(p):
    st = os.stat(p)
    return [st.st_size, int(st.st_mtime_ns // 1_000_000)]


def open_output(out, manifest, settings, full, log):
    """Claim the output folder for a run: returns the last run's manifest when it can be trusted, else None (and
    then the folder's textures are cleared). A file that can't be cleared (a program has it open) doesn't stop the
    run: it is returned as the only entry of a manifest, {"files": {rel: {"status": "stale"}}}, which the step
    then removes or rewrites like any old output, per map. Raises RunStopped when the folder isn't this step's."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    man_path = out / manifest
    if not man_path.exists() and any(x.name.lower() != "meta.ini" for x in out.iterdir()):   # MO2's own note
        raise RunStopped(tr("{folder} already holds files, but not this step's list, so it isn't this step's mod. "
                            "Choose an empty folder or the step's own mod; nothing was changed.").format(folder=out))
    old = None
    if not full:
        try:
            old = json.loads(man_path.read_text(encoding="utf-8"))
            if old.get("settings") != settings:
                old = None
        except (OSError, ValueError, AttributeError):
            old = None
    if old is None and not full and man_path.exists():
        log(tr("The last run's list was made by another version or settings: every map is redone."))
    elif old is None and not full:
        log(tr("No list of a previous run: every map is done."))
    write_manifest(man_path, {"settings": None, "files": {}})
    if old is None:                                   # nothing in the output can be vouched for
        shutil.rmtree(out / "textures", ignore_errors=True)
        left = [p for p in (out / "textures").rglob("*") if p.is_file()] if (out / "textures").is_dir() else []
        if left:
            log(tr("Some old files in {folder} couldn't be removed, as a program has them open; the run goes on "
                   "and tries them again.").format(folder=out / "textures"))
            return {"settings": None, "files": {str(p.relative_to(out)).lower(): {"status": "stale"}
                                                for p in left if p.suffix.lower() != ".tmp"}}
    elif (out / "textures").is_dir():                 # a write that failed partway
        for t in (out / "textures").rglob("*.tmp"):
            remove(t)
    return old


def write_manifest(path, man):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(man, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def write_file(out, data):
    """Write through a .tmp next to it, so a reader never sees half a file."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, out)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def link_or_copy(src, dst):
    """dst becomes a hard link to src (a copy where links can't be made). True when linked."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.unlink(missing_ok=True)
    try:
        os.link(src, dst)
        return True
    except OSError:
        shutil.copyfile(src, dst)
        return False


def remove(p):
    """Delete a file; False when it's in use and stays."""
    try:
        Path(p).unlink(missing_ok=True)
        return True
    except OSError:
        return False


def prune_empty(root):
    """Remove the folders under root that hold nothing."""
    if not Path(root).is_dir():
        return
    for dirpath, _, _ in os.walk(root, topdown=False):
        try:
            os.rmdir(dirpath)                 # only succeeds when empty
        except OSError:
            pass


def disk_use(root):
    """Bytes the output takes on disk, each hard-linked file counted once."""
    seen, total = set(), 0
    for dirpath, _, files in os.walk(root):
        for f in files:
            st = os.stat(os.path.join(dirpath, f))
            key = (st.st_dev, st.st_ino)
            if key not in seen:
                seen.add(key)
                total += st.st_size
    return total
