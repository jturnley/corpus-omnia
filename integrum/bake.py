"""The bake step: write each target's FaceGen NIF with the new face (SCOPE.md, step 5).

The NIF is rebuilt from the target's current one (same shapes in the same order, same head parts, textures and
skinning; the same root extra data, so HPH+'s SMP setup stays), with only vertex positions changed:
  - the head: the generated vertices;
  - head parts that sit on the skin (brows, hairline, beard, hair): moved with the skin under them, fading out over
    CONFORM_RADIUS from it, so long hair hanging free stays put;
  - eyes and mouth (teeth, tongue): moved as one piece by the average movement of the skin around them, so they keep
    their shape;
  - skin-tight parts (stubble, short beards, shaved heads, hairlines, brows; at least SKIN_TIGHT_SHARE of their
    vertices within SKIN_REACH of the skin): then lifted just enough that their triangles clear the skin. They are
    low-poly decals made for the low-poly vanilla head; on the rounder high-poly head their flat triangles cut into
    it and z-fight. Vertex and triangle layouts never change, so head-part TRI morphs still apply.
Head parts live in the head bone's space; they are brought into the head's frame through the skin-to-bone
transforms first, as Corpus Renovatum does. The FaceTint texture is left alone: the NIF names it, and it's whatever wins.
"""
import json
from pathlib import Path

import numpy as np

from .geometry import Surface, lift_clear
from .i18n import tr, trn
from .shared import hph

CONFORM_RADIUS = 2.0
RIGID_RADIUS = 4.0
RIGID = ("eye", "mouth", "teeth", "tongue")
SKIN_REACH = 0.3          # a vertex this close to the skin counts as sitting on it
SKIN_TIGHT_SHARE = 0.3    # a part with at least this share of such vertices is lifted clear of the skin: in the
                          # pilot, hairlines, stubble, short beards and brows had 34-100%, scalp hair and long beards
                          # 10-24%
SKIN_CLEARANCE = 0.01     # how far every point of a lifted part's triangles stays above the skin
SKIN_MAX_LIFT = 0.15      # no vertex is lifted further (chord sag on the HPH+ head is under 0.1)
NOT_RIGID = ("brows", "lash")    # "brows", not "brow": "MaleEyesHumanBrown" is an eye


def _is_rigid(name):
    n = name.lower()
    return any(k in n for k in RIGID) and not any(k in n for k in NOT_RIGID)


def skin_offsets(pts, old, new, tris, radius):
    """Movement of points `pts` with the skin under them, fading to nothing at `radius` from the skin."""
    heads = hph("heads")
    tri, bary, d = heads.closest_on_mesh(np.asarray(pts, dtype=float), old, tris)
    moved = ((new - old)[tris[tri]] * bary[..., None]).sum(axis=1)
    return moved * np.clip(1 - d / radius, 0, 1)[:, None]


def bake_one(src, dst, new_verts):
    """Write `dst`: FaceGen NIF `src` with its head (the shape with a FaceGen tint) given `new_verts`."""
    heads = hph("heads")
    P = heads.pynifly
    nif = P.NifFile(str(src))
    head = next((s for s in nif.shapes if (s.textures or {}).get("FacegenDetail")), None)
    if head is None:
        raise ValueError("no head shape")
    old = np.asarray(head.verts, dtype=float)
    new = np.asarray(new_verts, dtype=float).reshape(-1, 3)
    if old.shape != new.shape:
        raise ValueError(f"head has {len(old)} vertices, the new face {len(new)}")
    T = np.asarray(head.tris, dtype=np.int64)
    hx = heads._bone_xf(head)
    root_extra = []
    for ed in nif.rootNode.extra_data():
        if type(ed) is not P.NiStringExtraData:
            raise ValueError(f"root has {type(ed).__name__} extra data; not rebuilt")
        root_extra.append((ed.name, ed.string_data))
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    out = P.NifFile()
    out.initialize("SKYRIMSE", str(dst), root_type=type(nif.rootNode).__name__, root_name=nif.rootNode.name)
    out.rootNode.flags = nif.rootNode.flags
    made = {nif.rootNode.name: out.rootNode}
    for nid, n in sorted(nif.node_ids.items()):
        if nid and type(n) is P.NiNode:
            made[n.name] = out.add_node(n.name, n.transform, made[n.parent.name])
    moves, lifts = {}, {}
    surface = Surface(new, T)
    for s in nif.shapes:
        parent = made[s.parent.name]
        if s.name == head.name:
            heads.copy_shape(out, s, parent, verts=[tuple(v) for v in new])
            continue
        sx = heads._bone_xf(s)
        if sx is None or hx is None:
            heads.copy_shape(out, s, parent)
            moves[s.name] = 0.0
            continue
        pts = hx.from_bone(sx.to_bone(s.verts))                  # into the head's frame
        if _is_rigid(s.name):
            off = skin_offsets(pts, old, new, T, RIGID_RADIUS)
            w = np.linalg.norm(off, axis=1) > 0
            shift = off[w].mean(axis=0) if w.any() else np.zeros(3)
            moved = pts + shift
        else:
            moved = pts + skin_offsets(pts, old, new, T, CONFORM_RADIUS)
            if (np.abs(surface.closest(moved)[3]) < SKIN_REACH).mean() >= SKIN_TIGHT_SHARE:
                moved, lift = lift_clear(moved, s.tris, surface, clearance=SKIN_CLEARANCE, reach=SKIN_REACH,
                                         max_lift=SKIN_MAX_LIFT)
                lifts[s.name] = {"max": float(lift.max()), "p95": float(np.percentile(lift[lift > 0], 95))
                                 if (lift > 0).any() else 0.0, "share": float((lift > 0).mean())}
        moves[s.name] = float(np.linalg.norm(moved - pts, axis=1).max())
        heads.copy_shape(out, s, parent, verts=[tuple(v) for v in sx.from_bone(hx.to_bone(moved))])
    for name, value in root_extra:
        P.NiStringExtraData.New(out, name=name, string_value=value, parent=out.rootNode)
    out.save()
    return {"head": head.name, "head_move": float(np.linalg.norm(new - old, axis=1).max()), "parts": moves,
            "lifted": lifts}


def _bake_task(task):
    """One head for run(); runs in a worker. Returns the bake.json entry."""
    t, src, dst, verts = task
    try:
        if src is None:
            raise FileNotFoundError(t["file"])
        info = bake_one(Path(src), Path(dst), np.load(verts))
        return {**t, **info, "src": src}
    except Exception as e:  # noqa: BLE001 (report and go on)
        return {**t, "error": str(e)}


MARKER = "CorpusIntegrum.json"      # in the output folder's root: survey passes over the heads in a folder with it
PENDING = "bake.pending.json"       # in the work folder while a bake runs: the heads it may have written


LEGACY_WINDOW_NS = 24 * 3600 * 10**9    # a bake.json from before stamps: its heads were written within this of it


def _owned(path, rec, prev_time, pending=None, pending_time=None):
    """Whether a head an earlier bake recorded (`rec`: its bake.json entry) is still as that bake left it: its
    recorded stamp; else (a bake.json from before stamps) written in the day before that bake.json, not after (a head
    copied over it from elsewhere keeps an older or newer time); or, for a head a stopped bake may have written
    (`pending`: {path: its stamp before that bake}), changed since that bake started."""
    from .fingerprint import norm, same_file, stamp
    if pending and norm(path) in pending and pending_time is not None:
        now = stamp(path)
        if now is not None and now != pending[norm(path)] and now[1] >= pending_time:
            return True
    if rec.get("out_stamp") is not None:
        return same_file(path, rec["out_stamp"])
    if prev_time is None or not rec:
        return False
    return prev_time - LEGACY_WINDOW_NS <= path.stat().st_mtime_ns <= prev_time


def is_ours(folder, prev):
    """Whether `folder` holds only Corpus Integrum's output: it is missing or empty, has MARKER, or (the folder the
    last bake wrote to, from before the marker) holds nothing but the heads that bake recorded and MO2's meta.ini.
    Only such a folder gets MARKER, so survey never passes over another mod's heads."""
    from .fingerprint import norm
    folder = Path(folder)
    if not folder.is_dir() or (folder / MARKER).is_file():
        return True
    files = [p for p in folder.rglob("*") if p.is_file()]
    if not files:
        return True
    if not prev or not prev.get("out") or norm(prev["out"]) != norm(folder):
        return False
    listed = {norm(folder / r["file"]) for r in [*prev.get("results", []), *prev.get("leftovers", [])]
              if r.get("file")}
    return all(norm(p) in listed or p.name.lower() == "meta.ini" for p in files)


def _leftovers(prev, out_mod, current, prev_time=None, pending=None, pending_time=None):
    """The heads an earlier run baked into `out_mod` that this run doesn't (prev: that run's bake.json, with its
    "leftovers" it couldn't delete; `pending`: heads a stopped bake may have written): (files to delete, files left
    alone because they changed after that run). Only files those records list are considered, so nothing else in the
    folder is ever touched."""
    from .fingerprint import norm
    if not prev or not prev.get("out") or norm(prev["out"]) != norm(out_mod):
        prev = {"results": []}
    recs = {}
    for r in [*prev.get("results", []), *prev.get("leftovers", [])]:
        if r.get("file") and ("error" not in r or r.get("out_stamp") is not None):
            recs[norm(Path(out_mod) / r["file"])] = (Path(out_mod) / r["file"], r)
    root = norm(out_mod) + "\\"
    for p in pending or {}:                       # only this folder's: another folder's heads are left as they are
        if p.startswith(root):
            recs.setdefault(p, (Path(p), {}))
    delete, changed = [], []
    for key, (path, r) in sorted(recs.items()):
        if key in current or not path.is_file():
            continue
        (delete if _owned(path, r, prev_time, pending, pending_time) else changed).append(path)
    return delete, changed


def _remove(paths, root):
    """Delete `paths`, then every folder under `root` they leave empty. Returns the paths that couldn't be deleted
    (open in another program, read-only), which are kept to try again next run."""
    root = Path(root).resolve()
    failed = []
    for p in paths:
        try:
            p.unlink()
        except OSError:
            failed.append(p)
            continue
        d = p.parent.resolve()
        try:
            while d != root and root in d.parents and not any(d.iterdir()):
                d.rmdir()
                d = d.parent
        except OSError:
            pass
    return failed


def run(args):
    """Bake every generated face into its NPC's FaceGen NIF under the output folder (--out). A head whose inputs
    haven't changed since the last bake (the generated face, the NIF it is built from, BAKE_VERSION) and whose file
    is still as that run left it is kept, unless --rebuild-all. Heads an earlier run baked into the same folder that
    this run doesn't are deleted, unless their file changed after that run; no other file is touched. The folder gets
    MARKER, so survey never mistakes these heads for another mod's."""
    from .fingerprint import BAKE_VERSION, array_digest, digest, norm, same_file, stamp
    from .parallel import pmap
    work = Path(args.work).resolve()
    gen = json.loads((work / "generate" / "generate.json").read_text(encoding="utf-8"))
    out_mod = (Path(args.out) if args.out else work / "Corpus Integrum Output").resolve()
    rebuild = getattr(args, "rebuild_all", False)
    try:
        prev = json.loads((work / "bake.json").read_text(encoding="utf-8"))
        prev_time = (work / "bake.json").stat().st_mtime_ns
    except (OSError, ValueError):
        prev, prev_time = None, None
    try:                                          # a bake stopped before it recorded what it wrote
        pending = {norm(p): (list(s) if s else None)
                   for p, s in json.loads((work / PENDING).read_text(encoding="utf-8")).items()}
        pending_time = (work / PENDING).stat().st_mtime_ns
    except (OSError, ValueError, TypeError, AttributeError):
        pending, pending_time = {}, None
    old = {}
    if prev and prev.get("out") and norm(prev["out"]) == norm(out_mod):
        old = {norm(Path(out_mod) / r["file"]): r for r in prev.get("results", []) if r.get("file")}
    g = None
    slots, tasks, kept = [], [], 0
    for t in gen["targets"]:
        if not t.get("src") and g is None:       # the game's files only when a target doesn't name its head
            from .shared import game_files, source_key
            hph("gamefiles")
            g = game_files(source_key(args))
        src = Path(t["src"]) if t.get("src") else g.find(t["file"])
        dst = out_mod / t["file"]
        verts = work / "generate" / t["verts"]
        vd = t.get("verts_digest") if same_file(verts, t.get("verts_stamp")) else None
        vd = vd or array_digest({"verts": np.load(verts)})          # a face rewritten after generate.json
        key = digest("bake", BAKE_VERSION, vd, str(src) if src else None, stamp(src) if src else None)
        o = old.get(norm(dst))
        if (not rebuild and src and o and "error" not in o and o.get("key") == key and norm(dst) not in pending
                and same_file(dst, o.get("out_stamp"))):
            slots.append({**o, **t, "src": str(src), "key": key, "out_stamp": o["out_stamp"]})
            kept += 1
        else:
            slots.append(len(tasks))
            tasks.append(((t, str(src) if src else None, str(dst), str(verts)), key, dst, o))
    marked = is_ours(out_mod, prev)
    out_mod.mkdir(parents=True, exist_ok=True)
    if marked:
        (out_mod / MARKER).write_text(json.dumps({"made_by": "Corpus Integrum",
                                                  "heads": "the FaceGen heads bake.json lists"}, indent=1),
                                      encoding="utf-8")
    still = {p: s for p, s in pending.items() if p.startswith(norm(out_mod) + "\\")}
    (work / PENDING).write_text(json.dumps({**still, **{norm(dst): stamp(dst) for _, _, dst, _ in tasks}}),
                                encoding="utf-8")
    made = pmap(_bake_task, [task for task, _, _, _ in tasks], getattr(args, "workers", None),
                progress=tr("Baking heads"))
    for r, (_, key, dst, o) in zip(made, tasks):
        if "error" not in r:
            r["key"], r["out_stamp"] = key, stamp(dst)
        elif o and dst.is_file() and _owned(dst, o, prev_time, pending, pending_time):
            r["out_stamp"] = stamp(dst)          # its earlier head is still there: tracked, so it can go later
    results = [s if isinstance(s, dict) else made[s] for s in slots]
    delete, changed = _leftovers(prev, out_mod, {norm(out_mod / t["file"]) for t in gen["targets"]}, prev_time,
                                 pending, pending_time)
    stuck = _remove(delete, out_mod)
    failed = sum(1 for r in results if "error" in r)
    leftovers = [{"file": str(p.relative_to(out_mod)), "out_stamp": stamp(p)} for p in stuck
                 if norm(p).startswith(norm(out_mod) + "\\")]
    (work / "bake.json").write_text(json.dumps({"out": str(out_mod), "results": results, "leftovers": leftovers},
                                               indent=1), encoding="utf-8")
    (work / PENDING).unlink(missing_ok=True)
    print(trn("Baked {n} head into {out}.", "Baked {n} heads into {out}.", len(results) - failed).format(
        n=len(results) - failed, out=out_mod))
    if kept:
        print(trn("{n} of them was kept from the last bake, since nothing it is made from changed.",
                  "{n} of them were kept from the last bake, since nothing they are made from changed.",
                  kept).format(n=kept))
    gone = len(delete) - len(stuck)
    if gone:
        print(trn("Deleted {n} head an earlier run baked for an NPC that is no longer a target.",
                  "Deleted {n} heads an earlier run baked for NPCs that are no longer targets.",
                  gone).format(n=gone))
    if stuck:
        print(trn("Couldn't delete {n} head an earlier run baked (it may be open in another program); the next "
                  "bake tries again.",
                  "Couldn't delete {n} heads an earlier run baked (they may be open in another program); the next "
                  "bake tries again.", len(stuck)).format(n=len(stuck)))
    if changed:
        print(trn("Left {n} head an earlier run baked in place, since it changed after that run.",
                  "Left {n} heads an earlier run baked in place, since they changed after that run.",
                  len(changed)).format(n=len(changed)))
    if not marked:
        print(tr("{out} already held other files, so it isn't marked as Corpus Integrum's output: survey counts its "
                 "heads as another mod's. Bake into a folder of its own.").format(out=out_mod))
    if prev and prev.get("out") and norm(prev["out"]) != norm(out_mod):
        print(tr("The last bake wrote to {old}; its heads there are left as they are.").format(old=prev["out"]))
    if failed:
        print(trn("{n} head failed; see bake.json.", "{n} heads failed; see bake.json.", failed).format(n=failed))
