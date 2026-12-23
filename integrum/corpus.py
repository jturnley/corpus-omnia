"""The corpus step: gather the realistic heads the model learns from (SCOPE.md, step 2).

Reads loose FaceGen heads from the mods allowed in corpus.toml (heads packed in BSAs aren't read yet), groups them by
head layout, race and sex, aligns each group (rigid, no scaling) and writes work/corpus/<group>.npz. An entry with
sex = "F" or "M" gives only women's or men's faces, so men and women can each take the style of their own mods; a sex
no entry gives faces of gets no groups, and its NPCs keep the faces they have.

Three kinds of source:
  - an MO2 mod (the default): its heads as Corpus Renovatum converted them to HPH+ (base "HPH+"), or its own heads;
  - kind = "recast": a Recast face pack read from a folder (recast.py);
  - kind = "cotr": FaceGen heads on the COtR head in a folder (the Skyrim Refined series), carried onto HPH+ through
    the COtR head part's TRI (`base_female`, `base_male`; cotr.py);
  - kind = "folder": FaceGen heads on the vanilla head layout in a folder, such as an extracted download that isn't
    installed (Bijin NPCs, Bijin Warmaidens, Bijin Wives). `glob` picks the files under `path`; each is carried onto
    HPH+ with the same fit as the game's own vanilla heads (vanilla.py), so a pre-HPH face mod becomes a corpus.
"""
import csv
import json
import tomllib
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from .facegen import FACEGEOM, layout_key, parse_name, read_head
from .geometry import rigid_align
from .i18n import noop, tr, trn
from .records import base_race, is_child, load_npcs
from .shared import (MEN_REPORTS, WOMEN_REPORTS, NoModsFolder, game_files, hph, renovatum_dirs, renovatum_output, report,
                     source_key)


# Skip reasons are stored as these English keys; only the display is translated.
SKIP_TEXT = {
    "no record": noop("no winning NPC record"),
    "child or no race": noop("a child, or no race"),
    "no head shape": noop("no head shape in the file"),
    "rotated": noop("a rotated head shape"),
    "no head file": noop("the pack has no head file for its clone"),
    "not an HPH head": noop("not on High Poly Head's layout"),
    "not a UBE head": noop("not on UBE's head"),
    "no vanilla head": noop("not on the vanilla human head (beast races and custom heads)"),
    "head not skinned to the head bone": noop("head not skinned to the head bone"),
    "duplicate": noop("the same NPC twice from one source"),
    "covered": noop("an earlier source already has this NPC"),
    "other sex": noop("its source gives faces of the other sex only"),
    "no COtR head": noop("not on the COtR head"),
    "head in another frame": noop("a rotated head shape on the COtR head"),
    "COtR head far from HPH+": noop("the COtR head lies too far from HPH+ to carry a face across"),
}


def group_name(layout, race, female):
    return f"{race}_{'F' if female else 'M'}_{layout}"


SEXES = ("F", "M")


def entry_sex(entry, path=None):
    """The sex a corpus list entry gives faces of: "F" (women only), "M" (men only) or None (both, when it has no
    `sex`). Stops with a message for any other value."""
    sex = entry.get("sex")
    if sex is None:
        return None
    if isinstance(sex, str) and sex.strip().upper() in SEXES:
        return sex.strip().upper()
    raise SystemExit(tr("{file}: {mod} has sex = {value}; it must be \"F\" (women's faces only) or \"M\" (men's "
                        "faces only), or left out for both.").format(file=path or "corpus list",
                                                                     mod=entry.get("name"), value=sex))


def load_config(path):
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    s = cfg.get("settings", {})
    return {"mods": [m["name"] for m in cfg.get("mod", [])],
            # mods that give only one sex's faces ({name: "F" or "M"}): men of one style, women of another
            "sexes": {m["name"]: x for m in cfg.get("mod", []) if (x := entry_sex(m, path))},
            "packs": {m["name"]: m for m in cfg.get("mod", []) if m.get("kind") in ("recast", "folder", "cotr")},
            "base": s.get("base", "HPH+"),
            "converted_by": s.get("converted_by", ""),          # "": Corpus Renovatum's output, found by name
            "max_share_per_mod": float(s.get("max_share_per_mod", 1.0)),
            "min_group_size": int(s.get("min_group_size", 40)),
            # one face per NPC across sources, the first source listed winning (sources that cover the same NPCs,
            # such as an older all-in-one edition of a newer series)
            "one_face_per_npc": bool(s.get("one_face_per_npc", False)),
            "related": cfg.get("related", {})}


DEFAULT_MIN_GROUP_SIZE = 40
SMALLEST_GROUP = 10     # the held-out checks train on 4/5 of a group: fewer faces than this leaves too few to fit


def group_parts(group):
    """(race, sex, layout) of a group name (group_name). Split from the right: a race EditorID may hold underscores
    (kgcSpirit_RACE_Breton), a layout key (facegen.layout_key, "5939-4068cca9") and the sex never do."""
    race, sex, layout = group.rsplit("_", 2)
    return race, sex, layout


def list_settings(path):
    """What the model and mapping steps read from a corpus list: {"min_group_size": int or None (not set),
    "related": {set name: [race EditorID]}}, or None when the list doesn't exist. Stops the step with a message for a
    list that can't be read or a [related] table that isn't sets of race names."""
    if not path or not Path(path).is_file():
        return None
    try:
        with open(path, "rb") as f:
            cfg = tomllib.load(f)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise SystemExit(tr("{file} can't be read as a corpus list ({error}).").format(file=path, error=e))
    related = cfg.get("related", {})
    if not isinstance(related, dict) or not all(
            isinstance(v, list) and v and all(isinstance(r, str) and r.strip() for r in v)
            for v in related.values()):
        raise SystemExit(tr("{file}: each entry of [related] must be a list of race EditorIDs, for example "
                            "human = [\"NordRace\", \"ImperialRace\", \"BretonRace\"].").format(file=path))
    size = cfg.get("settings", {}).get("min_group_size")
    if size is not None and (not isinstance(size, int) or isinstance(size, bool) or size < SMALLEST_GROUP):
        raise SystemExit(tr("{file}: min_group_size must be a whole number of {min} or more.").format(
            file=path, min=SMALLEST_GROUP))
    return {"min_group_size": size, "related": {str(k): list(dict.fromkeys(v)) for k, v in related.items()}}


def min_group_size(args, settings):
    """--min-group-size when given, else the corpus list's min_group_size, else 40. Below SMALLEST_GROUP the
    held-out checks have too few faces to train on, so a smaller number stops the step."""
    given = getattr(args, "min_group_size", None)
    if given is not None:
        if given < SMALLEST_GROUP:
            raise SystemExit(tr("--min-group-size must be {min} or more.").format(min=SMALLEST_GROUP))
        return given
    return (settings or {}).get("min_group_size") or DEFAULT_MIN_GROUP_SIZE


LENDER_SHARE = 0.5     # how much a related race's lent face counts against a borrowing race's own


def lender_weight(own, lent, least):
    """How much each lent face counts when a race's `own` faces are pooled with `lent` faces of its related races:
    LENDER_SHARE, raised just enough for the pool to count `least` faces (own + weight x lent), and never above 1.
    1 when nothing is lent, or when the race has no faces of its own to favour (every face in the pool is lent, so
    a weight would change nothing)."""
    if lent <= 0 or own <= 0:
        return 1.0
    w = LENDER_SHARE
    if own + w * lent < least:
        w = min(1.0, (least - own) / lent)
    return float(w)


def related_races(related, race):
    """(set name, [races]) of the first [related] set that lists `race`, or (None, [])."""
    for name, races in related.items():
        if race in races:
            return name, races
    return None, []


def align_group(X, iterations=3):
    """Generalised Procrustes: every head rigidly fitted to the group's mean, a few times over."""
    X = [np.asarray(x, dtype=np.float64) for x in X]
    mean = X[0]
    for _ in range(iterations):
        X = [rigid_align(x, mean) for x in X]
        mean = np.mean(X, axis=0)
    return np.stack(X)


# Corpus Renovatum's reports, one row per FaceGen head it looked at: the women's heads, then the men's.
HPHP_REPORTS = ((WOMEN_REPORTS, "kind", "HPH"), (MEN_REPORTS, "layout", "HPH male"))


def hphp_heads(output_dir, mods, target="HPH+"):
    """{mod: [path of its head's HPH+ conversion]}: the heads Corpus Renovatum converted to High Poly Head+ from each
    mod, read from its reports. Those are the heads the game shows, built with the same fit the game's head uses.
    `target` "UBE": those it converted to UBE's head instead."""
    out = defaultdict(list)
    for names, col, kind in HPHP_REPORTS:
        path = report(output_dir, names)
        if path is None:
            continue
        with open(path, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                if row["source"] in mods and row["status"] == "ok" and row[col] == kind \
                        and (row.get("target") == "UBE") == (target == "UBE"):
                    out[row["source"]].append(Path(output_dir) / row["file"])
    return out


def _folders(renovatum):
    """Corpus Renovatum's output folders as a list: none, one path, or shared.renovatum_dirs's list."""
    return [Path(d) for d in (renovatum if isinstance(renovatum, (list, tuple)) else [renovatum]) if d]


def ube_files(mods, cfg, renovatum, have):
    """[head path] of one or more mods' heads Corpus Renovatum converted to UBE's head, for the NPCs without an HPH+
    conversion (`have`: those there is one for): with only UBE heads made, the corpus is read from them. A corpus list
    that names its own converted_by mod means that mod alone."""
    if cfg.get("base") != "HPH+" or cfg.get("converted_by"):
        return []
    taken, out = {parse_name(p) for p in have if Path(p).is_file()}, []
    for d in _folders(renovatum):
        for paths in hphp_heads(d, mods, "UBE").values():
            for p in paths:
                if parse_name(p) not in taken and p.is_file():
                    taken.add(parse_name(p))
                    out.append(p)
    return sorted(out)


def source_files(mods_dir, mods, cfg, renovatum=None):
    """{mod: [FaceGen head paths]}: each mod's own heads, or with base HPH+ their conversions in Corpus Renovatum's
    output (`converted_by` in the mods folder, else `renovatum`, else found by name in the mods folder)."""
    if cfg.get("base") == "HPH+":
        if cfg.get("converted_by") and mods_dir:
            out = Path(mods_dir) / cfg["converted_by"]
        else:
            dirs = _folders(renovatum)
            if dirs:
                found, taken = defaultdict(list), set()
                for d in dirs:                    # a head in two of them (a men's output of its own) is read once
                    for mod, paths in hphp_heads(d, mods).items():
                        new = [p for p in paths if parse_name(p) not in taken]
                        found[mod] += new
                        taken |= {parse_name(p) for p in new if p.is_file()} if len(dirs) > 1 else set()
                return found
            out = renovatum_output(mods_dir) if mods_dir else None
        if out is None:
            raise NoModsFolder()
        return hphp_heads(out, mods)
    if not mods_dir:
        raise NoModsFolder()
    return {mod: sorted((Path(mods_dir) / mod / FACEGEOM).glob("*/*.nif")) for mod in mods}


def _items(src, mods_dir, mod, cfg, npcs, by_edid, renovatum=None, refs=None):
    """(npc or None, task) per head of one corpus mod. read_item(task) gives (verts, tris) or (None, reason); a task
    is a plain tuple, so it can be read in a worker process. `src` is the game's shared.source_key; `refs()` gives the
    meshes a UBE head is carried onto HPH+ through (ube.references), asked for only when there is such a head."""
    pack = cfg.get("packs", {}).get(mod)
    if pack and pack.get("kind") == "cotr":    # COtR-head FaceGen heads in a folder, carried onto HPH+ (cotr.py)
        for path in sorted(Path(pack["path"]).glob(pack.get("glob", "**/FaceGeom/*/*.nif"))):
            key = parse_name(path)
            npc = npcs.get(key) if key else None
            sex = None if npc is None else ("F" if npc.female else "M")
            base = None if sex is None else pack["base_female" if sex == "F" else "base_male"]
            yield npc, ("cotr", src, base, sex, str(path))
        return
    if pack and pack.get("kind") == "folder":  # vanilla-layout FaceGen heads in a folder, carried onto HPH+
        for path in sorted(Path(pack["path"]).glob(pack.get("glob", "**/FaceGeom/*/*.nif"))):
            key = parse_name(path)
            npc = npcs.get(key) if key else None
            yield npc, ("folder", src, None if npc is None else ("F" if npc.female else "M"), str(path))
        return
    if pack:                                   # a Recast face pack: heads keyed to the vanilla NPC they replace
        from .recast import pack_heads
        for target, _face, path in pack_heads(pack["path"], pack["plugin"]):
            yield by_edid.get(target.lower()), ("recast", src, None if path is None else str(path))
        return
    paths = sorted(source_files(mods_dir, [mod], cfg, renovatum).get(mod, []))
    ube = ube_files([mod], cfg, renovatum, paths) if refs else []
    replaced = {parse_name(p) for p in ube}
    for path in paths:
        key = parse_name(path)
        if key in replaced:                    # its HPH+ conversion is gone from the disk; the UBE one is read
            continue
        yield (npcs.get(key) if key else None), ("head", str(path), key)
    for path in ube:
        key = parse_name(path)
        yield (npcs.get(key) if key else None), ("ube", tuple(refs()), str(path))


_CONVERTERS = {}   # this process's head converters, built on first use (each worker builds its own)


def _converter(kind, *key):
    if (kind, *key) in _CONVERTERS:
        return _CONVERTERS[(kind, *key)]
    from .vanilla import HPHP_HEAD, VANILLA_HEAD, VanillaArchive, VanillaToHPHP
    gamefiles = hph("gamefiles")
    if kind == "cotr":                         # the COtR head part's expression TRI for one sex, onto HPH+
        from .cotr import CotrToHPHP
        src, base, sex = key
        g = game_files(src)
        hphp = g.find(HPHP_HEAD[sex])
        if hphp is None:
            raise FileNotFoundError(HPHP_HEAD[sex])
        conv = CotrToHPHP(base, hphp)
    elif kind == "folder":                     # the vanilla head mesh from the base game's archive, onto HPH+
        src, sex = key
        g = game_files(src)
        hphp = g.find(HPHP_HEAD[sex])
        if hphp is None:
            raise FileNotFoundError(HPHP_HEAD[sex])
        arc = VanillaArchive(g.game_data)
        conv = VanillaToHPHP(sex, arc.extract(gamefiles.norm(VANILLA_HEAD[sex])), hphp)
    else:                                      # "recast": HPH heads onto HPH+
        from .recast import HPHToHPHP
        (src,) = key
        heads = hph("heads")
        g = game_files(src)
        conv = HPHToHPHP(g.find(heads.HPHP_NIF_REL), g.find(heads.PREDATOR_REF_REL))
    _CONVERTERS[(kind, *key)] = conv
    return conv


def read_item(task):
    """(verts, tris) of one corpus head, or (None, reason key): see _items."""
    kind = task[0]
    if kind == "head":
        _, path, key = task
        head, why = read_head(Path(path), *key)
        return (head.verts, head.tris) if head else (None, why)
    if kind == "ube":                          # a UBE head Corpus Renovatum made, carried back onto HPH+ (ube.py)
        from .ube import bridge
        _, refs, path = task
        conv = bridge(refs)
    elif kind == "recast":
        _, src, path = task
        if path is None:
            return None, "no head file"
        conv = _converter("recast", src)
    elif kind == "cotr":
        _, src, base, sex, path = task
        conv = _converter("cotr", src, base, sex)
    else:
        _, src, sex, path = task
        conv = _converter("folder", src, sex)
    verts, why = conv.convert(Path(path))
    return (verts, np.asarray(conv.hp.tris, dtype=np.int64)) if why is None else (None, why)


def collect(mods_dir, mods, npcs, cfg=None, log=print, workers=None, src=None, renovatum=None, refs=None):
    """{group: {"rows": [(n,3)...], "tris": .., "ids": [form..], "mods": [mod..]}} and a skip counter. Each mod's
    heads are read on every core (`workers`); what is kept doesn't depend on how many. `src` is the game's
    shared.source_key (for the packs that convert heads), `renovatum` Corpus Renovatum's output folder or
    folders, `refs` as in _items."""
    from .parallel import pmap
    cfg = cfg or {}
    groups = defaultdict(lambda: {"rows": [], "ids": [], "mods": [], "paths": [], "tris": None})
    skipped = Counter()
    by_edid = {n.edid.lower(): n for n in npcs.values() if n.edid}
    taken = set()                       # NPCs an earlier source gave a face, with one_face_per_npc
    for mod in mods:
        items = list(_items(src, mods_dir, mod, cfg, npcs, by_edid, renovatum, refs))
        log(trn("{mod}: {n} head to read.", "{mod}: {n} heads to read.", len(items)).format(mod=mod, n=len(items)))
        seen, todo = set(), []
        for npc, task in items:
            if npc is None:
                skipped["no record"] += 1
                continue
            if npc.form in seen:
                skipped["duplicate"] += 1
                continue
            seen.add(npc.form)
            if cfg.get("one_face_per_npc") and npc.form in taken:
                skipped["covered"] += 1
                continue
            if is_child(npc.race) or not npc.race:
                skipped["child or no race"] += 1
                continue
            if cfg.get("sexes", {}).get(mod) not in (None, "F" if npc.female else "M"):
                skipped["other sex"] += 1
                continue
            todo.append((npc, task))
        read = pmap(read_item, [t for _, t in todo], workers, progress=tr("Reading heads"))
        for (npc, task), (verts, tris) in zip(todo, read):
            if verts is None:
                skipped[tris] += 1
                continue
            g = groups[group_name(layout_key(len(verts), tris), base_race(npc.race), npc.female)]
            g["rows"].append(np.asarray(verts, dtype=np.float64))
            g["ids"].append(npc.form)
            taken.add(npc.form)
            g["mods"].append(mod)
            # its FaceGen file, whose textures bake's skin choice reads; not a UBE head's, which has UBE's textures
            g["paths"].append("" if task[0] == "ube" else _task_path(task) or "")
            g["tris"] = tris if g["tris"] is None else g["tris"]
    return groups, skipped


CORPUS_VERSION = 2     # raise when the way heads are read, grouped or aligned changes: the next run reads them all
CACHE = "corpus.json"
SETTINGS = "settings.json"   # the corpus list's [related] sets and pack folders, written on every run


def _task_path(task):
    """The head file a read_item task reads (None for a pack entry without one)."""
    return task[1] if task[0] == "head" else task[-1]


def reference_files(cfg, g):
    """The files the corpus packs' heads are carried through, besides the heads themselves: the HPH+ heads, a COtR
    pack's base TRIs, a Recast pack's plugin and patch files and the HPH reference meshes, and the base game's
    archive the vanilla head comes from (folder packs). Their stamps are part of the corpus fingerprint."""
    from .vanilla import BASE_BSA, HPHP_HEAD
    packs = cfg.get("packs") or {}
    if not packs:
        return []
    files = [g.find(HPHP_HEAD[s]) for s in ("F", "M")]
    for pack in packs.values():
        kind = pack.get("kind")
        if kind == "cotr":
            files += [pack.get("base_female"), pack.get("base_male")]
        elif kind == "folder":
            files.append(Path(g.game_data) / BASE_BSA if getattr(g, "game_data", None) else None)
        else:
            heads = hph("heads")
            files += [g.find(heads.HPHP_NIF_REL), g.find(heads.PREDATOR_REF_REL)]
            root = Path(pack["path"])
            files += sorted(p for p in root.glob("*") if p.is_file()) if root.is_dir() else []
    return [Path(f) for f in files if f]


def corpus_fingerprint(cfg, plan, base_heads):
    """What the corpus is made from, as one digest: the corpus list's settings that choose and read heads, every head
    file (path and stamp) with the NPC record it belongs to (form, race, sex), the files the packs' heads are carried
    through (reference_files), and CORPUS_VERSION. `plan`: [(mod, [(npc or None, task)])] from _items."""
    from .fingerprint import digest, stamp
    heads = []
    for mod, items in plan:
        for npc, task in items:
            path = _task_path(task)
            heads.append([mod, None if npc is None else [npc.form, npc.race, bool(npc.female)], task[0],
                          path, stamp(path) if path else None])
    keep = {k: cfg.get(k) for k in ("mods", "packs", "base", "converted_by", "one_face_per_npc")}
    if cfg.get("sexes"):                          # only when set, so a list without any keeps its corpus
        keep["sexes"] = cfg["sexes"]
    return digest("corpus", CORPUS_VERSION, keep, heads, [[str(p), stamp(p)] for p in base_heads])


def _cached(out, key):
    """The last run's corpus when it was made from the same inputs (`key`) and its files are as that run left them,
    else None: {"groups": summary.json's groups, "skipped": ...}."""
    from .fingerprint import same_file
    try:
        c = json.loads((out / CACHE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if c.get("key") != key or not c.get("files"):
        return None
    if not all(same_file(out / name, st) for name, st in c["files"].items()):
        return None
    try:
        return json.loads((out / "summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _recorded_groups(out):
    """The groups the last corpus run wrote (its summary.json): the only .npz files a rebuild may delete."""
    try:
        return list(json.loads((out / "summary.json").read_text(encoding="utf-8"))["groups"])
    except (OSError, ValueError, KeyError, TypeError):
        return []


def run(args):
    """Read every corpus head (on every core), group them by race, sex and head layout and write work/corpus/. The
    result is kept with a fingerprint of what it is made from (corpus_fingerprint); a later run made from the same
    inputs uses it instead of reading every head again, unless --rebuild-all."""
    from .fingerprint import stamp
    cfg = load_config(args.corpus)
    out = Path(args.work) / "corpus"
    out.mkdir(parents=True, exist_ok=True)
    src = source_key(args)
    g = game_files(src)
    print(tr("Reading NPC records from the plugins."))
    npcs = load_npcs(g, getattr(args, "workers", None))
    renovatum = renovatum_dirs(args, g)
    by_edid = {n.edid.lower(): n for n in npcs.values() if n.edid}
    found = []

    def refs():
        if not found:
            from .ube import references
            found.extend(references(g, Path(args.work) / "ube"))
        return found

    def make_plan():
        return [(mod, list(_items(src, g.mods_dir, mod, cfg, npcs, by_edid, renovatum, refs))) for mod in cfg["mods"]]

    try:
        plan = make_plan()
    except FileNotFoundError as e:                # UBE was taken out, but its heads mod is still there
        refs = None
        plan = make_plan()
        if not any(_task_path(task) for _, items in plan for _, task in items):      # nothing else to learn from
            raise
        print(tr("Corpus Renovatum's UBE heads are left out of the corpus: {path} isn't in your load "
                 "order.").format(path=e))
    key = corpus_fingerprint(cfg, plan, reference_files(cfg, g))
    if found:                                     # and how UBE's heads are carried back onto HPH+
        from .fingerprint import digest
        from .ube import key_part
        key = digest(key, key_part(found))
    from_ube = sum(task[0] == "ube" for _, items in plan for _, task in items)
    if from_ube:
        print(trn("{n} head is read from Corpus Renovatum's UBE heads, since it has no High Poly Head+ conversion.",
                  "{n} heads are read from Corpus Renovatum's UBE heads, since they have no High Poly Head+ "
                  "conversion.", from_ube).format(n=from_ube))
    summary = None if getattr(args, "rebuild_all", False) else _cached(out, key)
    if summary is not None:
        print(tr("The corpus hasn't changed since the last run, so its heads are taken from {folder} as they "
                 "are.").format(folder=out))
        groups_summary, skipped = summary["groups"], summary.get("skipped", {})
    else:
        earlier = _recorded_groups(out)
        groups, skipped = collect(g.mods_dir, cfg["mods"], npcs, cfg, workers=getattr(args, "workers", None),
                                  src=src, renovatum=renovatum, refs=refs)
        groups_summary = {}
        for name, grp in sorted(groups.items()):
            X = align_group(grp["rows"])
            # verts: aligned within the group, for the shape model; raw: as read (every head shares the head-bone
            # frame), for pairing with the same NPCs' vanilla heads
            np.savez_compressed(out / f"{name}.npz", verts=X.astype(np.float32), tris=grp["tris"],
                                raw=np.stack(grp["rows"]).astype(np.float32),
                                ids=np.array(grp["ids"]), mods=np.array(grp["mods"]),
                                paths=np.array(grp["paths"]))
            groups_summary[name] = {"heads": len(X), "mods": dict(Counter(grp["mods"]))}
        import os
        now = {os.path.normcase(n) for n in groups_summary}
        for name in earlier:                      # a group the corpus no longer has mustn't be read by later steps
            if os.path.normcase(name) not in now:
                (out / f"{name}.npz").unlink(missing_ok=True)
        (out / "summary.json").write_text(json.dumps({"groups": groups_summary, "skipped": dict(skipped)},
                                                     indent=1), encoding="utf-8")
        files = {f"{name}.npz": stamp(out / f"{name}.npz") for name in groups_summary}
        files["summary.json"] = stamp(out / "summary.json")
        (out / CACHE).write_text(json.dumps({"key": key, "files": files}, indent=1), encoding="utf-8")
    # what later steps need from the corpus list itself, whichever file it was (bake's face tints: tints.py)
    (out / SETTINGS).write_text(json.dumps({"related": cfg.get("related", {}),
                                            "packs": {n: str(p.get("path", "")) for n, p in cfg.get("packs", {}).items()}},
                                           indent=1), encoding="utf-8")
    for name, s in groups_summary.items():
        print(trn("{group}: {n} head.", "{group}: {n} heads.", s["heads"]).format(group=name, n=s["heads"]))
    for k, n in skipped.items():
        print(trn("Skipped {n} head: {reason}.", "Skipped {n} heads: {reason}.", n).format(
            n=n, reason=tr(SKIP_TEXT.get(k, k))))
