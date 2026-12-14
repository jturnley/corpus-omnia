"""The model step: one FaceModel per corpus group, outliers dropped, checked on heads it hasn't seen, with review
images (SCOPE.md, step 3)."""
import json
from pathlib import Path

import numpy as np

from .i18n import tr
from .model import FaceModel
from .render import render, sheet


def drop_outliers(X, keep_variance, limit=4.0):
    """Indices of the heads to keep: a head whose distance from the others in the model is more than `limit`
    robust deviations above the median is a broken or extreme sculpt."""
    m = FaceModel.fit(X, "tmp", keep_variance=keep_variance)
    d = np.array([np.linalg.norm(m.project(x)) for x in X])
    med = np.median(d)
    mad = np.median(np.abs(d - med)) * 1.4826 or 1.0
    return np.where(d <= med + limit * mad)[0], d


def drop_outliers_by_mod(X, mods, keep_variance, limit=4.0, min_heads=15):
    """drop_outliers within each mod's own heads. Judged against the whole group, a mod whose heads are sculpted
    (far outside the slider space most of the corpus lives in) would lose all of them; a broken head still stands
    out among its own mod's heads. A mod with fewer than `min_heads` in the group keeps them all."""
    keep = []
    for mod in np.unique(mods):
        idx = np.where(mods == mod)[0]
        if len(idx) < min_heads:
            keep.extend(idx)
        else:
            k, _ = drop_outliers(X[idx], keep_variance, limit)
            keep.extend(idx[k])
    return np.sort(np.asarray(keep, dtype=np.int64))


def held_out_error(X, keep_variance, folds=5, seed=0):
    """Average vertex error (game units) of heads the model wasn't fitted on, against the error of using the plain
    average face. Their ratio is the share of a new face's shape the model can't express."""
    idx = np.random.default_rng(seed).permutation(len(X))
    err, base = [], []
    for k in range(folds):
        test = idx[k::folds]
        train = np.setdiff1d(idx, test)
        m = FaceModel.fit(X[train], "cv", keep_variance=keep_variance)
        for x in X[test]:
            err.append(np.linalg.norm(m.residual(x).reshape(-1, 3), axis=1).mean())
            base.append(np.linalg.norm((x - m.mean).reshape(-1, 3), axis=1).mean())
    return float(np.mean(err)), float(np.mean(base))


def eigen_sheet(m, tris, n=4, sd=3.0):
    """Rows: the mean face, then -sd and +sd along each of the first n components (front and side)."""
    V0 = m.mean.reshape(-1, 3)
    c = (V0.max(0) + V0.min(0)) / 2
    frames = {v: (c, max(np.ptp(V0[:, 0]), np.ptp(V0[:, 2])) / 2 * 1.15) for v in ("front", "side")}
    imgs, labels = [], []
    for i in range(min(n, m.n_components)):
        for s in (-sd, sd):
            z = np.zeros(m.n_components)
            z[i] = s
            V = m.reconstruct(z).reshape(-1, 3)
            for view in ("front", "side"):
                imgs.append(render(V, tris, view, size=220, frame=frames[view]))
                labels.append(f"PC{i + 1} {s:+.0f} sd {view}")
    return sheet(imgs, labels, cols=4)


def run(args):
    work = Path(args.work)
    src, out = work / "corpus", work / "models"
    out.mkdir(parents=True, exist_ok=True)
    keep = getattr(args, "keep_variance", 0.98)
    min_size = getattr(args, "min_group_size", 40)
    only = getattr(args, "group", None)
    report = {}
    for f in sorted(src.glob("*.npz")):
        group = f.stem
        if only and only not in group:
            continue
        data = np.load(f)
        X = data["verts"].reshape(len(data["verts"]), -1).astype(np.float64)
        if len(X) < min_size:
            report[group] = {"heads": len(X), "status": "too_few"}
            print(tr("{group}: {n} heads is fewer than {min}, so it gets no model of its own yet.").format(
                group=group, n=len(X), min=min_size))
            continue
        keep_idx = drop_outliers_by_mod(X, data["mods"], keep)
        mods = data["mods"][keep_idx]
        sources = {str(k): int(v) for k, v in zip(*np.unique(mods, return_counts=True))}
        m = FaceModel.fit(X[keep_idx], group, keep_variance=keep, sources=sources)
        m.save(out / f"{group}.npz")
        err, base = held_out_error(X[keep_idx], keep)
        eigen_sheet(m, data["tris"]).save(out / f"{group}_components.png")
        report[group] = {"heads": len(X), "outliers": int(len(X) - len(keep_idx)), "components": m.n_components,
                         "held_out_error": err, "average_face_error": base,
                         "unexplained_share": err / base if base else None,
                         "outlier_ids": [str(i) for i in np.setdiff1d(data["ids"], data["ids"][keep_idx])]}
        print(tr("{group}: {n} heads, {k} components; on unseen heads it leaves {pct:.0%} of the shape "
                 "unexplained ({err:.3f} units against {base:.3f} for the average face).").format(
            group=group, n=len(keep_idx), k=m.n_components, pct=err / base, err=err, base=base))
    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
