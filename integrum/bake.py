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


def run(args):
    from .parallel import pmap
    work = Path(args.work)
    gen = json.loads((work / "generate" / "generate.json").read_text(encoding="utf-8"))
    out_mod = Path(args.out) if args.out else work / "Corpus Integrum Output"
    gamefiles = hph("gamefiles")
    from .shared import game_files, source_key
    g = game_files(source_key(args))
    tasks = []
    for t in gen["targets"]:
        src = Path(t["src"]) if t.get("src") else g.find(t["file"])
        tasks.append((t, str(src) if src else None, str(out_mod / t["file"]), str(work / "generate" / t["verts"])))
    results = pmap(_bake_task, tasks, getattr(args, "workers", None), progress=tr("Baking heads"))
    failed = sum(1 for r in results if "error" in r)
    (work / "bake.json").write_text(json.dumps({"out": str(out_mod), "results": results}, indent=1),
                                    encoding="utf-8")
    print(trn("Baked {n} head into {out}.", "Baked {n} heads into {out}.", len(results) - failed).format(
        n=len(results) - failed, out=out_mod))
    if failed:
        print(trn("{n} head failed; see bake.json.", "{n} heads failed; see bake.json.", failed).format(n=failed))
