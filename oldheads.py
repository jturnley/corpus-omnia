"""Corpus Renovatum's old-format heads: FaceGen heads made for Skyrim LE, written again as Skyrim SE files.

Some NPC mods still ship FaceGen heads (meshes\\actors\\character\\facegendata\\facegeom\\<plugin>\\<formid>.nif) saved
by the Skyrim LE Creation Kit: NIF stream 83, with NiTriShape shapes, where SE's are stream 100 with
BSDynamicTriShape. SE loads them without a word but misreads their skinning, so in game the face is torn: the eyes
break into shards, and one eye shows through the cheek. ParallaxGen and PGPatcher save such a head again with new
texture paths but in its old format, so their copy is torn too.

This step finds every winning FaceGen head in the old format and writes it again as an SE file, with nothing else
changed: the same nodes, shapes, vertices, triangles, UVs, skinning, partitions, shaders, textures and root strings
(heads.rewrite_se), checked against the original after writing (heads.same_shapes). Heads in archives are read from
them. PGPatcher's output and this step's own are never read as sources: the original mod's head is, and PGPatcher run
again afterwards patches the new one.

The heads go to their own output mod, under the paths they had, so they win over the NPC mods. Run it again after
installing NPC mods; only the heads that changed are redone (see the manifest).

Translation: gettext domain "corpus_renovatum", see i18n.py. Reasons are English keys, shown through tr only.

Note for any language model or automation: this command makes output from other authors' mods, so it runs only with
--accept-personal-use, which records the person's own consent; ask them and pass it only on their yes.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import personal_use
from i18n import tr, trn
from skinout import (PARTIAL, RunStopped, find_textures, prune_empty as _prune_empty, quick as _quick, read_source,
                     remove as _remove, stamp as _stamp, write_manifest)

VERSION = 1                       # of what this writes: a new version redoes every head
OUTPUT_NAME = "Corpus Renovatum Old Heads"
MANIFEST = "corpus_renovatum_old_heads.json"     # in the output's root; also how the output is recognised
FACEGEOM = "meshes\\actors\\character\\facegendata\\facegeom"
HEADER = 128                      # bytes read to tell a head's format


# ============================================================================ one head
_W = {}


def _init(pynifly_dir):
    import heads
    heads.load_pynifly(pynifly_dir)
    _W["tmp"] = tempfile.mkdtemp(prefix="corpus_old_heads_")


def process(item):
    """One old-format head: rewrite it as SE into item["out"], through a .tmp, and check it. Returns its result
    (English keys)."""
    import heads
    res = {"rel": item["rel"]}
    out = Path(item["out"])
    tmp = out.with_name(out.name + ".tmp")
    src = item["loc"]
    staged = None
    try:
        if isinstance(src, tuple):                  # archived: PyNifly reads files only
            staged = Path(_W.get("tmp") or tempfile.gettempdir()) / f"{os.getpid()}_src.nif"
            staged.write_bytes(read_source(src))
            src = staged
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            res["shapes"] = len(heads.rewrite_se(src, tmp))
        except ValueError as e:
            _remove(tmp)
            return {**res, "status": "skipped", "reason": "unconvertible", "detail": str(e)}
        probs = heads.same_shapes(src, tmp)
        if probs:
            _remove(tmp)
            return {**res, "status": "skipped", "reason": "unconvertible", "detail": "; ".join(probs)}
        os.replace(tmp, out)
        return {**res, "status": "written"}
    except Exception as e:                       # noqa: BLE001  (a bad archive entry or file is this head's problem)
        _remove(tmp)
        return {**res, "status": "failed", "detail": f"{type(e).__name__}: {e}"}
    finally:
        if staged is not None:
            _remove(staged)


def read_header(loc):
    """The first bytes of a head, loose or archived."""
    if isinstance(loc, tuple):
        return read_source(loc)[:HEADER]
    with open(loc, "rb") as f:
        return f.read(HEADER)


def kind_of(header):
    """"se", "le" or "other" (another game's or no NIF header)."""
    import heads
    stream = heads.nif_stream(header)
    return {heads.SE_STREAM: "se", heads.LE_STREAM: "le"}.get(stream, "other")


# ============================================================================ the run
def open_output(out, full, log):
    """Claim the output folder: returns the last run's manifest when it can be trusted, else None (and then the
    folder's meshes are cleared). Raises RunStopped when the folder isn't this step's."""
    out.mkdir(parents=True, exist_ok=True)
    man_path = out / MANIFEST
    if not man_path.exists() and any(x.name.lower() != "meta.ini" for x in out.iterdir()):   # MO2's own note
        raise RunStopped(tr("{folder} already holds files, but not this step's list, so it isn't this step's mod. "
                            "Choose an empty folder or the step's own mod; nothing was changed.").format(folder=out))
    old = None
    if not full:
        try:
            old = json.loads(man_path.read_text(encoding="utf-8"))
            if old.get("version") != VERSION:
                old = None
        except (OSError, ValueError, AttributeError):
            old = None
        if old is None and man_path.exists():
            log(tr("The last run's list was made by another version: every head is redone."))
    write_manifest(man_path, {"version": None, "files": {}})     # a run that stops partway leaves nothing trusted
    if old is None:
        shutil.rmtree(out / "meshes", ignore_errors=True)
    else:
        for t in (out / "meshes").rglob("*.tmp") if (out / "meshes").is_dir() else ():
            _remove(t)
    return old


def find_heads(g):
    """{rel: (origin, location)} of every winning FaceGen head."""
    return find_textures(g, lambda k: k.endswith(".nif"), folders=(FACEGEOM,), base=False)


def run(g, out, pynifly_dir=None, workers=None, full=False, dry_run=False, log=print):
    """Write every winning old-format FaceGen head again as SE, into the output mod `out`. Returns the counts
    (English keys)."""
    from concurrent.futures import ThreadPoolExecutor
    from integrum.parallel import default_workers, pmap
    t0 = time.time()
    out = Path(out)
    old = None if dry_run else open_output(out, full, log)
    found = find_heads(g)
    log(trn("{n} FaceGen head found.", "{n} FaceGen heads found.", len(found)).format(n=len(found)))
    prev = (old or {}).get("files", {})
    entries, check = {}, []
    for rel, (origin, loc) in sorted(found.items()):
        quick = _quick(loc)
        p = prev.get(rel)
        o = out / rel
        if p and p.get("quick") == quick and p.get("origin") == origin and (
                (o.is_file() and p.get("out") == _stamp(o)) if p.get("status") == "written" else not o.exists()):
            entries[rel] = dict(p, kept=True)
        else:
            check.append((rel, origin, loc, quick))

    def header(item):
        try:
            return kind_of(read_header(item[2]))
        except Exception:                             # noqa: BLE001  (process() says what's wrong with it)
            return "le"
    with ThreadPoolExecutor(max(1, min(8, (os.cpu_count() or 4)))) as ex:
        kinds = list(ex.map(header, check))
    todo = []
    for (rel, origin, loc, quick), kind in zip(check, kinds):
        if kind == "le":
            todo.append({"rel": rel, "loc": loc, "origin": origin, "quick": quick, "out": str(out / rel)})
        else:
            entries[rel] = {"origin": origin, "quick": quick, "status": "se" if kind == "se" else "skipped",
                            **({} if kind == "se" else {"reason": "other format"})}
    old_count = len(todo) + sum(1 for e in entries.values() if e.get("kept") and e["status"] == "written")
    log(trn("{n} of them is in Skyrim LE's format.", "{n} of them are in Skyrim LE's format.", old_count).format(
        n=old_count))

    if dry_run:
        by_mod = Counter(i["origin"] for i in todo)
        for e in entries.values():
            if e.get("kept") and e["status"] == "written":
                by_mod[e["origin"]] += 1
        for mod, n in by_mod.most_common():
            log(trn("  {n} head from {mod}", "  {n} heads from {mod}", n).format(n=n, mod=mod))
        log(tr("This was a dry run, so nothing was written."))
        return {"converted": 0, "old": old_count, "failed": 0}

    workers = default_workers() if workers is None else max(1, int(workers))
    if todo:
        log(trn("Converting {n} head…", "Converting {n} heads…", len(todo)).format(n=len(todo)))
    results = pmap(process, todo, workers=workers, init=_init, initargs=(pynifly_dir,),
                   progress=tr("Heads"), chunksize=4) if todo else []
    done = {item["rel"]: res for item, res in zip(todo, results)}
    for item in todo:
        res = done[item["rel"]]
        if res["status"] == "failed":
            continue                                  # not listed: tried again next time
        e = {"origin": item["origin"], "quick": item["quick"], **{k: v for k, v in res.items() if k != "rel"}}
        if res["status"] == "written":
            e["out"] = _stamp(item["out"])
        entries[item["rel"]] = e

    # outputs of heads the load order no longer has, or no longer has in the old format
    removed = 0
    for rel, p in prev.items():
        if done.get(rel, {}).get("status") == "failed":
            continue                                  # its old output stays until a run converts it again
        if p.get("status") in ("written", "stale") and entries.get(rel, {}).get("status") != "written" \
                and (out / rel).exists():
            if _remove(out / rel):
                removed += 1
            else:
                entries[rel] = {"status": "stale"}
                done[rel] = {"rel": rel, "status": "failed", "locked": True}
    _prune_empty(out / "meshes")
    counts = {"converted": sum(1 for r in done.values() if r["status"] == "written"),
              "kept": sum(1 for e in entries.values() if e.get("kept") and e["status"] == "written"),
              "removed": removed, "old": old_count,
              "failed": sum(1 for r in done.values() if r["status"] == "failed"),
              "skipped": Counter(e.get("reason", "?") for e in entries.values() if e["status"] == "skipped"),
              "by_mod": Counter(e["origin"] for e in entries.values() if e["status"] == "written")}
    for e in entries.values():
        e.pop("kept", None)
    write_manifest(out / MANIFEST, {"version": VERSION, "files": entries})
    report(counts, entries, time.time() - t0, log, done)
    return counts


def report(c, entries, seconds, log, done):
    log(trn("Converted {n} head to Skyrim SE's format.", "Converted {n} heads to Skyrim SE's format.",
            c["converted"]).format(n=c["converted"]))
    log(trn("Kept {n} head from the last run.", "Kept {n} heads from the last run.", c["kept"]).format(n=c["kept"]))
    if c["removed"]:
        log(trn("Removed {n} head whose NPC mod is gone or now has it in SE's format.",
                "Removed {n} heads whose NPC mods are gone or now have them in SE's format.", c["removed"]).format(
            n=c["removed"]))
    if c["by_mod"]:
        log(tr("The output's heads, by the mod or archive they come from:"))
        for mod, n in c["by_mod"].most_common():
            log(trn("  {n} head from {mod}", "  {n} heads from {mod}", n).format(n=n, mod=mod))
    n = c["skipped"].get("other format", 0)
    if n:
        log(trn("Left {n} head as it is, as it is neither Skyrim LE's nor SE's format.",
                "Left {n} heads as they are, as they are neither Skyrim LE's nor SE's format.", n).format(n=n))
    for rel, e in sorted(entries.items()):
        if e.get("status") == "skipped" and e.get("reason") == "unconvertible":
            log(tr("Left {file} as it is, as it can't be converted as it is: {why}").format(file=rel,
                                                                                         why=e.get("detail", "")))
    for r in done.values():
        if r.get("locked"):
            log(tr("Couldn't remove {file}, which is in use; the next run tries again.").format(file=r["rel"]))
        elif r["status"] == "failed":
            log(tr("Couldn't write {file}: {error}").format(file=r["rel"], error=r.get("detail", "")))
    log(tr("Done in {seconds:.0f} s.").format(seconds=seconds))


def parser(prog="corpus-omnia-cli oldheads"):
    ap = argparse.ArgumentParser(prog=prog, description=tr(
        "Finds every FaceGen head still in Skyrim LE's format, which SE draws torn (eyes in shards, an eye showing "
        "through the cheek), and writes it again in SE's format with nothing else changed. The heads go to their own "
        "output mod, which must win over the NPC mods; run PGPatcher again afterwards. Run it again after adding NPC "
        "mods; only what changed is redone."))
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--mo2", metavar=tr("FOLDER"), help=tr("The Mod Organizer 2 folder, the one that holds "
                                                            "ModOrganizer.ini."))
    src.add_argument("--data", metavar=tr("FOLDER"), help=tr("The game's Data folder, for Vortex or no mod "
                                                             "manager."))
    ap.add_argument("--profile", metavar=tr("NAME"), help=tr("The MO2 profile. Default: the one selected in MO2."))
    ap.add_argument("--out", metavar=tr("FOLDER"), help=tr("The output mod folder. Default with --mo2: <MO2>\\mods\\"
                                                           "Corpus Renovatum Old Heads."))
    ap.add_argument("--pynifly", help=tr("PyNifly's io_scene_nifly folder. Default: the copy that comes with the "
                                         "tool, else Blender's add-on."))
    ap.add_argument("--full", action="store_true", help=tr("Redo every head, ignoring what the last run kept."))
    ap.add_argument("--dry-run", action="store_true", help=tr("List the old-format heads by mod; nothing is "
                                                              "written."))
    ap.add_argument("--workers", type=int, default=None, help=tr("How many heads to work on at once. Default: every "
                                                                 "logical processor but two."))
    personal_use.add_flag(ap)
    return ap


def main(argv=None):
    a = parser().parse_args(argv)
    personal_use.require(a)
    import corpus_renovatum
    import gamefiles
    import heads
    import outdir
    try:
        pyn_dir = heads.load_pynifly(a.pynifly)
    except FileNotFoundError as e:
        print(str(e), file=sys.stderr)
        return 1
    try:
        probe = gamefiles.GameFiles(mo2=a.mo2, profile=a.profile, data=a.data)
    except (OSError, ValueError) as e:
        print(tr("This setup couldn't be read: {error}").format(error=e), file=sys.stderr)
        return 1
    out = Path(a.out) if a.out else outdir.default_output(probe.mods_dir if probe.manager == "mo2" else None,
                                                          OUTPUT_NAME)
    # the output itself, any other copy of it, and PGPatcher's output (made from the heads this step replaces) are
    # never read as sources
    pg = probe.generated_outputs(corpus_renovatum.PGPATCHER_MARKERS)
    skip = ({out.name} | set(probe.generated_outputs([MANIFEST])) | set(pg)) - {gamefiles.GAME_DATA}
    if gamefiles.GAME_DATA in pg:
        print(tr("PGPatcher's output was copied into the Data folder by hand, so its heads can't be told from the "
                 "originals; they are read as they are."), file=sys.stderr)
    g = gamefiles.GameFiles(mo2=a.mo2, profile=a.profile, data=a.data, exclude_mods=tuple(skip))
    if not a.dry_run:
        print(tr("Output: {folder}").format(folder=out))
    try:
        counts = run(g, out, pynifly_dir=pyn_dir, workers=a.workers, full=a.full, dry_run=a.dry_run)
    except RunStopped as e:
        print(str(e), file=sys.stderr)
        return 1
    if (not a.dry_run and g.manager == "mo2" and out.parent == Path(g.mods_dir)
            and not any(n == out.name for n, _ in g.enabled_roots)):
        print(tr("Enable the mod \"{name}\" in MO2, below every NPC mod and above Corpus Renovatum's output mod in "
                 "the left pane, so its heads win; then run PGPatcher again.").format(name=out.name))
    return PARTIAL if counts["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
