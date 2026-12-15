"""The mapping step: per paired group, compare what predicts an overhaul face best on NPCs held out of training,
fit the winner on every pair, and render a review sheet (work/mappings/).

A pool (corpus.toml, [[pool]]) fits one mapping over several race groups of one sex, with the race as a category,
for a corpus too small for a mapping per race. Each member race then uses the pool's mapping, unless it has enough
pairs of its own and the pool says prefer_own."""
import json
from pathlib import Path

import numpy as np

from .i18n import tr, trn
from .mapping import VARIANTS, FaceMapping, cross_validate
from .records import base_race, load_npcs
from .render import render, sheet
from .seed import npc_rng
from .shared import game_files, source_key


POOL_MIN_PAIRS = 10     # held-out comparison needs training folds of 5 or more NPCs; below 10 it means little


def review_sheet(m, V, O, ids, mods, weights, vamp, tris, use_v, n=4, races=None):
    """Rows: the vanilla face, the overhaul face, the prediction, the prediction with seeded detail."""
    P = np.asarray(O).mean(axis=0).reshape(-1, 3)        # the faces, not m.o_mean: a delta mapping's mean is a change
    c = (P.max(0) + P.min(0)) / 2
    frame = (c, max(np.ptp(P[:, 0]), np.ptp(P[:, 2])) / 2 * 1.15)
    picks = np.linspace(0, len(V) - 1, n).astype(int)
    imgs, labels = [], []
    for i in picks:
        plugin, oid = str(ids[i]).split(":")
        pred = m.predict(V[i] if (use_v or m.delta) else None, weight=weights[i], mod=mods[i],
                         race="" if races is None else races[i])
        new = pred + m.detail(npc_rng(plugin, int(oid, 16)))
        for face, text in ((V[i], tr("Vanilla: {npc}").format(npc=ids[i])), (O[i], str(mods[i])[:20]),
                           (pred, tr("Predicted")), (new, tr("Predicted, with detail"))):
            imgs.append(render(np.asarray(face).reshape(-1, 3), tris, "front", 200, frame))
            labels.append(text)
    return sheet(imgs, labels, cols=4)


def run(args):
    work = Path(args.work)
    src, out = work / "pairs", work / "mappings"
    out.mkdir(parents=True, exist_ok=True)
    only = getattr(args, "group", None)
    min_pairs = getattr(args, "min_group_size", 40)
    print(tr("Reading NPC records from the plugins."))
    g = game_files(source_key(args))
    by_form = {n.form: n for n in load_npcs(g, getattr(args, "workers", None)).values()}
    rfile = out / "report.json"
    report = json.loads(rfile.read_text(encoding="utf-8")) if only and rfile.is_file() else {}   # --group updates
    for f in sorted(src.glob("*.npz")):
        group = f.stem
        if only and only not in group:
            continue
        d = np.load(f)
        n = len(d["ids"])
        if n < min_pairs:
            print(trn("{group}: {n} pair is fewer than {min}, so it gets no mapping of its own yet.",
                      "{group}: {n} pairs is fewer than {min}, so it gets no mapping of its own yet.", n).format(
                group=group, n=n, min=min_pairs))
            report[group] = {"pairs": n, "status": "too_few"}
            continue
        V = d["vanilla"].reshape(n, -1).astype(np.float64)
        O = d["overhaul"].reshape(n, -1).astype(np.float64)
        weights = np.array([by_form[str(i)].weight if str(i) in by_form else 50.0 for i in d["ids"]])
        # vampire race on the record (NordRaceVampire...: the generic feral vampires Bethesda sculpted gaunt;
        # Serana, Valerica and Harkon are NordRace). Counted for the report, not an input: as an input it made
        # predictions worse, vampires included, because the overhauls give these NPCs ordinary faces (SCOPE.md).
        vamp = np.array(["yes" if str(i) in by_form and by_form[str(i)].race != base_race(by_form[str(i)].race)
                         else "no" for i in d["ids"]])
        cats = {"mod": d["mods"]}
        cv = cross_validate(V, O, {"weight": weights}, cats, groups=d["ids"], workers=getattr(args, "workers", None))
        best = min(cv["variants"], key=lambda k: cv["variants"][k][0])
        err, alpha = cv["variants"][best]
        use_v, nums, delta = VARIANTS[best]
        m = FaceMapping.fit(O, group, V=V if (use_v or delta) else None,
                            numeric={k: {"weight": weights}[k] for k in nums}, categories=cats, alpha=alpha,
                            delta=delta)
        m.save(out / f"{group}.npz")
        review_sheet(m, V, O, d["ids"], d["mods"], weights, vamp, d["tris"], use_v).save(out / f"{group}_review.png")
        report[group] = {"pairs": n, "best": best, "alpha": alpha, "error": err, "references": cv["refs"],
                         "variants": {k: {"error": e, "alpha": a} for k, (e, a) in cv["variants"].items()},
                         "residual_components": 0 if m.r_sd is None else len(m.r_sd),
                         "vampire_race": int((vamp == "yes").sum())}
        refs = cv["refs"]
        print(tr("{group}: {n} pairs. Best input: {best}, off by {err:.3f} units on unseen NPCs (average face "
                 "{avg:.3f}, vanilla as it is {van:.3f}).").format(group=group, n=n, best=best, err=err,
                                                                   avg=refs["average"], van=refs["vanilla_as_is"]))
    for pool in load_pools(getattr(args, "corpus", None)):
        fit_pool(pool, src, out, report, by_form, min_pairs, getattr(args, "workers", None))
    rfile.write_text(json.dumps(report, indent=1), encoding="utf-8")


def load_pools(corpus_file):
    """[pool dict] from corpus.toml's [[pool]] tables: name, sex ("F"/"M"), races, prefer_own (default false), and
    inputs: the mapping inputs it may choose from (mapping.VARIANTS; default all, the best on held-out NPCs wins);
    same_as: {race: trained race} for races with no pairs that should use a trained race's change (a race listed in
    races with no pairs gets the average change)."""
    if not corpus_file:
        return []
    if not Path(corpus_file).is_file():
        print(tr("{file} doesn't exist, so no pool is fitted.").format(file=corpus_file))
        return []
    import tomllib
    with open(corpus_file, "rb") as f:
        return tomllib.load(f).get("pool", [])


def fit_pool(pool, src, out, report, by_form, min_pairs, workers=None):
    """One mapping over the pool's member groups (race as a category), saved as mappings/<pool name>.npz; every
    member group's report entry then names it under "mapping"."""
    name, sex, races = pool["name"], pool["sex"], set(pool["races"])
    files = [f for f in sorted(src.glob("*.npz"))
             if f.stem.split("_")[0] in races and f.stem.split("_")[1] == sex]
    if not files:
        print(tr("Pool {pool}: no pairs for its races.").format(pool=name))
        return
    parts = [np.load(f) for f in files]
    layouts = {f.stem.split("_", 2)[2] for f in files}
    if len(layouts) != 1:
        raise SystemExit(tr("Pool {pool} mixes head layouts ({layouts}); a pool's races must share one head.").format(
            pool=name, layouts=", ".join(sorted(layouts))))
    V = np.concatenate([d["vanilla"].reshape(len(d["ids"]), -1) for d in parts]).astype(np.float64)
    O = np.concatenate([d["overhaul"].reshape(len(d["ids"]), -1) for d in parts]).astype(np.float64)
    ids = np.concatenate([d["ids"] for d in parts])
    mods = np.concatenate([d["mods"] for d in parts])
    race = np.concatenate([[f.stem.split("_")[0]] * len(d["ids"]) for f, d in zip(files, parts)])
    if len(ids) < POOL_MIN_PAIRS:
        print(trn("Pool {pool}: {n} pair is fewer than {min}, so it gets no mapping.",
                  "Pool {pool}: {n} pairs is fewer than {min}, so it gets no mapping.", len(ids)).format(
            pool=name, n=len(ids), min=POOL_MIN_PAIRS))
        return
    weights = np.array([by_form[str(i)].weight if str(i) in by_form else 50.0 for i in ids])
    cats = {"mod": mods, "race": race}
    allowed = pool.get("inputs") or list(VARIANTS)
    unknown = [k for k in allowed if k not in VARIANTS]
    if unknown:
        raise SystemExit(tr("Pool {pool} lists inputs the mapping doesn't have: {unknown}. It knows: {known}.").format(
            pool=name, unknown=", ".join(unknown), known=", ".join(VARIANTS)))
    cv = cross_validate(V, O, {"weight": weights}, cats, groups=ids, workers=workers)
    best = min(allowed, key=lambda k: cv["variants"][k][0])
    err, alpha = cv["variants"][best]
    use_v, nums, delta = VARIANTS[best]
    m = FaceMapping.fit(O, name, V=V if (use_v or delta) else None, numeric={k: weights for k in nums},
                        categories=cats, alpha=alpha, delta=delta)
    m.same_as = {"race": dict(pool.get("same_as", {}))}
    m.save(out / f"{name}.npz")
    review_sheet(m, V, O, ids, mods, weights, None, parts[0]["tris"], use_v, races=race).save(
        out / f"{name}_review.png")
    refs = cv["refs"]
    report[name] = {"pool": True, "sex": sex, "pairs": len(ids), "best": best, "allowed": allowed, "alpha": alpha, "error": err,
                    "references": refs, "races": {r: int((race == r).sum()) for r in sorted(set(race))},
                    "variants": {k: {"error": e, "alpha": a} for k, (e, a) in cv["variants"].items()},
                    "residual_components": 0 if m.r_sd is None else len(m.r_sd)}
    layout = layouts.pop()
    for r in sorted(races | set(pool.get("same_as", {}))):
        group = f"{r}_{sex}_{layout}"
        own = report.get(group, {})
        if pool.get("prefer_own") and own.get("best") and own.get("pairs", 0) >= min_pairs:
            continue
        report[group] = {**own, "mapping": name}
    print(tr("Pool {pool}: {n} pairs over {k} races. Best input: {best}, off by {err:.3f} units on unseen NPCs "
             "(average face {avg:.3f}, vanilla as it is {van:.3f}, vanilla plus the average change {shift:.3f}).").format(
        pool=name, n=len(ids), k=len(set(race)), best=best, err=err, avg=refs["average"],
        van=refs["vanilla_as_is"], shift=refs["shift"]))
