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
transforms first, as Corpus Renovatum does. Each generated NPC also gets a FaceGen tint in the corpus's style, on its
own skin tone, at the path the NIF names (tints.py); --tints own leaves the tints as whatever wins.
An NPC on UBE's head gets the same face carried onto it, and its tint redrawn on UBE's layout (ube.py).
"""
import json
from collections import Counter
from pathlib import Path

import numpy as np

from .geometry import Surface, lift_clear
from .i18n import tr, trn
from . import skin
from .shared import hph, is_ube_output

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


SOCKET_RES = 0.02        # the grid the eyes' outline is drawn on, in head units
SOCKET_DEPTH = 0.05      # skin up to this far in front of the eyeball's surface still counts as behind it
SOCKET_FACING = 0.0      # socket skin faces the eye's centre: the cosine between its normal and the way out from there


def eye_sockets(head, tris, eyes):
    """Per head vertex, 1 for the skin inside an eye socket, else 0: the skin within an eye's outline seen from the
    front that lies behind that eye's surface (or less than SOCKET_DEPTH in front of it), facing in towards the eye's
    centre (lids, temples and the skin over the eye face away from it), and no further back than the eye. All in the
    head bone's frame (+y forward); `eyes`: [(points, tris)] of the eye shapes, after bake moved them."""
    from scipy import ndimage
    from .render import _normals, rasterize
    H = np.asarray(head, dtype=float)
    T = np.asarray(tris, dtype=np.int64)
    out = np.zeros(len(H))
    if not eyes:
        return out
    E = np.concatenate([np.asarray(p, dtype=float) for p, _ in eyes])
    offs = np.cumsum([0] + [len(p) for p, _ in eyes])
    ET = np.concatenate([np.asarray(t, dtype=np.int64) + o for (_, t), o in zip(eyes, offs)])
    N = _normals(H, T)
    for side in (E[:, 0] < 0, E[:, 0] >= 0):
        if not side.any():
            continue
        P = E[side]
        keep = side[ET].all(axis=1)
        idx = np.full(len(E), -1)
        idx[np.flatnonzero(side)] = np.arange(side.sum())
        PT = idx[ET[keep]]
        lo = P[:, [0, 2]].min(0) - SOCKET_RES
        n = int(np.ceil((P[:, [0, 2]].max(0) - lo).max() / SOCKET_RES)) + 2
        front, hit = rasterize((P[:, 0] - lo[0]) / SOCKET_RES, (P[:, 2] - lo[1]) / SOCKET_RES, P[:, 1], P[:, 1], PT, n)
        hit = ndimage.binary_closing(hit)                    # cracks between the eye's pieces
        gx = np.rint((H[:, 0] - lo[0]) / SOCKET_RES).astype(int)
        gz = np.rint((H[:, 2] - lo[1]) / SOCKET_RES).astype(int)
        on = (gx >= 0) & (gx < n) & (gz >= 0) & (gz < n)
        inside = np.zeros(len(H), dtype=bool)
        inside[on] = hit[gz[on], gx[on]] & (H[on, 1] < front[gz[on], gx[on]] + SOCKET_DEPTH)
        d = H - P.mean(axis=0)
        facing = (N * d).sum(axis=1) / np.maximum(np.linalg.norm(d, axis=1), 1e-9)
        out[inside & (facing < SOCKET_FACING) & (H[:, 1] > P[:, 1].min() - 0.2)] = 1.0
    return out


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
    moves, lifts, eyes = {}, {}, []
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
            eyes.append((hx.to_bone(moved), np.asarray(s.tris, dtype=np.int64)))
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
    socket = None
    if hx is not None and eyes and getattr(head, "uvs", None) is not None and len(head.uvs) == len(new):
        socket = (np.asarray(head.uvs, dtype=float), T, eye_sockets(hx.to_bone(new), T, eyes))
    return {"head": head.name, "head_move": float(np.linalg.norm(new - old, axis=1).max()), "neck_fix": neck_fix,
            "lid_fix": lid_fix,
            "parts": moves, "lifted": lifts, "_socket": socket}


def _bake_task(task):
    """One head for run(); runs in a worker. Returns the bake.json entry. `tint`: (the NPC's own tint, its race and
    sex's donor pools, where the new one goes, its path in the output folder, its kind as its record gives it or None,
    ube.Warps for an NPC on UBE's head or None) or None."""
    t, src, dst, verts, textures, tint = task
    try:
        if src is None:
            raise FileNotFoundError(t["file"])
        from .ube import on_target
        info = bake_one(Path(src), Path(dst), on_target(t, np.load(verts)), textures)
        socket = info.pop("_socket", None)                 # arrays for the tint, not for bake.json
        if tint:                                   # a tint that fails leaves the NPC its own; the head stands
            from .tints import write_tint
            own, pools, tdst, rel, kind, warps = tint
            try:
                size, donor, kind = write_tint(t["form"], own, pools, tdst, socket, kind,
                                               warps.redraw if warps else None)
            except Exception as e:  # noqa: BLE001 (report and go on)
                info["tint_error"] = str(e)
            else:
                info["tint_kind"] = kind
                if size:
                    info.update(tint_file=rel, tint_size=size, tint_donor=donor)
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


def _files(prev):
    """The file records a bake.json lists: each head, each tint it wrote ("tint_file", "tint_stamp") and the
    leftovers it couldn't delete; every one as {"file", "out_stamp"} (and "error" for a head that failed)."""
    for r in prev.get("results", []) + prev.get("held", []):
        yield r
        if r.get("tint_file"):
            yield {"file": r["tint_file"], "out_stamp": r.get("tint_stamp")}
    yield from prev.get("leftovers", [])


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
    listed = {norm(folder / r["file"]) for r in _files(prev) if r.get("file")}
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
    for r in _files(prev):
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


TINTS_CORPUS, TINTS_OWN = "corpus", "own"


UNREADABLE = "unreadable"


def _tint_plan(work, g, out_mod, workers=None, forms=(), ube=None, ube_mods=()):
    """What bake needs to give NPCs corpus-style tints (tints.py): the donor pools, the corpus's installed NPCs (they
    keep their tint), pack NPCs' own pack tints, the base game's archives, the mods to leave out when finding an
    NPC's own tint (Integrum's outputs, as survey finds them, and the folder this bake writes to) and how strongly
    each of the NPCs `forms` is painted, from its record's tint layers (records.paint_levels). `ube`: the meshes the
    targets on UBE's head are bridged through, None without any. `ube_mods`: the UBE heads' mods, whose tints are
    redrawn copies on UBE's layout, so an NPC's own tint is the one under them."""
    from . import tints
    from .corpus import SETTINGS, load_config
    from .survey import integrum_outputs
    settings = {}
    try:
        settings = json.loads((work / "corpus" / SETTINGS).read_text(encoding="utf-8"))
    except (OSError, ValueError):                 # a corpus run from before it was recorded
        if (work / "corpus.toml").is_file():
            try:
                cfg = load_config(work / "corpus.toml")
                settings = {"related": cfg["related"], "packs": {n: str(v.get("path", ""))
                                                                for n, v in cfg["packs"].items()}}
            except (OSError, ValueError, KeyError):
                settings = {}
    mods_dir = getattr(g, "mods_dir", None)
    found, installed, pack_own = tints.corpus_tints(work, mods_dir, settings.get("packs") or {})
    kinds = _donor_kinds(work, [p for v in found.values() for _, p in v], workers)
    unreadable = {p for p, k in kinds.items() if k is None}
    found = {grp: [x for x in v if x[1] not in unreadable] for grp, v in found.items()}
    pack_own = {f: p for f, p in pack_own.items() if p not in unreadable}
    pools = tints.donor_pools(found, settings.get("related") or {}, kinds)
    from .shared import hph as tool
    gamefiles = tool("gamefiles")                 # a Data folder's own files can't be passed over: they are the game's
    skip = (set(integrum_outputs(g, work)) | set(ube_mods)) - {gamefiles.GAME_DATA, gamefiles.PLAIN_DATA}
    if mods_dir and Path(out_mod).parent.resolve() == Path(mods_dir).resolve():
        skip.add(Path(out_mod).name)
    ids = {}
    for group, by_kind in pools.items():         # what a group's tints are made from, for the heads' keys
        ids[group] = [[k, [[f, _content_id(p)] for f, p in by_kind[k]]] for k in sorted(by_kind)]
    from .records import paint_levels
    plugins = getattr(g, "plugins", None) or []
    paint = paint_levels(plugins, sorted(set(forms)), workers) if plugins and forms else {}
    warps = None
    if ube:
        from .ube import Warps
        warps = Warps(work / "tints", ube)
    return {"pools": pools, "ids": ids, "warps": warps, "corpus": installed, "pack_own": pack_own, "g": g, "paint": paint,
            "skip": tuple(sorted(skip)), "base": tints.base_archives(g), "unreadable": len(unreadable)}


def _kind_task(path):
    from .tints import donor_kind, read_image
    try:
        return donor_kind(read_image(Path(path)))
    except Exception:  # noqa: BLE001 (a tint it can't read counts as plain; it fails again when used)
        return None


def _donor_kinds(work, paths, workers=None):
    """{path: tints.PLAIN, PAINTED or None (it can't be read)} of the corpus tints, kept in work/tints/kinds.json by
    content, so only new or changed ones are read."""
    from .parallel import pmap
    from .tints import PAINT_SETTINGS, PLAIN
    f = Path(work) / "tints" / "kinds.json"
    version = PAINT_SETTINGS
    try:
        cache = json.loads(f.read_text(encoding="utf-8"))
        cache = cache["kinds"] if cache.get("version") == version else {}
    except (OSError, ValueError, AttributeError, KeyError):
        cache = {}
    ids = {p: json.dumps(_content_id(p)) for p in paths}
    todo = [p for p in paths if ids[p] not in cache]
    for p, k in zip(todo, pmap(_kind_task, todo, workers, progress=tr("Reading the corpus's face tints"))
                    if todo else []):
        cache[ids[p]] = k or UNREADABLE
    keep = {ids[p]: cache[ids[p]] for p in paths if ids[p] in cache}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"version": version, "kinds": keep}), encoding="utf-8")
    return {p: (None if keep.get(ids[p]) == UNREADABLE else keep.get(ids[p], PLAIN)) for p in paths}


def _tint_for(t, plan, out_mod):
    """(why, task part, key part) of one target's tint: why is "made", "vampire", "corpus" (a corpus NPC: its own tint
    is the overhaul's), "no donors" (no corpus tints for its race and sex) or "no tint" (it has none to keep the skin
    tone of)."""
    from . import tints
    if t.get("vampire"):
        return "vampire", None, None
    if t["form"] in plan["corpus"]:
        return "corpus", None, None
    own_pack = plan["pack_own"].get(t["form"])
    if own_pack:                                  # a pack's NPC: its own pack tint, whatever its kind
        pool = {tints.PLAIN: [(t["form"], own_pack)], tints.PAINTED: [(t["form"], own_pack)]}
        pool_id = [["pack", t["form"], _content_id(own_pack)]]
    else:
        pool = plan["pools"].get(t.get("group") or "")
        pool_id = plan["ids"].get(t.get("group") or "")
    if not pool:
        return "no donors", None, None
    own = tints.own_tint(plan["g"], t["form"], plan["skip"], plan["base"])
    if own is None:
        return "no tint", None, None
    rel = tints.tint_rel(t["form"])
    kind = tints.record_kind(plan.get("paint", {}).get(t["form"]))      # None: its own tint's image tells
    key = [tints.TINT_VERSION, tints.MAX_SIZE, tints.MIN_SIZE, tints.PAINT_SETTINGS, tints.SOCKET_SETTINGS,
           [SOCKET_RES, SOCKET_DEPTH, SOCKET_FACING], _content_id(own), pool_id, [tints.PAINT_LAYER, kind]]
    warps = plan.get("warps") if t.get("ube") else None
    if warps:
        key.append(["ube", warps.name])
    return "made", (own, pool, str(Path(out_mod) / rel), rel, kind, warps), key


def _tint_sizes(parts):
    """The sizes the tints of these task parts (_tint_for) will have, from their donors' headers."""
    from PIL import Image
    from .tints import tint_size
    out = set()
    for p in {x for part in parts for v in part[1].values() for _, x in v}:
        try:
            with Image.open(p) as im:
                out.add(tint_size(im.size[::-1]))
        except (OSError, ValueError, NotImplementedError):
            continue                              # that NPC's tint says why, if it is the one drawn
    return out


def _tint_kept(tdst, o, pending):
    """Whether a head's tint (to go to `tdst`, or None for none) is still as the last bake left it (`o`): the file it
    wrote, unchanged; or no file, when that bake decided on none (no donor of its kind) or couldn't make it. The key
    already holds everything the tint is made from, so the same decision stands."""
    from .fingerprint import norm, same_file
    if tdst is None:
        return True
    if o.get("tint_file"):
        return norm(tdst) not in pending and same_file(tdst, o.get("tint_stamp"))
    return "tint_kind" in o or "tint_error" in o


def _content_id(path):
    """What identifies a file's content for a key: its stamp, or for a temporary copy of an archived file (whose stamp
    changes every run), a hash of its bytes."""
    import hashlib
    from .fingerprint import stamp
    p = Path(path)
    tmp = Path(__import__("tempfile").gettempdir()).resolve()
    if tmp in p.resolve().parents:
        return hashlib.blake2b(p.read_bytes(), digest_size=16).hexdigest()
    return [str(p), stamp(p)]


def _report_tints(why, results, unreadable=0):
    made = sum(1 for r in results if "error" not in r and r.get("tint_file"))
    plain_none = sum(1 for r in results if "error" not in r and r.get("tint_kind") and not r.get("tint_file"))
    if made:
        print(trn("{n} NPC got a face tint in the corpus's style, on its own skin tone.",
                  "{n} NPCs got face tints in the corpus's style, on their own skin tones.", made).format(n=made))
    n = why.get("vampire", 0)
    if n:
        print(trn("{n} vampire keeps its own face tint.", "{n} vampires keep their own face tints.", n).format(n=n))
    n = why.get("no donors", 0)
    if n:
        print(trn("{n} NPC keeps its own face tint: the corpus has no tints for its race and sex.",
                  "{n} NPCs keep their own face tints: the corpus has no tints for their race and sex.",
                  n).format(n=n))
    if plain_none:
        print(trn("{n} NPC keeps its own face tint: the corpus has no plain tints for its race and sex, and it isn't "
                  "given another's paint.",
                  "{n} NPCs keep their own face tints: the corpus has no plain tints for their race and sex, and they "
                  "aren't given another's paint.", plain_none).format(n=plain_none))
    n = sum(1 for r in results if "error" not in r and r.get("tint_error"))
    if n:
        print(trn("{n} NPC keeps its own face tint, since its new one couldn't be made; see bake.json.",
                  "{n} NPCs keep their own face tints, since their new ones couldn't be made; see bake.json.",
                  n).format(n=n))
    if unreadable:
        print(trn("{n} corpus face tint couldn't be read, so no NPC takes it.",
                  "{n} corpus face tints couldn't be read, so no NPC takes them.", unreadable).format(n=unreadable))
    n = why.get("no tint", 0)
    if n:
        print(trn("{n} NPC has no face tint to keep the skin tone of, so it gets none.",
                  "{n} NPCs have no face tint to keep the skin tone of, so they get none.", n).format(n=n))


def _game(args):
    from .shared import game_files, source_key
    hph("gamefiles")
    return game_files(source_key(args))


def _skin_plan(args, work, g, choice):
    """({sex: mod}, the mods' skins by race and sex, every NPC, whether RSV is active) for --skin `choice` (skin.py).
    Each sex follows its own mod: the one that gave the most of that sex's heads (largest), or the named mod where it
    gave heads of that sex. Women and men may learn from different mods, so one mod's skin can't speak for both."""
    from .records import load_npcs
    try:
        heads = skin.corpus_heads(work / "corpus")
    except OSError:
        raise SystemExit(tr("Choosing a skin needs the corpus: run the corpus step first."))
    except skin.OldCorpus:
        raise SystemExit(tr("The corpus was made by an older version, which didn't record each head's file. Run "
                            "the corpus step again, then bake."))
    by_sex = {sex: {m: [h for h in rows if h[2] == sex] for m, rows in heads.items()} for sex in ("F", "M")}
    by_sex = {sex: {m: rows for m, rows in mods.items() if rows} for sex, mods in by_sex.items()}
    mods = {sex: m for sex in ("F", "M") if (m := skin.contributor(by_sex[sex], choice))}
    if not mods:
        raise SystemExit(tr("{mod} gave the corpus no heads. Name a corpus mod, or use largest for the one with the "
                            "most heads.").format(mod=choice))
    from .records import HEAD_SLOTS, skin_armor_slots
    workers = getattr(args, "workers", None)
    npcs = load_npcs(g, workers)
    followed = [h for sex, m in sorted(mods.items()) for h in by_sex[sex][m]]
    worn = {npcs[skin.npc_key(f)].skin for f, *_ in followed if skin.npc_key(f) in npcs} - {""}
    slots = skin_armor_slots(g.plugins, sorted(worn), workers)
    usable = lambda form: form in slots and not slots[form] & set(HEAD_SLOTS)    # noqa: E731
    rsv = any(n.lower() == skin.RSV_PLUGIN.lower() for n, _ in g.plugins)
    skins = skin.plan(followed, npcs, usable, skin.rsv_ignored(g) if rsv else None, workers)
    return mods, skins, npcs, rsv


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
        old = {norm(Path(out_mod) / r["file"]): r for r in prev.get("results", []) + prev.get("held", [])
               if r.get("file")}
    # NPCs generate left out this run (survey's --sex, --source or --count): their heads stay as the last bake made
    # them, recorded again so a later run can still replace or remove them.
    held_forms = set(gen.get("held_forms", [])) - {t["form"] for t in gen["targets"]}
    held = [r for r in old.values() if r.get("form") in held_forms and "error" not in r
            and (out_mod / r["file"]).is_file()]
    # ...but not when they were made for the other set of Corpus Renovatum's women's heads: such a head doesn't fit
    # the race and head parts its NPC has now, so it goes and Corpus Renovatum's shows until a run includes them.
    on_ube = set(gen.get("held_ube", []))
    switched = [r for r in held if bool(r.get("ube")) != (r["form"] in on_ube)]
    held = [r for r in held if bool(r.get("ube")) == (r["form"] in on_ube)]
    if switched:
        print(trn("{n} head made earlier, of an NPC this run leaves out, is for the other set of Corpus Renovatum's "
                  "heads, so it is taken out. Run survey, generate and bake for every NPC to make it for this set.",
                  "{n} heads made earlier, of NPCs this run leaves out, are for the other set of Corpus Renovatum's "
                  "heads, so they are taken out. Run survey, generate and bake for every NPC to make them for this "
                  "set.", len(switched)).format(n=len(switched)))
    g = None
    choice = (getattr(args, "skin", None) or skin.OWN).strip()
    if choice.lower() in (skin.OWN, skin.LARGEST):
        choice = choice.lower()
    if choice != skin.OWN:
        g = _game(args)
        mod, skins, npcs, rsv = _skin_plan(args, work, g, choice)
    why, bodies = Counter(), {}
    tint_mode = (getattr(args, "tints", None) or TINTS_OWN).lower()      # the CLI and window say which
    tint_plan = None
    if tint_mode == TINTS_CORPUS:
        g = g or _game(args)
        tint_plan = _tint_plan(work, g, out_mod, getattr(args, "workers", None),
                               [t["form"] for t in gen["targets"]],
                               next((t["ube"] for t in gen["targets"] if t.get("ube")), None),
                               [n for n, root in getattr(g, "enabled_roots", []) if is_ube_output(root)])
    tint_why = Counter()
    slots, tasks, kept, bridged = [], [], 0, {}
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
        tint, tint_key = None, None
        if tint_plan is not None:
            why_t, tint, tint_key = _tint_for(t, tint_plan, out_mod)
            tint_why[why_t] += 1
        key = digest("bake", BAKE_VERSION, vd, str(src) if src else None, stamp(src) if src else None,
                     [skin.SKIN_VERSION, sorted(textures.items())] if textures else None, tint_key)
        if t.get("ube"):                          # and the heads its face is carried across through
            from .ube import key_part
            at = tuple(t["ube"])
            bridged[at] = bridged.get(at) or key_part(t["ube"])
            key = digest(key, bridged[at])
        o = old.get(norm(dst))
        tdst = Path(tint[2]) if tint else None
        if (not rebuild and src and o and "error" not in o and o.get("key") == key and norm(dst) not in pending
                and same_file(dst, o.get("out_stamp"))
                and _tint_kept(tdst, o, pending)):
            slots.append({**o, **t, "src": str(src), "key": key, "out_stamp": o["out_stamp"]})
            kept += 1
        else:
            slots.append(len(tasks))
            tasks.append(((t, str(src) if src else None, str(dst), str(verts), textures, tint), key, dst, o))
    sizes = _tint_sizes(task[5] for task, _, _, _ in tasks if task[5] and task[5][5])
    if sizes:
        print(tr("Reading UBE's tint layout."))
        tint_plan["warps"].prepare(sizes)         # once, here, rather than in every worker
    marked = is_ours(out_mod, prev)
    out_mod.mkdir(parents=True, exist_ok=True)
    if marked:
        (out_mod / MARKER).write_text(json.dumps({"made_by": "Corpus Integrum",
                                                  "heads": "the FaceGen heads bake.json lists"}, indent=1),
                                      encoding="utf-8")
    still = {p: s for p, s in pending.items() if p.startswith(norm(out_mod) + "\\")}
    ini_path = out_mod / skin.INI_REL
    written = {norm(dst): stamp(dst) for _, _, dst, _ in tasks}
    written.update({norm(task[5][2]): stamp(Path(task[5][2])) for task, _, _, _ in tasks if task[5]})
    (work / PENDING).write_text(json.dumps({**still, **written, norm(ini_path): stamp(ini_path)}), encoding="utf-8")
    made = pmap(_bake_task, [task for task, _, _, _ in tasks], getattr(args, "workers", None),
                progress=tr("Baking heads"))
    other_set = set()
    for r, (task, key, dst, o) in zip(made, tasks):
        if "error" not in r:
            r["key"], r["out_stamp"] = key, stamp(dst)
            if r.get("tint_file"):
                r["tint_stamp"] = stamp(out_mod / r["tint_file"])
        elif o and bool(o.get("ube")) != bool(task[0].get("ube")):
            other_set.add(norm(dst))             # its earlier head is for the set that was switched off: it goes
        else:
            if o and dst.is_file() and _owned(dst, o, prev_time, pending, pending_time):
                r["out_stamp"] = stamp(dst)      # its earlier head is still there: tracked, so it can go later
            tp = out_mod / o["tint_file"] if o and o.get("tint_file") else None
            if tp is not None and tp.is_file() and _owned(tp, {"out_stamp": o.get("tint_stamp")}, prev_time,
                                                          pending, pending_time):
                r["tint_file"], r["tint_stamp"] = o["tint_file"], stamp(tp)    # and its tint, likewise
    results = [s if isinstance(s, dict) else made[s] for s in slots]
    current = {norm(out_mod / t["file"]) for t in gen["targets"]} - other_set
    current |= {norm(out_mod / r["file"]) for r in held}
    current |= {norm(out_mod / r["tint_file"]) for r in results + held if r.get("tint_file")}
    delete, changed = _leftovers(prev, out_mod, current, prev_time, pending, pending_time)
    if choice != skin.OWN:                        # a held head keeps the body that goes with it
        for r in held:
            body = skin.choose(r, skins, npcs)[1]
            if body:
                bodies[r["form"]] = body
    reskinned = sorted((r["form"], bodies[r["form"]]) for r in results + held   # a head that failed keeps its body
                       if "error" not in r and r.get("form") in bodies)
    ini = _write_skin_ini(out_mod, prev, skin.ini_text(mod, reskinned, rsv) if choice != skin.OWN else "",
                          pending, pending_time)
    stuck = _remove(delete, out_mod)
    failed = sum(1 for r in results if "error" in r)
    leftovers = [{"file": str(p.relative_to(out_mod)), "out_stamp": stamp(p)} for p in stuck
                 if norm(p).startswith(norm(out_mod) + "\\")]
    (work / "bake.json").write_text(json.dumps({"out": str(out_mod), "results": results, "held": held,
                                                "leftovers": leftovers,
                                                "skin": choice, "skin_ini": ini, "tints": tint_mode}, indent=1),
                                    encoding="utf-8")
    (work / PENDING).unlink(missing_ok=True)
    print(trn("Baked {n} head into {out}.", "Baked {n} heads into {out}.", len(results) - failed).format(
        n=len(results) - failed, out=out_mod))
    if kept:
        print(trn("{n} of them was kept from the last bake, since nothing it is made from changed.",
                  "{n} of them were kept from the last bake, since nothing they are made from changed.",
                  kept).format(n=kept))
    if held:
        print(trn("Left {n} head of an NPC this run leaves out (by sex, mod or count) as it was.",
                  "Left {n} heads of NPCs this run leaves out (by sex, mod or count) as they were.",
                  len(held)).format(n=len(held)))
    is_tint = lambda path: "\\facetint\\" in norm(path)          # noqa: E731
    stuck_set = {norm(x) for x in stuck}
    gone = sum(1 for x in delete if norm(x) not in stuck_set and not is_tint(x))
    gone_tints = sum(1 for x in delete if norm(x) not in stuck_set and is_tint(x))
    if gone:
        print(trn("Deleted {n} head an earlier run baked for an NPC that is no longer a target.",
                  "Deleted {n} heads an earlier run baked for NPCs that are no longer targets.",
                  gone).format(n=gone))
    if gone_tints:
        print(trn("Deleted {n} face tint an earlier run made that this one doesn't.",
                  "Deleted {n} face tints earlier runs made that this one doesn't.", gone_tints).format(n=gone_tints))
    stuck_heads = [x for x in stuck if not is_tint(x)]
    stuck_tints = len(stuck) - len(stuck_heads)
    changed_heads = [x for x in changed if not is_tint(x)]
    changed_tints = len(changed) - len(changed_heads)
    if stuck_tints:
        print(trn("Couldn't delete {n} face tint an earlier run made (it may be open in another program); the next "
                  "bake tries again.",
                  "Couldn't delete {n} face tints earlier runs made (they may be open in another program); the next "
                  "bake tries again.", stuck_tints).format(n=stuck_tints))
    if changed_tints:
        print(trn("Left {n} face tint an earlier run made in place, since it changed after that run.",
                  "Left {n} face tints earlier runs made in place, since they changed after that run.",
                  changed_tints).format(n=changed_tints))
    stuck, changed = stuck_heads, changed_heads
    if stuck:
        print(trn("Couldn't delete {n} head an earlier run baked (it may be open in another program); the next "
                  "bake tries again.",
                  "Couldn't delete {n} heads an earlier run baked (they may be open in another program); the next "
                  "bake tries again.", len(stuck)).format(n=len(stuck)))
    if changed:
        print(trn("Left {n} head an earlier run baked in place, since it changed after that run.",
                  "Left {n} heads an earlier run baked in place, since they changed after that run.",
                  len(changed)).format(n=len(changed)))
    if tint_plan is not None:
        _report_tints(tint_why, results, tint_plan["unreadable"])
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
