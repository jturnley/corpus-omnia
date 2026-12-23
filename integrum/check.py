"""The check step: compare every baked NIF with the head it replaces and render before / after sheets
(SCOPE.md, step 6). Writes work/check/report.json and work/check/sheet_<n>.png."""
import json
from pathlib import Path

import numpy as np

from .i18n import tr, trn
from .render import render, sheet
from .shared import hph
from .ube import on_target

SKIP_IN_RENDER = ("hair",)      # long hair hides the face; hairlines (scalp) are kept


def _shapes_in_head_frame(path):
    """[(name, verts in the head's frame, tris, is_head)] for a FaceGen NIF."""
    heads = hph("heads")
    nif = heads.pynifly.NifFile(str(path))
    head = next(s for s in nif.shapes if (s.textures or {}).get("FacegenDetail"))
    hx = heads._bone_xf(head)
    out = []
    for s in nif.shapes:
        v = np.asarray(s.verts, dtype=float)
        sx = heads._bone_xf(s)
        if s.name != head.name and sx is not None and hx is not None:
            v = hx.from_bone(sx.to_bone(v))
        out.append((s.name, v, np.asarray(s.tris, dtype=np.int64), s.name == head.name))
    return out


def head_drift(src_head, eye_pts, head, gen, tris, lid_fix=0.0, tol=1e-3):
    """Whether the baked `head` is the generated face `gen` but for what bake changes on purpose (bake.py): the neck
    put back on the source head's (`src_head`) open edge, fading out NECK_BLEND up the neck, and the skin around each
    eye moved with it, fading out EYE_PIN + EYE_PIN_BLEND from the source's eye points `eye_pts`. Returns the number
    of vertices that differ by more than `tol` outside those zones or by more than they could inside them."""
    from scipy.spatial import cKDTree
    from .bake import EYE_PIN, EYE_PIN_BLEND, NECK_BLEND, neck_edge
    src_head, head, gen = (np.asarray(x, dtype=float).reshape(-1, 3) for x in (src_head, head, gen))
    if head.shape != gen.shape or src_head.shape != gen.shape:
        return len(head)
    diff = np.linalg.norm(head - gen, axis=1)
    allowed = np.full(len(head), tol)
    ring = neck_edge(src_head, tris)
    if len(ring):
        near = cKDTree(src_head[ring]).query(src_head)[0] < NECK_BLEND
        allowed[near] += np.linalg.norm(src_head - gen, axis=1)[near]      # at most all the way back to the source
    if len(eye_pts):
        near = cKDTree(np.asarray(eye_pts, dtype=float)).query(src_head)[0] < EYE_PIN + EYE_PIN_BLEND
        allowed[near] += lid_fix                                           # the largest lid move bake made
    return int((diff > allowed).sum())


def compare(src, dst, new_verts, a=None, b=None, lid_fix=0.0):
    """Problems found between the source NIF, the baked one and the generated head ([] when none). `a` and `b` are
    the two files' shapes when they have been read already (_shapes_in_head_frame). `lid_fix`: the largest lid move
    bake recorded for this head."""
    from .bake import _is_eye
    a = a if a is not None else _shapes_in_head_frame(src)
    b = b if b is not None else _shapes_in_head_frame(dst)
    problems = []
    if [x[0] for x in a] != [x[0] for x in b]:
        problems.append("shape names or order differ")
    eyes = [v for n, v, t, h in a if not h and _is_eye(n)]
    eye_pts = np.concatenate(eyes) if eyes else np.zeros((0, 3))
    for (n1, v1, t1, h1), (n2, v2, t2, h2) in zip(a, b):
        if len(v1) != len(v2) or len(t1) != len(t2):
            problems.append(f"{n1}: vertex or triangle count differs")
        elif h2 and head_drift(v1, eye_pts, v2, new_verts, t1, lid_fix or 0.0):
            problems.append(f"{n2}: head vertices aren't the generated face")
    return problems


def _merged(shapes):
    V, T, off = [], [], 0
    for name, v, t, is_head in shapes:
        if not is_head and any(k in name.lower() for k in SKIP_IN_RENDER) and "hairline" not in name.lower():
            continue
        V.append(v)
        T.append(t + off)
        off += len(v)
    return np.vstack(V), np.vstack(T)


def check_one(task):
    """(report entry, [(image, label)] for the sheet) for one baked head; runs in a worker."""
    r, out_dir, verts_path = task
    if "error" in r:
        return {"form": r["form"], "problems": [r["error"]]}, []
    dst = Path(out_dir) / r["file"]
    a, b = _shapes_in_head_frame(r["src"]), _shapes_in_head_frame(dst)
    problems = compare(r["src"], dst, on_target(r, np.load(verts_path)), a, b, r.get("lid_fix", 0.0))
    entry = {"form": r["form"], "edid": r.get("edid"), "problems": problems,
             "head_move": r["head_move"], "parts": r["parts"]}
    before, after = _merged(a), _merged(b)
    head = next(v for n, v, t, h in b if h)
    c = (head.max(0) + head.min(0)) / 2
    frame = (c, max(np.ptp(head[:, 0]), np.ptp(head[:, 2])) / 2 * 1.15)
    images = []
    for (V, T), text in ((before, f"{r.get('edid') or r['form']} now"), (after, "Corpus Integrum")):
        images.append((render(V, T, "front", 200, frame), text[:30]))
        images.append((render(V, T, "side", 200, frame), "side"))
    return entry, images


def run(args):
    from .parallel import pimap
    work = Path(args.work)
    bake = json.loads((work / "bake.json").read_text(encoding="utf-8"))
    out = work / "check"
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("sheet_*.png"):            # a shorter run mustn't leave the last run's sheets behind
        old.unlink()
    tasks = [(r, bake["out"], str(work / "generate" / r["verts"]) if "verts" in r else None) for r in bake["results"]]
    report, pending, bad, n_sheet = [], [], 0, 0
    for entry, images in pimap(check_one, tasks, getattr(args, "workers", None), progress=tr("Checking heads")):
        report.append(entry)
        bad += bool(entry["problems"])
        pending.extend(images)
        while len(pending) >= 24 or (pending and len(report) == len(tasks)):      # six NPCs a sheet
            n_sheet += 1
            page, pending = pending[:24], pending[24:]
            sheet([im for im, _ in page], [t for _, t in page], cols=4).save(out / f"sheet_{n_sheet}.png")
    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(trn("Checked {n} head.", "Checked {n} heads.", len(report)).format(n=len(report)))
    if bad:
        print(trn("{n} head has problems; see check/report.json.", "{n} heads have problems; see check/report.json.",
                  bad).format(n=bad))
    else:
        print(tr("No problems found. Review the sheets in {folder}.").format(folder=out))
