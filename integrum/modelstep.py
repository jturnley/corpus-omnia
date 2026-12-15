"""The model step: one FaceModel per corpus group, outliers dropped, checked on heads it hasn't seen, with review
images (SCOPE.md, step 3). A group with too few heads borrows from its related races (corpus.toml, [related]): the
ways faces differ come from all of them, its average face stays its own (borrowed_model)."""
import json
from pathlib import Path

import numpy as np

from .i18n import tr, trn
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


def held_out_error(X, keep_variance, folds=5, seed=0, weights=None):
    """Average vertex error (game units) of heads the model wasn't fitted on, against the error of using the plain
    average face. Their ratio is the share of a new face's shape the model can't express. weights (n,): how much each
    head counts, in the fits and in the averages, as in the model that is saved (borrowed_model)."""
    idx = np.random.default_rng(seed).permutation(len(X))
    w = np.ones(len(X)) if weights is None else np.asarray(weights, dtype=np.float64)
    err, base, ws = [], [], []
    for k in range(folds):
        test = idx[k::folds]
        train = np.setdiff1d(idx, test)
        m = FaceModel.fit(X[train], "cv", keep_variance=keep_variance,
                          weights=None if weights is None else w[train])
        for i in test:
            err.append(np.linalg.norm(m.residual(X[i]).reshape(-1, 3), axis=1).mean())
            base.append(np.linalg.norm((X[i] - m.mean).reshape(-1, 3), axis=1).mean())
            ws.append(w[i])
    return float(np.average(err, weights=ws)), float(np.average(base, weights=ws))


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


def borrowed_model(group, own, parts, keep, min_size, race=None):
    """A FaceModel for a group with too few heads of its own (`own`: its rows; `race`: its race in `parts`), or
    None: the ways faces differ come from every related race's heads in `parts` ({race: (rows, mods)}, its own race
    included), each race centred on its own average face so that races' different averages don't count as variation.
    Its own race's heads count fully and the other races' at corpus.lender_weight each (50%, more for a small pool),
    as in the mapping step. The average face is the group's own. Returns (model, {race: heads used}, (held-out error, average-face error) on the centred
    heads, lender weight), or None when the related races together have fewer than `min_size` heads."""
    from .corpus import lender_weight
    rows, used, mods, names = [], {}, [], []
    for r, (X, m) in sorted(parts.items()):
        k = drop_outliers_by_mod(X, m, keep)
        if len(k) < 2:
            continue
        rows.append(X[k] - X[k].mean(axis=0))
        mods.append(m[k])
        names.append(np.full(len(k), r))
        used[r] = len(k)
    if sum(used.values()) < min_size:
        return None
    C = np.concatenate(rows)
    mods = np.concatenate(mods)
    names = np.concatenate(names)
    mine = used.get(race, 0)
    lw = lender_weight(mine, sum(used.values()) - mine, min_size)
    w = np.where(names == race, 1.0, lw)
    sources = {str(a): int(b) for a, b in zip(*np.unique(mods, return_counts=True))}
    m = FaceModel.fit(C, group, keep_variance=keep, sources=sources, weights=w)
    m.mean = np.asarray(own, dtype=np.float64).mean(axis=0)
    return m, used, held_out_error(C, keep, weights=w), lw


def run(args):
    from .corpus import group_parts, list_settings, min_group_size, related_races
    work = Path(args.work)
    src, out = work / "corpus", work / "models"
    out.mkdir(parents=True, exist_ok=True)
    keep = getattr(args, "keep_variance", 0.98)
    corpus_file = getattr(args, "corpus", None)
    settings = list_settings(corpus_file)
    min_size = min_group_size(args, settings)
    related = (settings or {}).get("related", {})
    only = getattr(args, "group", None)
    report, small = {}, []
    files = sorted(src.glob("*.npz"))
    for f in files:
        group = f.stem
        if only and only not in group:
            continue
        data = np.load(f)
        X = data["verts"].reshape(len(data["verts"]), -1).astype(np.float64)
        if len(X) < min_size:
            report[group] = {"heads": len(X), "status": "too_few"}
            small.append(f)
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
    if small and settings is None and corpus_file:
        print(tr("{file} doesn't exist, so groups with too few heads can't borrow from related races.").format(
            file=corpus_file))
    for f in small:
        group = f.stem
        race, sex, layout = group_parts(group)
        data = np.load(f)
        X = data["verts"].reshape(len(data["verts"]), -1).astype(np.float64)
        label, races = related_races(related, race)
        everyone = list(dict.fromkeys(r for rs in related.values() for r in rs))
        got, widened = None, False
        for pool, wide in ((races, False), (everyone, True)):
            parts = {}
            for g in files:
                r, s, lay = group_parts(g.stem)
                if r in pool and (s, lay) == (sex, layout):
                    d = np.load(g)
                    parts[r] = (d["verts"].reshape(len(d["verts"]), -1).astype(np.float64), d["mods"])
            got = borrowed_model(group, X, parts, keep, min_size, race) if label else None
            if got is not None:
                widened = wide
                break
        if got is None:
            print(trn("{group}: {n} head is fewer than {min}, so it gets no model of its own yet.",
                      "{group}: {n} heads is fewer than {min}, so it gets no model of its own yet.", len(X)).format(
                group=group, n=len(X), min=min_size)
                  + ("" if not label else " " + tr("Its related races don't have enough heads together either, "
                                                   "even counting every related set.")))
            continue
        m, used, (err, base), lw = got
        m.save(out / f"{group}.npz")
        eigen_sheet(m, data["tris"]).save(out / f"{group}_components.png")
        report[group] = {"heads": len(X), "status": "borrowed", "related": label, "borrowed_from": used,
                         "lender_weight": lw, "widened": widened,
                         "components": m.n_components, "held_out_error": err, "average_face_error": base,
                         "unexplained_share": err / base if base else None}
        total = sum(used.values())
        print(trn("{group}: {n} head of its own is too few for a model of its own.",
                  "{group}: {n} heads of its own are too few for a model of its own.", len(X)).format(
            group=group, n=len(X))
              + " " + (trn("Its first related set ({set}) had too few heads, so its model takes the ways faces differ "
                           "from every related race ({total} head) and keeps its own average face.",
                           "Its first related set ({set}) had too few heads, so its model takes the ways faces differ "
                           "from every related race ({total} heads) and keeps its own average face.", total)
                       if widened else
                       trn("Its model takes the ways faces differ from its related races ({set}: {total} head) and "
                           "keeps its own average face.",
                           "Its model takes the ways faces differ from its related races ({set}: {total} heads) and "
                           "keeps its own average face.", total)).format(set=label, total=total)
              + " " + trn("It has {k} component.", "It has {k} components.", m.n_components).format(k=m.n_components)
              + ("" if lw >= 1 else " " + tr("The other races' heads count {pct:.0%} each.").format(pct=lw)))
    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
