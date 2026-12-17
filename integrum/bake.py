"""The bake step: write each target's FaceGen NIF with the new face (SCOPE.md, step 5).

The NIF is rebuilt from the target's current one (same shapes in the same order, same head parts, textures and
skinning; the same root extra data, so HPH+'s SMP setup stays), with only vertex positions changed:
  - the head: the generated vertices, except at the neck: the open edge where the body joins keeps the source
    head's positions, and the generated face fades into them over NECK_BLEND up the neck (pin_neck). The source head
    meets the body's neck exactly at the NPC's weight; a generated neck edge doesn't (the mapping predicts it like
    any other vertex, and its weight effect comes out a little short), and the gap showed as a dark line;
  - head parts that sit on the skin (brows, hairline, beard, hair): moved with the skin under them, fading out over
    CONFORM_RADIUS from it, so long hair hanging free stays put;
  - eyes: each eye moved as one piece, every eye shape on its side together (_eye_shifts, fit_eye), so it sits in its lids as it did before: the same depth under the
    skin around it. Moving them by the skin's average movement nearby, as before, left women's eyes bulging out of
    lids that had sunk back more than the cheeks and brow around them. The lids then go with their eye (pin_lids):
    the head's skin within EYE_PIN of an eye moves by that eye's own shift, so the lid opening keeps the shape it had
    on the source head, fading to the generated face over EYE_PIN_BLEND. The generated lid openings came out ragged
    (an upper lid folding over itself here and there), and the eyeball showed through at the corners in game as pale
    wedges. The eyes' shape is the source head's; the new face decides where they sit;
  - mouth (teeth, tongue): moved as one piece by the average movement of the skin around it, so it keeps its shape;
  - skin-tight parts (stubble, short beards, shaved heads, hairlines, brows; at least SKIN_TIGHT_SHARE of their
    vertices within SKIN_REACH of the skin): then lifted just enough that their triangles clear the skin. They are
    low-poly decals made for the low-poly vanilla head; on the rounder high-poly head their flat triangles cut into
    it and z-fight. Vertex and triangle layouts never change, so head-part TRI morphs still apply.
Head parts live in the head bone's space; they are brought into the head's frame through the skin-to-bone
transforms first, as Corpus Renovatum does. The FaceTint texture is left alone: the NIF names it, and it's whatever wins.
"""
import json
from collections import Counter
from pathlib import Path

import numpy as np

from .geometry import Surface, lift_clear
from .i18n import tr, trn
from . import skin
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
EYE_REACH = 0.8           # eye vertices this close to the skin (the lids over them) decide where an eye sits
EYE_MAX_FIT = 1.0         # an eye is moved no further than this from where the skin around it took it
EYE_ROUNDS = 6
EYE_PIN = 0.8             # head vertices this close to an eye (its lids) move with it, keeping the source lid shape
EYE_PIN_BLEND = 1.5       # ... fading to the generated face over this distance beyond
NECK_BLEND = 2.0          # the generated face fades into the source head's neck edge over this distance up the neck
NECK_WELD = 1e-3          # vertices this close together are one point (UV seam copies) when finding the open edge


def neck_edge(verts, tris):
    """Indices of the vertices on the head's open edge at the neck (every copy of each point): the loop of
    boundary edges, after welding coincident vertices, that holds the lowest boundary point."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    V = np.asarray(verts, dtype=float)
    key = np.unique(np.round(V / NECK_WELD).astype(np.int64), axis=0, return_inverse=True)[1].ravel()
    t = key[np.asarray(tris, dtype=np.int64)]
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    e = e[e[:, 0] != e[:, 1]]
    edges, count = np.unique(e, axis=0, return_counts=True)
    b = edges[count == 1]
    if not len(b):
        return np.zeros(0, dtype=np.int64)
    n = int(key.max()) + 1
    g = coo_matrix((np.ones(len(b)), (b[:, 0], b[:, 1])), shape=(n, n))
    _, comp = connected_components(g, directed=False)
    on_edge = np.unique(b)
    z = np.full(n, np.inf)
    np.minimum.at(z, key, V[:, 2])
    neck = comp[on_edge[np.argmin(z[on_edge])]]
    points = on_edge[comp[on_edge] == neck]
    return np.flatnonzero(np.isin(key, points))


def pin_neck(old, new, tris, radius=NECK_BLEND):
    """`new` with its neck edge put back on `old`'s, fading to `new` unchanged at `radius` from that edge
    (smoothstep, so there's no crease). Returns the head and the largest move at the edge."""
    from scipy.spatial import cKDTree
    old = np.asarray(old, dtype=float)
    new = np.asarray(new, dtype=float)
    ring = neck_edge(old, tris)
    if not len(ring):
        return new, 0.0
    d = cKDTree(old[ring]).query(old)[0]
    f = np.clip(1 - d / radius, 0, 1)
    f = f * f * (3 - 2 * f)
    pinned = new + f[:, None] * (old - new)
    return pinned, float(np.linalg.norm(old[ring] - new[ring], axis=1).max())


def pin_lids(old, new, sides, shifts, inner=EYE_PIN, blend=EYE_PIN_BLEND):
    """`new` with the skin around each eye moved by that eye's shift from where it was on the source head `old`:
    fully within `inner` of the eye's points `sides[i]` (the source head's frame), fading to `new` unchanged at
    `inner + blend` (smoothstep). A vertex near both eyes follows the nearer. Returns the head and the largest
    change made."""
    from scipy.spatial import cKDTree
    old = np.asarray(old, dtype=float)
    new = np.asarray(new, dtype=float)
    out, best = new.copy(), np.full(len(old), np.inf)
    for pts, shift in zip(sides, shifts):
        if not len(pts):
            continue
        d = cKDTree(np.asarray(pts, dtype=float)).query(old)[0]
        f = np.clip(1 - (d - inner) / blend, 0, 1)
        f = f * f * (3 - 2 * f)
        mine = (d < best) & (f > 0)
        out[mine] = new[mine] + f[mine, None] * (old[mine] + shift - new[mine])
        best = np.minimum(best, d)
    return out, float(np.linalg.norm(out - new, axis=1).max()) if len(out) else 0.0


def _is_eye(name):
    return _is_rigid(name) and "eye" in name.lower()


def _crosses_middle(pts, tris):
    """Whether a shape has a triangle with corners on both sides of the face's middle (x = 0)."""
    tris = np.asarray(tris, dtype=np.int64)
    if not len(tris):
        return False
    side = np.asarray(pts)[:, 0] < 0
    s = side[tris]
    return bool((s.any(axis=1) & ~s.all(axis=1)).any())


def _eye_shifts(nif, hx, heads, old, new, T, surface):
    """([right eye's shift, left eye's shift] in the head's frame, [their points]): every eye shape's vertices on that
    side together (eyeball, cornea, shadow and other shells of one eye), fitted once with fit_eye, so the layers of an
    eye move as one."""
    from .geometry import Surface
    sides = ([], [])
    for s in nif.shapes:
        sx = heads._bone_xf(s)
        if not _is_eye(s.name) or sx is None or hx is None:
            continue
        pts = hx.from_bone(sx.to_bone(s.verts))
        sides[0].append(pts[pts[:, 0] < 0])
        sides[1].append(pts[pts[:, 0] >= 0])
    out, before, points = [], None, []
    for parts in sides:
        pts = np.concatenate(parts) if parts else np.zeros((0, 3))
        points.append(pts)
        if not len(pts):
            out.append(np.zeros(3))
            continue
        off = skin_offsets(pts, old, new, T, RIGID_RADIUS)
        w = np.linalg.norm(off, axis=1) > 0
        before = before or Surface(old, T)
        out.append(fit_eye(pts, before, surface, off[w].mean(axis=0) if w.any() else np.zeros(3)))
    return out, points


def fit_eye(pts, old_surface, new_surface, start):
    """The shift that puts eye `pts` (one eye, head frame) as deep under the new skin as it was under the old: least
    squares over the vertices near the lids (Gauss-Newton on the signed distance), starting from `start` and held
    near it. Returns `start` when no vertex is near the skin."""
    d_old = old_surface.closest(pts)[3]
    near = np.abs(d_old) < EYE_REACH
    if near.sum() < 4:
        return start
    p, want = pts[near], d_old[near]
    t = np.array(start, dtype=float)
    for _ in range(EYE_ROUNDS):
        _, face, _, d = new_surface.closest(p + t)
        N = new_surface.normals[face]
        A = N.T @ N + 1e-3 * len(p) * np.eye(3)
        step = np.linalg.solve(A, N.T @ (want - d) - 1e-3 * len(p) * (t - start))
        t = t + step
        if np.linalg.norm(step) < 1e-4:
            break
    off = t - start
    n = np.linalg.norm(off)
    return start + (off * (EYE_MAX_FIT / n) if n > EYE_MAX_FIT else off)


def _is_rigid(name):
    n = name.lower()
    return any(k in n for k in RIGID) and not any(k in n for k in NOT_RIGID)


def skin_offsets(pts, old, new, tris, radius):
    """Movement of points `pts` with the skin under them, fading to nothing at `radius` from the skin."""
    heads = hph("heads")
    tri, bary, d = heads.closest_on_mesh(np.asarray(pts, dtype=float), old, tris)
    moved = ((new - old)[tris[tri]] * bary[..., None]).sum(axis=1)
    return moved * np.clip(1 - d / radius, 0, 1)[:, None]


def bake_one(src, dst, new_verts, textures=None):
    """Write `dst`: FaceGen NIF `src` with its head (the shape with a FaceGen tint) given `new_verts`, and with
    `textures` ({slot: path}, from skin.choose) in those texture slots of the head."""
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
    new, neck_fix = pin_neck(old, new, T)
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
    eye_shift, eye_pts = _eye_shifts(nif, hx, heads, old, new, T, surface)
    new, lid_fix = pin_lids(old, new, eye_pts, eye_shift)
    surface = Surface(new, T)                                      # the skin the other parts follow
    for s in nif.shapes:
        parent = made[s.parent.name]
        if s.name == head.name:
            heads.copy_shape(out, s, parent, verts=[tuple(v) for v in new], textures=textures)
            continue
        sx = heads._bone_xf(s)
        if sx is None or hx is None:
            heads.copy_shape(out, s, parent)
            moves[s.name] = 0.0
            continue
        pts = hx.from_bone(sx.to_bone(s.verts))                  # into the head's frame
        if _is_eye(s.name):
            moved = np.array(pts, dtype=float)
            if _crosses_middle(pts, s.tris):                       # one piece over both eyes: moved whole
                moved += (eye_shift[0] + eye_shift[1]) / 2
            else:
                left = pts[:, 0] < 0
                moved[left] += eye_shift[0]
                moved[~left] += eye_shift[1]
        elif _is_rigid(s.name):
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
    return {"head": head.name, "head_move": float(np.linalg.norm(new - old, axis=1).max()), "neck_fix": neck_fix,
            "lid_fix": lid_fix,
            "parts": moves, "lifted": lifts}


def _bake_task(task):
    """One head for run(); runs in a worker. Returns the bake.json entry."""
    t, src, dst, verts, textures = task
    try:
        if src is None:
            raise FileNotFoundError(t["file"])
        info = bake_one(Path(src), Path(dst), np.load(verts), textures)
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
    if prev.get("skin_ini"):
        listed.add(norm(folder / prev["skin_ini"]["file"]))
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


def _game(args):
    from .shared import game_files, source_key
    hph("gamefiles")
    return game_files(source_key(args))


def _skin_plan(args, work, g, choice):
    """(mod, its skins by race and sex, every NPC, whether RSV is active) for --skin `choice` (skin.py)."""
    from .records import load_npcs
    try:
        heads = skin.corpus_heads(work / "corpus")
    except OSError:
        raise SystemExit(tr("Choosing a skin needs the corpus: run the corpus step first."))
    except skin.OldCorpus:
        raise SystemExit(tr("The corpus was made by an older version, which didn't record each head's file. Run "
                            "the corpus step again, then bake."))
    mod = skin.contributor(heads, choice)
    if mod is None:
        raise SystemExit(tr("{mod} gave the corpus no heads. Name a corpus mod, or use largest for the one with the "
                            "most heads.").format(mod=choice))
    from .records import HEAD_SLOTS, skin_armor_slots
    workers = getattr(args, "workers", None)
    npcs = load_npcs(g, workers)
    worn = {npcs[skin.npc_key(f)].skin for f, *_ in heads[mod] if skin.npc_key(f) in npcs} - {""}
    slots = skin_armor_slots(g.plugins, sorted(worn), workers)
    usable = lambda form: form in slots and not slots[form] & set(HEAD_SLOTS)    # noqa: E731
    rsv = any(n.lower() == skin.RSV_PLUGIN.lower() for n, _ in g.plugins)
    skins = skin.plan(heads[mod], npcs, usable, skin.rsv_ignored(g) if rsv else None, workers)
    return mod, skins, npcs, rsv


def _write_skin_ini(out_mod, prev, text, pending=None, pending_time=None):
    """Write (or, with no `text`, remove) the skin INI in `out_mod`; its bake.json entry, or None. Ours: the INI the
    last bake recorded, unchanged, or one a stopped bake wrote (`pending`, as for heads). An INI that changed after
    the bake that wrote it is left alone and the next bake doesn't count it as its own; one that can't be deleted
    stays recorded, to try again."""
    from .fingerprint import norm, stamp
    path = out_mod / skin.INI_REL
    rec = (prev or {}).get("skin_ini") if prev and prev.get("out") and norm(prev["out"]) == norm(out_mod) else None
    ours = path.is_file() and _owned(path, rec or {}, None, pending, pending_time)
    if not text:
        if ours:
            if _remove([path], out_mod):
                return {"file": str(skin.INI_REL), "out_stamp": stamp(path)}
        elif path.is_file():
            print(tr("Left {file} in place: it changed after the bake that wrote it.").format(file=path))
        return None
    if path.is_file() and not ours:
        print(tr("Left {file} in place: it changed after the bake that wrote it. Delete it to have bake write it "
                 "again.").format(file=path))
        return None
    if not (path.is_file() and path.read_text(encoding="utf-8") == text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\r\n")
    return {"file": str(skin.INI_REL), "out_stamp": stamp(path)}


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
    choice = (getattr(args, "skin", None) or skin.OWN).strip()
    if choice.lower() in (skin.OWN, skin.LARGEST):
        choice = choice.lower()
    if choice != skin.OWN:
        g = _game(args)
        mod, skins, npcs, rsv = _skin_plan(args, work, g, choice)
    why, bodies = Counter(), {}
    slots, tasks, kept = [], [], 0
    for t in gen["targets"]:
        if not t.get("src") and g is None:       # the game's files only when a target doesn't name its head
            g = _game(args)
        textures = None
        if choice != skin.OWN:
            textures, body, reason = skin.choose(t, skins, npcs)
            why[reason] += 1
            if body:
                bodies[t["form"]] = body
        src = Path(t["src"]) if t.get("src") else g.find(t["file"])
        dst = out_mod / t["file"]
        verts = work / "generate" / t["verts"]
        vd = t.get("verts_digest") if same_file(verts, t.get("verts_stamp")) else None
        vd = vd or array_digest({"verts": np.load(verts)})          # a face rewritten after generate.json
        key = digest("bake", BAKE_VERSION, vd, str(src) if src else None, stamp(src) if src else None,
                     [skin.SKIN_VERSION, sorted(textures.items())] if textures else None)
        o = old.get(norm(dst))
        if (not rebuild and src and o and "error" not in o and o.get("key") == key and norm(dst) not in pending
                and same_file(dst, o.get("out_stamp"))):
            slots.append({**o, **t, "src": str(src), "key": key, "out_stamp": o["out_stamp"]})
            kept += 1
        else:
            slots.append(len(tasks))
            tasks.append(((t, str(src) if src else None, str(dst), str(verts), textures), key, dst, o))
    marked = is_ours(out_mod, prev)
    out_mod.mkdir(parents=True, exist_ok=True)
    if marked:
        (out_mod / MARKER).write_text(json.dumps({"made_by": "Corpus Integrum",
                                                  "heads": "the FaceGen heads bake.json lists"}, indent=1),
                                      encoding="utf-8")
    still = {p: s for p, s in pending.items() if p.startswith(norm(out_mod) + "\\")}
    ini_path = out_mod / skin.INI_REL
    (work / PENDING).write_text(json.dumps({**still, **{norm(dst): stamp(dst) for _, _, dst, _ in tasks},
                                            norm(ini_path): stamp(ini_path)}), encoding="utf-8")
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
    reskinned = sorted((r["form"], bodies[r["form"]]) for r in results     # a head that failed keeps its body
                       if "error" not in r and r.get("form") in bodies)
    ini = _write_skin_ini(out_mod, prev, skin.ini_text(mod, reskinned, rsv) if choice != skin.OWN else "",
                          pending, pending_time)
    stuck = _remove(delete, out_mod)
    failed = sum(1 for r in results if "error" in r)
    leftovers = [{"file": str(p.relative_to(out_mod)), "out_stamp": stamp(p)} for p in stuck
                 if norm(p).startswith(norm(out_mod) + "\\")]
    (work / "bake.json").write_text(json.dumps({"out": str(out_mod), "results": results, "leftovers": leftovers,
                                                "skin": choice, "skin_ini": ini}, indent=1), encoding="utf-8")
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
    if choice != skin.OWN:
        why["skin"] = len(reskinned)                 # those whose head baked
        skin.report(why, mod, rsv, out_mod / skin.INI_REL)
    if not marked:
        print(tr("{out} already held other files, so it isn't marked as Corpus Integrum's output: survey counts its "
                 "heads as another mod's. Bake into a folder of its own.").format(out=out_mod))
    if prev and prev.get("out") and norm(prev["out"]) != norm(out_mod):
        print(tr("The last bake wrote to {old}; its heads there are left as they are.").format(old=prev["out"]))
    if failed:
        print(trn("{n} head failed; see bake.json.", "{n} heads failed; see bake.json.", failed).format(n=failed))
