"""The mapping step: per paired group, compare what predicts an overhaul face best on NPCs held out of training,
fit the winner on every pair, and render a review sheet (work/mappings/).

A pool (corpus.toml, [[pool]]) fits one mapping over several race groups of one sex, with the race as a category,
for a corpus too small for a mapping per race. Each member race then uses the pool's mapping, unless it has enough
pairs of its own and the pool says prefer_own. A group still without a mapping borrows from its related races
(corpus.toml, [related]): one mapping over the set, the same way (borrow_related)."""
import json
import re
from pathlib import Path

import numpy as np

from .corpus import group_parts, lender_weight, list_settings, min_group_size, related_races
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
    settings = list_settings(getattr(args, "corpus", None))
    min_pairs = min_group_size(args, settings)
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
    forget_borrowing(report)
    for pool in load_pools(getattr(args, "corpus", None)):
        fit_pool(pool, src, out, report, by_form, min_pairs, getattr(args, "workers", None))
    if settings and settings["related"]:
        borrow_related(settings["related"], src, out, report, by_form, min_pairs, getattr(args, "workers", None))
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


def _fit_pooled(name, files, out, by_form, least, allowed=None, same_as=None, workers=None, race_weight=None):
    """One mapping over the pairs in `files` (one sex, one head layout), with the race as a category, saved as
    mappings/<name>.npz with its review sheet. race_weight: {race: how much each of its pairs counts} (1 for races
    not named). Returns its report entry, or None when the files hold fewer than `least` pairs."""
    parts = [np.load(f) for f in files]
    V = np.concatenate([d["vanilla"].reshape(len(d["ids"]), -1) for d in parts]).astype(np.float64)
    O = np.concatenate([d["overhaul"].reshape(len(d["ids"]), -1) for d in parts]).astype(np.float64)
    ids = np.concatenate([d["ids"] for d in parts])
    mods = np.concatenate([d["mods"] for d in parts])
    race = np.concatenate([[group_parts(f.stem)[0]] * len(d["ids"]) for f, d in zip(files, parts)])
    if len(ids) < least:
        return None
    weights = np.array([by_form[str(i)].weight if str(i) in by_form else 50.0 for i in ids])
    cats = {"mod": mods, "race": race}
    allowed = allowed or list(VARIANTS)
    rw = None if not race_weight else np.array([race_weight.get(r, 1.0) for r in race])
    cv = cross_validate(V, O, {"weight": weights}, cats, groups=ids, workers=workers, weights=rw)
    best = min(allowed, key=lambda k: cv["variants"][k][0])
    err, alpha = cv["variants"][best]
    use_v, nums, delta = VARIANTS[best]
    m = FaceMapping.fit(O, name, V=V if (use_v or delta) else None, numeric={k: weights for k in nums},
                        categories=cats, alpha=alpha, delta=delta, weights=rw)
    m.same_as = {"race": dict(same_as or {})}
    m.save(out / f"{name}.npz")
    review_sheet(m, V, O, ids, mods, weights, None, parts[0]["tris"], use_v, races=race).save(
        out / f"{name}_review.png")
    return {"pool": True, "sex": group_parts(files[0].stem)[1], "pairs": len(ids), "best": best, "allowed": allowed,
            "alpha": alpha, "error": err, "references": cv["refs"],
            "races": {r: int((race == r).sum()) for r in sorted(set(race))},
            "variants": {k: {"error": e, "alpha": a} for k, (e, a) in cv["variants"].items()},
            "residual_components": 0 if m.r_sd is None else len(m.r_sd)}


def fit_pool(pool, src, out, report, by_form, min_pairs, workers=None):
    """One mapping over the pool's member groups (race as a category), saved as mappings/<pool name>.npz; every
    member group's report entry then names it under "mapping"."""
    name, sex, races = pool["name"], pool["sex"], set(pool["races"])
    files = [f for f in sorted(src.glob("*.npz")) if group_parts(f.stem)[0] in races and group_parts(f.stem)[1] == sex]
    if not files:
        print(tr("Pool {pool}: no pairs for its races.").format(pool=name))
        return
    layouts = {group_parts(f.stem)[2] for f in files}
    if len(layouts) != 1:
        raise SystemExit(tr("Pool {pool} mixes head layouts ({layouts}); a pool's races must share one head.").format(
            pool=name, layouts=", ".join(sorted(layouts))))
    allowed = pool.get("inputs") or list(VARIANTS)
    unknown = [k for k in allowed if k not in VARIANTS]
    if unknown:
        raise SystemExit(tr("Pool {pool} lists inputs the mapping doesn't have: {unknown}. It knows: {known}.").format(
            pool=name, unknown=", ".join(unknown), known=", ".join(VARIANTS)))
    entry = _fit_pooled(name, files, out, by_form, POOL_MIN_PAIRS, allowed, pool.get("same_as"), workers)
    if entry is None:
        n = sum(len(np.load(f)["ids"]) for f in files)
        print(trn("Pool {pool}: {n} pair is fewer than {min}, so it gets no mapping.",
                  "Pool {pool}: {n} pairs is fewer than {min}, so it gets no mapping.", n).format(
            pool=name, n=n, min=POOL_MIN_PAIRS))
        return
    report[name] = entry
    layout = layouts.pop()
    for r in sorted(races | set(pool.get("same_as", {}))):
        group = f"{r}_{sex}_{layout}"
        own = report.get(group, {})
        if pool.get("prefer_own") and own.get("best") and own.get("pairs", 0) >= min_pairs:
            continue
        report[group] = {**own, "mapping": name}
    refs = entry["references"]
    print(trn("Pool {pool}: {n} pair.", "Pool {pool}: {n} pairs.", entry["pairs"]).format(pool=name, n=entry["pairs"])
          + " " + trn("They come from {k} race.", "They come from {k} races.", len(entry["races"])).format(
              k=len(entry["races"]))
          + " " + tr("Best input: {best}, off by {err:.3f} units on unseen NPCs (average face {avg:.3f}, vanilla as it "
                     "is {van:.3f}, vanilla plus the average change {shift:.3f}).").format(
              best=entry["best"], err=entry["error"], avg=refs["average"], van=refs["vanilla_as_is"],
              shift=refs["shift"]))


def _slug(text):
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-") or "set"


def forget_borrowing(report):
    """Take an earlier run's [related] borrowing out of a report read back for --group: the related mappings'
    entries, and every group's "mapping" that names a mapping no longer in the report. Done on every run, so
    borrowing that [related] no longer asks for doesn't linger."""
    for g, v in list(report.items()):
        if v.get("related") is not None:
            del report[g]
    for g, v in list(report.items()):
        if v.get("mapping") and v["mapping"] not in report:
            rest = {k: x for k, x in v.items() if k != "mapping"}
            if rest.get("pairs", 0) == 0 and rest.get("status") == "too_few" and len(rest) == 2:
                del report[g]                         # a group only borrowing gave the report
            else:
                report[g] = rest


def _has_mapping(report, race, sex):
    """Whether any group of this race and sex has a mapping: its own, a pool's or a borrowed one, on any layout."""
    for g, v in report.items():
        try:
            r, s, _ = group_parts(g)
        except ValueError:                            # a pool's own entry ("Women")
            continue
        if (r, s) == (race, sex) and (v.get("best") or v.get("mapping")):
            return True
    return False


def borrow_related(related, src, out, report, by_form, min_pairs, workers=None):
    """Mappings for the races that have none after their own fits and the [[pool]]s. For each [related] set and sex:
    one mapping per head layout over every race of the set with pairs there (race as a category, as a pool), named
    "related-<set>-<sex>-<layout>". It is used by the set's races of that sex with no mapping on any layout: a race on
    the layouts it has pairs on, a race with no pairs of that sex at all on the set's layout with the most pairs. A
    race borrows from the first set it is in, and lends to every set it is in. When a borrower has no pairs of its
    own, the mapping may only use the delta inputs, so its NPCs keep their own faces plus the set's average change.
    The pooled pairs must reach min_pairs (and POOL_MIN_PAIRS). The lending races' pairs count LENDER_SHARE (50%)
    each, more when that leaves the pool counting fewer than min_pairs (corpus.lender_weight)."""
    least = max(min_pairs, POOL_MIN_PAIRS)
    files = sorted(src.glob("*.npz"))
    counts = {f: len(np.load(f)["ids"]) for f in files}
    taken = set()
    for label, races in related.items():
        for sex in ("F", "M"):
            lend = [f for f in files if group_parts(f.stem)[0] in races and group_parts(f.stem)[1] == sex]
            if not lend:
                continue
            borrow = [r for r in races if related_races(related, r)[0] == label and not _has_mapping(report, r, sex)]
            if not borrow:
                continue
            per_layout = {}
            for f in lend:
                per_layout.setdefault(group_parts(f.stem)[2], []).append(f)
            biggest = max(sorted(per_layout), key=lambda lay: sum(counts[f] for f in per_layout[lay]))
            has = {group_parts(f.stem)[0] for f in lend}
            for layout, here in sorted(per_layout.items()):
                own = {group_parts(f.stem)[0] for f in here}
                need = [r for r in borrow if r in own or (r not in has and layout == biggest)]
                if not need:
                    continue
                n = sum(counts[f] for f in here)
                if n < least:
                    print(trn("Related races {set} ({sex}): {n} pair together is fewer than {min}. No mapping for: "
                              "{races}.",
                              "Related races {set} ({sex}): {n} pairs together is fewer than {min}. No mapping for: "
                              "{races}.", n).format(set=label, sex=sex, n=n, min=least, races=", ".join(need)))
                    continue
                name = base = f"related-{_slug(label)}-{sex}-{layout}"
                i = 2
                while name in report or name in taken:
                    name, i = f"{base}-{i}", i + 1
                taken.add(name)
                unseen = [r for r in need if r not in own]
                allowed = [k for k in VARIANTS if VARIANTS[k][2]] if unseen else None
                mine = sum(counts[f] for f in here if group_parts(f.stem)[0] in need)
                lw = lender_weight(mine, n - mine, least)
                lenders = sorted(own - set(need))
                entry = _fit_pooled(name, here, out, by_form, least, allowed, workers=workers,
                                    race_weight={r: lw for r in lenders})
                report[name] = {**entry, "related": label, "borrowers": need, "lenders": lenders,
                                "lender_weight": lw}
                for r in need:
                    group = f"{r}_{sex}_{layout}"
                    report[group] = {**report.get(group, {"pairs": 0, "status": "too_few"}), "mapping": name}
                print(trn("Related races {set} ({sex}): one mapping over {n} pair.",
                          "Related races {set} ({sex}): one mapping over {n} pairs.", n).format(set=label, sex=sex, n=n)
                      + " " + tr("Best input: {best}, off by {err:.3f} units on unseen NPCs.").format(
                          best=entry["best"], err=entry["error"])
                      + " " + trn("It is used by the race without enough pairs of its own: {races}.",
                                  "It is used by the races without enough pairs of their own: {races}.",
                                  len(need)).format(races=", ".join(need))
                      + ("" if lw >= 1 else " " + tr("The pairs of the races with mappings of their own count "
                                                      "{pct:.0%} each.").format(pct=lw)))
