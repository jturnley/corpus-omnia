"""The mapping step: per paired group, a restyle mapping (mapping.FaceMapping.restyled) that keeps each NPC's own
face and redraws it in the corpus's style, learned from the pairs and every vanilla face of the group; a report of
how far it is from the authors' own faces on NPCs held out of the fit, how recognisable the NPCs stay and how close
the faces come to the corpus's style; and a review sheet (work/mappings/).

A pool (corpus.toml, [[pool]]) fits one mapping over several race groups of one sex, with the race as a category,
for a corpus too small for a mapping per race. Each member race then uses the pool's mapping, unless it has enough
pairs of its own and the pool says prefer_own. A race and sex still without a mapping gets one of its own, fitted
the same way over its related races' pairs (corpus.toml, [related]; borrow_related).

It also works out the gaunt shape vampire-race NPCs get on top of their living race's new face (vampires.py), from
the vanilla faces and their records, and saves it as mappings/vampire_gaunt.npz."""
import json
import re
from pathlib import Path

import numpy as np

from .corpus import group_parts, lender_weight, list_settings, min_group_size, related_races
from .i18n import tr, trn
from .mapping import FaceMapping, vertex_error
from .records import base_race, load_npcs
from .render import render, sheet
from .seed import npc_rng
from .shared import game_files, source_key


POOL_MIN_PAIRS = 10     # held-out comparison needs training folds of 5 or more NPCs; below 10 it means little


def review_sheet(m, V, O, ids, mods, weights, vamp, tris, use_v, n=4, races=None):
    """Rows: the vanilla face, the overhaul face, the prediction, the prediction with seeded detail (a restyle
    mapping draws none: the last two are the same)."""
    P = np.asarray(O).mean(axis=0).reshape(-1, 3)        # the faces, not m.o_mean: a delta mapping's mean is a change
    c = (P.max(0) + P.min(0)) / 2
    frame = (c, max(np.ptp(P[:, 0]), np.ptp(P[:, 2])) / 2 * 1.15)
    picks = np.linspace(0, len(V) - 1, n).astype(int)
    imgs, labels = [], []
    for i in picks:
        plugin, oid = str(ids[i]).split(":")
        pred = m.predict(V[i] if (use_v or m.own_face) else None, weight=weights[i], mod=mods[i],
                         race="" if races is None else races[i])
        new = pred + m.detail(npc_rng(plugin, int(oid, 16)))
        for face, text in ((V[i], tr("Vanilla: {npc}").format(npc=ids[i])), (O[i], str(mods[i])[:20]),
                           (pred, tr("Predicted")), (new, tr("Predicted, with detail"))):
            imgs.append(render(np.asarray(face).reshape(-1, 3), tris, "front", 200, frame))
            labels.append(text)
    return sheet(imgs, labels, cols=4)


_REGIONS = {}     # (pair files with their stamps) -> (face regions or None, why none)


def regions_for(files, out=None, name=None):
    """(face regions, None) on the layout of pair files `files` (regions.face_regions, from their average vanilla
    head and landmarks), or (None, why): "old" when the files were made before the vanilla step recorded the
    landmarks, "no_marks" when none of their vanilla heads has eyes and a mouth to place them by. With `out` and
    `name`, a picture of the regions is saved as regions\\<name>.png there."""
    from .fingerprint import stamp
    from .regions import face_regions, regions_picture
    key = tuple(sorted((str(f), tuple(stamp(f) or ())) for f in files))       # rewritten files are read again
    if key not in _REGIONS:
        parts = [np.load(f) for f in files]
        if not all("marks" in d for d in parts):
            _REGIONS[key] = (None, "old", None, None)
            return _REGIONS[key][:2]
        V = np.concatenate([d["vanilla"].reshape(len(d["ids"]), -1, 3) for d in parts]).astype(np.float64)
        M = np.concatenate([d["marks"] for d in parts]).astype(np.float64)
        ok = ~np.isnan(M).any(axis=(1, 2))
        mean = V.mean(axis=0)
        regions = face_regions(mean, parts[0]["tris"], M[ok].mean(axis=0)) if ok.any() else None
        _REGIONS[key] = (regions, None if regions else "no_marks", mean, parts[0]["tris"])
    regions, why, mean, tris = _REGIONS[key]
    if regions and out is not None and name:
        (Path(out) / "regions").mkdir(exist_ok=True)
        regions_picture(mean, tris, regions).save(Path(out) / "regions" / f"{name}.png")
    return regions, why


def say_no_regions(why, name):
    """Why a mapping's report has no per-region errors."""
    if why == "old":
        print(tr("The pairs were made before the vanilla step recorded where the eyes and mouth are, so the report "
                 "has no per-region errors. Run the vanilla step again to get them."))
    elif why == "no_marks":
        print(tr("{name}: none of its vanilla heads has eyes and a mouth to place the face regions by, so its report "
                 "has no per-region errors.").format(name=name))


def region_report(cv, best):
    """Report entries for mapping `best`'s cross-validation `cv`: {"regions": {region: {error, position, size, shape,
    and "average": the same for the average face}}, "face_error", "face_error_average"}; empty without regions."""
    from .regions import MEASURES, face_error
    if "regions" not in cv or face_error(cv["regions"][best]) is None:
        return {}
    mine, avg = cv["regions"][best], cv["ref_regions"]
    return {"regions": {r: {**dict(zip(MEASURES, vals)),
                            "average": dict(zip(MEASURES, avg[r])) if r in avg else None}
                        for r, vals in mine.items()},
            "face_error": face_error(mine), "face_error_average": face_error(avg)}


def print_regions(entry):
    """One line: the face's error, then each region's (with the average face's), for a report entry."""
    from .regions import FACE, REGION_TEXT
    if not entry.get("regions"):
        return
    def item(r):
        e, a = entry["regions"][r], entry["regions"][r]["average"] or {}
        return tr("{region} {err:.3f} ({avg:.3f}), shape {shape:.3f} ({avg_shape:.3f})").format(
            region=tr(REGION_TEXT[r]), err=e["error"], avg=a.get("error", float("nan")), shape=e["shape"],
            avg_shape=a.get("shape", float("nan")))
    parts = [item(r) for r in FACE if r in entry["regions"]]
    print("  " + tr("Face (eyes, nose, mouth, cheeks, chin, forehead) off by {err:.3f} units (average face "
                    "{avg:.3f}). By region, with the average face's: {regions}.").format(
        err=entry["face_error"], avg=entry["face_error_average"], regions="; ".join(parts)))


def vanilla_faces(work, groups):
    """(faces (m, d), races (m,)) of every vanilla face of `groups` (race_sex_layout names) the vanilla step saved;
    a group it has no file for adds none."""
    faces, races = [], []
    for grp in groups:
        f = Path(work) / "vanilla" / f"{grp}.npz"
        if not f.is_file():
            continue
        d = np.load(f)
        faces.append(d["verts"].reshape(len(d["ids"]), -1).astype(np.float64))
        races += [group_parts(grp)[0]] * len(d["ids"])
    if not faces:
        return None, None
    return np.concatenate(faces), np.array(races)


RS_FOLDS = 5


def restyle_scores(V, O, V_all, races, all_races, mods, ids, w, paired, regions=None, tris=None):
    """The report's measures of a restyle mapping over these faces (see FaceMapping.restyled's arguments):
      error         mean vertex distance from the authors' own face, on paired NPCs held out of the fit (RS_FOLDS
                    folds; an NPC's heads stay in one fold), with "references": the same for the vanilla face as it
                    is, the vanilla face plus the average change (delta) and the average face;
      identity      how well the distances between the NPCs' faces survive (correlation of every pair's distance,
                    vanilla against new, on the face regions; 1 = every NPC as like and unlike the others as before),
                    over the group's NPCs that have no overhaul (`paired`: (m,) True for those that do), within each
                    race and averaged by how many NPCs each has;
      spread        how far the new faces vary from their race's average, against the corpus's faces of that race
                    (1 = as much), averaged the same way;
      regions etc.  per-region errors, as region_report gives them, when `regions` is given."""
    n = len(V)
    keys = np.asarray(ids).astype(str)
    uniq = np.unique(keys)
    order = np.random.default_rng(0).permutation(len(uniq))
    fold_of = {uniq[j]: i % RS_FOLDS for i, j in enumerate(order)}
    fold = np.array([fold_of[k] for k in keys])
    err, ref = np.full(n, np.nan), {"vanilla_as_is": np.full(n, np.nan), "shift": np.full(n, np.nan),
                                   "average": np.full(n, np.nan)}
    rows, avg_rows = {}, {}
    for f in range(RS_FOLDS):
        te, tr = fold == f, fold != f
        if not te.any() or tr.sum() < 5:
            continue
        m = FaceMapping.restyled("cv", V[tr], O[tr], V_all, races=races[tr], all_races=all_races, mods=mods[tr],
                                 weights=w[tr], tris=tris)
        shift = np.average(O[tr] - V[tr], axis=0, weights=w[tr])
        avg = np.average(O[tr], axis=0, weights=w[tr])
        for i in np.where(te)[0]:
            pred = m.predict(V[i], race=races[i])
            err[i] = vertex_error(pred, O[i])
            ref["vanilla_as_is"][i] = vertex_error(V[i], O[i])
            ref["shift"][i] = vertex_error(V[i] + shift, O[i])
            ref["average"][i] = vertex_error(avg, O[i])
            if regions:
                from .regions import region_errors
                rows[i], avg_rows[i] = region_errors(pred, O[i], regions), region_errors(avg, O[i], regions)
    ok = ~np.isnan(err)
    out = {"error": float(np.average(err[ok], weights=w[ok])) if ok.any() else None,
           "references": {k: float(np.average(v[ok], weights=w[ok])) for k, v in ref.items()} if ok.any() else {}}
    if regions and rows:
        cv = {"regions": {"restyle": _avg_regions(rows, w)}, "ref_regions": _avg_regions(avg_rows, w)}
        out.update(region_report(cv, "restyle"))
    m = FaceMapping.restyled("all", V, O, V_all, races=races, all_races=all_races, mods=mods, weights=w, tris=tris)
    new_ones = ~np.asarray(paired, dtype=bool)
    face = np.concatenate([regions[r] for r in regions if r != "rest"]) if regions else None
    pick = (lambda X: X.reshape(len(X), -1, 3)[:, face].reshape(len(X), -1)) if face is not None else (lambda X: X)
    ident, spread, counts = [], [], []
    for r in sorted(set(all_races[new_ones])):     # within each race: a race's own shift isn't a likeness
        mine = new_ones & (all_races == r)
        if mine.sum() < 3:
            continue
        Vn = V_all[mine]
        g = pick(np.array([m.predict(v, race=r) for v in Vn]))
        o = pick(O[races == r]) if (races == r).sum() >= 3 else pick(O - np.array(
            [O[races == x].mean(axis=0) for x in races]))           # too few of its own: every race's, centred
        ident.append(_distance_correlation(pick(Vn), g))
        spread.append(float(np.linalg.norm(g - g.mean(axis=0), axis=1).mean()
                            / max(np.linalg.norm(o - o.mean(axis=0), axis=1).mean(), 1e-12)))
        counts.append(int(mine.sum()))
    if counts:
        out["identity"] = float(np.average(ident, weights=counts))
        out["spread"] = float(np.average(spread, weights=counts))
    return out


def _avg_regions(rows, w):
    """{region: (error, position, size, shape)} averaged over {pair index: region_errors}, weighted."""
    idx = sorted(rows)
    names = sorted({r for i in idx for r in rows[i]})
    return {r: tuple(float(np.average([rows[i][r][k] for i in idx if r in rows[i]],
                                      weights=[w[i] for i in idx if r in rows[i]])) for k in range(4))
            for r in names}


def _distance_correlation(A, B):
    """Correlation between the distances of every pair of rows of A and of B (through the Gram matrices)."""
    def dists(X):
        X = X - X.mean(axis=0)
        g = X @ X.T
        sq = np.diag(g)
        return np.sqrt(np.clip(sq[:, None] + sq[None, :] - 2 * g, 0, None))[np.triu_indices(len(X), 1)]
    a, b = dists(A), dists(B)
    return float(np.corrcoef(a, b)[0, 1]) if a.std() > 0 and b.std() > 0 else 1.0


def fit_restyle(name, files, work, out, by_form, race_weight=None, same_as=None, extra_groups=()):
    """A restyle mapping over the pairs in `files` (one sex, one head layout) and every vanilla face of their groups
    and of `extra_groups` (a race borrowing with no pairs of its own), saved as mappings/<name>.npz with its review
    sheet. race_weight: {race: how much each of its pairs counts} (1 for races not named); same_as: {race: trained
    race} for a pool. Without the vanilla step's faces, the pairs' own vanilla faces stand in. Returns its report
    entry."""
    parts = [np.load(f) for f in files]
    V = np.concatenate([d["vanilla"].reshape(len(d["ids"]), -1) for d in parts]).astype(np.float64)
    O = np.concatenate([d["overhaul"].reshape(len(d["ids"]), -1) for d in parts]).astype(np.float64)
    ids = np.concatenate([d["ids"] for d in parts])
    mods = np.concatenate([d["mods"] for d in parts]).astype(str)
    race = np.concatenate([[group_parts(f.stem)[0]] * len(d["ids"]) for f, d in zip(files, parts)])
    groups = list(dict.fromkeys([f.stem for f in files] + list(extra_groups)))
    V_all, all_races = vanilla_faces(work, groups)
    if V_all is None:                             # no vanilla step output: the pairs' own vanilla faces
        V_all, all_races = V, race
    rw = np.array([(race_weight or {}).get(r, 1.0) for r in race])
    single = len(set(race) | set(all_races)) == 1
    races_in, all_in = (None, None) if single else (race, all_races)
    paired_ids = set(map(str, ids))
    vfiles = [Path(work) / "vanilla" / f"{grp}.npz" for grp in groups]
    vids = (np.concatenate([np.load(f)["ids"].astype(str) for f in vfiles if f.is_file()])
            if any(f.is_file() for f in vfiles) else ids.astype(str))
    regions = regions_for(files, out, name)[0]
    scores = restyle_scores(V, O, V_all, race if races_in is not None else np.array([""] * len(V)),
                            all_races if all_in is not None else np.array([""] * len(V_all)), mods, ids, rw,
                            np.array([i in paired_ids for i in vids]), regions, parts[0]["tris"])
    m = FaceMapping.restyled(name, V, O, V_all, races=races_in, all_races=all_in, mods=mods, weights=rw,
                             tris=parts[0]["tris"])
    for r, trained in (same_as or {}).items():           # a race with no pairs drawn like a trained one
        if r in (m.rs_races or []) and trained in m.rs_races:
            m.rs_d[m.rs_races.index(r)] = m.rs_d[m.rs_races.index(trained)]
    if same_as:
        m.same_as = {"race": {r: t for r, t in same_as.items() if r not in (m.rs_races or [])}}
    m.save(out / f"{name}.npz")
    weights = np.array([by_form[str(i)].weight if str(i) in by_form else 50.0 for i in ids])
    review_sheet(m, V, O, ids, mods, weights, None, parts[0]["tris"], True,
                 races=None if single else race).save(out / f"{name}_review.png")
    return {"pairs": len(ids), "best": "restyle", "vanilla_faces": len(V_all), **scores}


def say_restyle(name, entry):
    """The log line for a restyle mapping's report entry."""
    refs = entry.get("references") or {}
    if entry.get("error") is not None and refs:
        print(tr("{group}: off by {err:.3f} units from the authors' own faces on unseen NPCs (delta {shift:.3f}, "
                 "average face {avg:.3f}, vanilla as it is {van:.3f}).").format(
            group=name, err=entry["error"], shift=refs["shift"], avg=refs["average"], van=refs["vanilla_as_is"]))
    if entry.get("identity") is not None:
        print("  " + tr("The NPCs stay {ident:.0%} as like and unlike each other as their own faces are, and their "
                        "faces vary {spread:.0%} as much as the corpus's.").format(
            ident=max(entry["identity"], 0.0), spread=entry["spread"]))
    print_regions(entry)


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
    warned = False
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
        regions, why = regions_for([f], out, group)
        if why and (why != "old" or not warned):
            say_no_regions(why, group)
            warned = warned or why == "old"
        vamp = int(sum(1 for i in d["ids"] if str(i) in by_form
                       and by_form[str(i)].race != base_race(by_form[str(i)].race)))
        entry = fit_restyle(group, [f], work, out, by_form)
        if entry is None:
            print(tr("{group}: the vanilla step has no faces for it, so it gets no mapping. Run the vanilla step "
                     "again.").format(group=group))
            report[group] = {"pairs": n, "status": "no_vanilla"}
            continue
        report[group] = {**entry, "vampire_race": vamp}
        say_restyle(group, report[group])
    forget_borrowing(report)
    save_gaunt(work, out, by_form)
    for pool in load_pools(getattr(args, "corpus", None)):
        fit_pool(pool, src, out, report, by_form, min_pairs, getattr(args, "workers", None))
    if settings and settings["related"]:
        borrow_related(settings["related"], src, out, report, by_form, min_pairs, getattr(args, "workers", None))
    rfile.write_text(json.dumps(report, indent=1), encoding="utf-8")


def save_gaunt(work, out, by_form):
    """mappings/vampire_gaunt.npz from work/vanilla (vampires.gaunt_shapes), and one line on what it holds."""
    from .vampires import GAUNT_FILE, gaunt_shapes, save
    shapes = gaunt_shapes(sorted((Path(work) / "vanilla").glob("*.npz")),
                          lambda i: i in by_form and by_form[i].race != base_race(by_form[i].race))
    if not shapes:
        (out / GAUNT_FILE).unlink(missing_ok=True)
        print(tr("No vanilla vampire faces to measure the vampire look from, so vampire-race NPCs get no faces."))
        return
    save(out / GAUNT_FILE, shapes)
    own = sorted({k.rsplit("_", 1)[0] for k, (_, _, kind) in shapes.items() if kind == "own"})
    n = sum(v for k, (_, v, kind) in shapes.items() if kind == "own")
    print(trn("The vampire look is measured from {n} vanilla vampire face.",
              "The vampire look is measured from {n} vanilla vampire faces.", n).format(n=n)
          + " " + trn("{k} race and sex has enough of them for a shape of its own; the others take the shape "
                      "shared by every race of their sex.",
                      "{k} races and sexes have enough of them for a shape of their own; the others take the shape "
                      "shared by every race of their sex.", len(own)).format(k=len(own)))


def load_pools(corpus_file):
    """[pool dict] from corpus.toml's [[pool]] tables: name, sex ("F"/"M"), races, prefer_own (default false), and
    inputs: no longer used (every mapping is a restyle mapping; a pool that sets it is told so);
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


def _fit_pooled(name, files, out, by_form, least, allowed=None, same_as=None, workers=None, race_weight=None,
                extra_groups=()):
    """One restyle mapping over the pairs in `files` (one sex, one head layout) and the vanilla faces of their races
    and of `extra_groups`, each race kept apart (fit_restyle), saved as mappings/<name>.npz with its review sheet.
    race_weight: {race: how much each of its pairs counts} (1 for races not named). Returns its report entry, or None
    when the files hold fewer than `least` pairs or there are no vanilla faces. `allowed` and `workers` are no longer
    used (the mapping step makes only restyle mappings)."""
    n = sum(len(np.load(f)["ids"]) for f in files)
    if n < least:
        return None
    entry = fit_restyle(name, files, Path(out).parent, out, by_form, race_weight, same_as, extra_groups)
    if entry is None:
        return None
    race = np.concatenate([[group_parts(f.stem)[0]] * len(np.load(f)["ids"]) for f in files])
    return {"pool": True, "sex": group_parts(files[0].stem)[1], **entry,
            "races": {r: int((race == r).sum()) for r in sorted(set(race))}}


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
    if pool.get("inputs"):
        print(tr("Pool {pool}: its inputs setting is no longer used. Every mapping now keeps each NPC's own face and "
                 "redraws it in the corpus's style.").format(pool=name))
    layout_of = group_parts(files[0].stem)[2]
    extra = [f"{r}_{sex}_{layout_of}" for r in sorted(races | set(pool.get("same_as", {})))]
    entry = _fit_pooled(name, files, out, by_form, POOL_MIN_PAIRS, None, pool.get("same_as"), workers,
                        extra_groups=extra)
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
          )
    say_restyle(name, entry)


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


def _related_pool(files, races, sex):
    """{layout: [pair files]} of `races` and `sex`."""
    per = {}
    for f in files:
        r, s, lay = group_parts(f.stem)
        if r in races and s == sex:
            per.setdefault(lay, []).append(f)
    return per


def borrow_related(related, src, out, report, by_form, min_pairs, workers=None):
    """A mapping of its own for every [related] race and sex that has none after the own fits and the [[pool]]s,
    named "related-<race>-<sex>-<layout>": fitted over the pairs of its related races (race as a category, so the
    race keeps its own average change), its own pairs counting fully and the other races' at corpus.lender_weight
    (LENDER_SHARE, 50%, more when the pool would count fewer than min_pairs). The related races are the first set the
    race is in; when they have fewer than min_pairs (and POOL_MIN_PAIRS) pairs on that head layout, every race in any
    set lends (on the same layout, so only races sharing the head). A race gets one on each layout it has pairs on,
    or with no pairs of that sex at all, on the layout of its vanilla heads (work/vanilla), else on the layout of its
    first set with the most pairs; then the mapping may only use the delta inputs, so its NPCs keep their own faces
    plus the related races' average change."""
    least = max(min_pairs, POOL_MIN_PAIRS)
    files = sorted(src.glob("*.npz"))
    counts = {f: len(np.load(f)["ids"]) for f in files}
    everyone = list(dict.fromkeys(r for rs in related.values() for r in rs))
    heads = sorted((src.parent / "vanilla").glob("*.npz"))    # the vanilla step's groups: each race's own head
    taken = set()
    for race in everyone:
        label, races = related_races(related, race)
        for sex in ("F", "M"):
            if _has_mapping(report, race, sex):
                continue
            near, wide = _related_pool(files, races, sex), _related_pool(files, everyone, sex)
            mine = {lay for lay, fs in wide.items() if any(group_parts(f.stem)[0] == race for f in fs)}
            if not mine:                              # no pairs of its own: its vanilla heads' layout, else its set's
                mine = set(_related_pool(heads, {race}, sex))
                if not mine and near:
                    mine = {max(sorted(near), key=lambda lay: sum(counts[f] for f in near[lay]))}
                if not mine:
                    print(tr("{race} ({sex}): it has no pairs and no vanilla heads that show its head layout, so it "
                             "gets no mapping.").format(race=race, sex=sex))
                    continue
            for layout in sorted(mine):
                here, widened = near.get(layout, []), False
                if sum(counts[f] for f in here) < least:
                    here, widened = wide.get(layout, []), True
                n = sum(counts[f] for f in here)
                own = sum(counts[f] for f in here if group_parts(f.stem)[0] == race)
                if n < least:
                    print(trn("{race} ({sex}): {n} pair across every related race is fewer than {min}, so it gets "
                              "no mapping.",
                              "{race} ({sex}): {n} pairs across every related race is fewer than {min}, so it gets "
                              "no mapping.", n).format(race=race, sex=sex, n=n, min=least))
                    continue
                name = base = f"related-{race}-{sex}-{layout}"
                i = 2
                while name in report or name in taken:
                    name, i = f"{base}-{i}", i + 1
                taken.add(name)
                lw = lender_weight(own, n - own, least)
                lenders = sorted({group_parts(f.stem)[0] for f in here} - {race})
                entry = _fit_pooled(name, here, out, by_form, least, workers=workers,
                                    race_weight={r: lw for r in lenders}, extra_groups=[f"{race}_{sex}_{layout}"])
                if entry is None:
                    print(tr("{race} ({sex}): the vanilla step has no faces for its related races, so it gets no "
                             "mapping. Run the vanilla step again.").format(race=race, sex=sex))
                    continue
                report[name] = {**entry, "related": label, "borrower": race, "lenders": lenders,
                                "lender_weight": lw, "widened": widened}
                group = f"{race}_{sex}_{layout}"
                report[group] = {**report.get(group, {"pairs": 0, "status": "too_few"}), "mapping": name}
                print(trn("{race} ({sex}): a mapping of its own over {n} pair of its related races.",
                          "{race} ({sex}): a mapping of its own over {n} pairs of its related races.", n).format(
                    race=race, sex=sex, n=n)
                      + " " + trn("{k} of them is its own.", "{k} of them are its own.", own).format(k=own)
                      + (" " + tr("Its first related set ({set}) had too few pairs, so every related race lent "
                                  "to it.").format(set=label) if widened else "")
                      + ("" if lw >= 1 else " " + tr("The other races' pairs count {pct:.0%} each.").format(pct=lw)))
                say_restyle(name, entry)
