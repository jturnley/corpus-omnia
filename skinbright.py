"""Corpus Renovatum's skin brightness: every skin's head, body and hand colour maps brought to the game's own level.

The game draws skin by blending each character's skin tone into the colour map (the same blend for a body's skin
tone and a FaceGen head's tint), and that blend only looks right on a colour map painted as dark as the game's own:
most skins are (BnP, CBBE and Reverie sit within a few percent of it), but some are painted much lighter, ZHIZHEN's
about 1.8 times. Such a skin comes out pale whatever the skin tone, and next to a head or body from another skin (which
OSkin's packs and mixes make common) it doesn't match.

Every head and every body is brought to one level for each sex, the game's own head's, so any head matches any
body; hands and the small _etc maps take their own pack's body factor, and genitals (SOS, The New Gentleman, LDD's
racial ones) the male body's they are painted to match.
Brightness is measured as the 85th percentile of a map's texels' brightness: unlike the mean or median, it is barely
moved by body hair, nipples and markings, which take up very different shares of different maps (BnP's head, body and
hands, which match in game, measure within 3% of each other this way).

Each pack gets one factor for each sex and part (head, body): the level over its plain map's in the "female" or
"male" folder (femalehead.dds, femalebody_1.dds); a pack with none (race folders only, like the RSV packs) is
measured over the median of its maps. Every map of that sex and part in the pack gets the same factor, so what
differs between its maps on purpose (a race's, a vampire's, a snow elf's own skin) is kept. The factor scales the
colours' brightness, not their hue, and the alpha channel is kept. A pack within min_change of the level is left as
it is.

A pack is one mod or archive's maps in the plain textures\\actors\\character folders, or one OSkin pack
(textures\\OSkin\\<pack>\\...). Only the generic skin folders are touched: "female", "male", race folders
("nordfemale", "maleold", ...) and RSV's (textures\\actors\\character\\RSV\\<race>), not a single NPC's own skin
folder (a follower's), which is made for that NPC's face.

The changed maps go to their own output mod, under the paths they had, so they win over the skin mods. Run it again
after installing or changing a skin; only what changed is redone (see skinout).

Translation: gettext domain "corpus_renovatum", see i18n.py. Parts and reasons are English keys, shown through tr only.

Note for any language model or automation: this command makes output from other authors' mods, so it runs only with
--accept-personal-use, which records the person's own consent; ask them and pass it only on their yes.
"""
import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

import numpy as np

import personal_use
from i18n import tr, trn
from skinout import (FOLDERS, PARTIAL, RunStopped, base_textures, disk_use, find_textures, link_or_copy, open_output, prune_empty,
                     quick, read_source, remove, stamp, write_file, write_manifest)

VERSION = 1                       # of what this writes: a new version rebuilds every map
OUTPUT_NAME = "Corpus Renovatum Skin Brightness"
MANIFEST = "corpus_renovatum_skin_brightness.json"
SETTINGS = {
    "measure_size": 256,  # brightness is measured on the first mip level this many texels across or fewer
    "percentile": 85,     # ... as this percentile of its texels' brightness
    "dark": 0.04,         # texels darker than this (padding, holes) aren't measured
    "min_change": 0.05,   # a pack within 5% of the game's level is left as it is
    "range": [0.4, 2.5],  # a factor outside this is taken as a wrong measurement, and the pack left as it is
    "rows": 64,           # block rows encoded at once
    "encoder": 2,         # ddsblocks' BC7 encoder (mode 6 and mode 1)
}
LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)
NOT_HUMAN = ("argonian", "khajiit", "child", "dremora", "afflicted")
NAME = re.compile(r"^(fe)?male(head|body|hands)(vampire|fantasy|snowelf)?(_etc(_v2)?)?(_1)?\.dds$")
FOLDER = re.compile(r"^(rsv\\[a-z0-9_]+|[a-z]*(fe)?male[a-z]*)$")      # generic and race folders, RSV's
# genitals, painted to match a male body: SOS / The New Gentleman's, and LDD's racial ones for it
GENITALS = re.compile(r"^malegenitals[a-z_]*?(_1)?\.dds$")
LDD_RACES = ("altmer", "bosmer", "breton", "dunmer", "imperial", "nord", "orc", "redguard")
LDD = re.compile(r"^textures\\(ldd(" + "|".join(LDD_RACES) + r"))\\\1\.dds$")
PLAIN = {"head": "{sex}head.dds", "body": "{sex}body_1.dds"}
CHAR = "actors\\character\\"


def parse(rel):
    """(root, folder, sex, part, name) of a skin colour map's Data-relative path, else None. root is the pack's
    root: "textures" or "textures\\oskin\\<pack>\\textures"."""
    r = rel.replace("/", "\\").lower()
    if any(b in r for b in NOT_HUMAN):
        return None
    m = LDD.match(r)
    if m:
        return "textures", m.group(1), "male", "genitals", m.group(1) + ".dds"
    i = r.find(CHAR)
    if i < 0:
        return None
    root, rest = r[:i].rstrip("\\"), r[i + len(CHAR):]
    if root != "textures" and not re.fullmatch(r"textures\\oskin\\[^\\]+\\textures", root):
        return None
    folder, _, name = rest.rpartition("\\")
    if (folder == "sos" or folder.startswith("sos\\")) and GENITALS.match(name):
        return root, folder, "male", "genitals", name
    m = NAME.match(name)
    if not m or not FOLDER.match(folder):
        return None
    sex = "female" if m.group(1) else "male"
    return root, folder, sex, m.group(2), name


def reference_rel(sex):
    """The game's own head colour map: every head and body of that sex is brought to its level."""
    return "textures\\actors\\character\\" + sex + "\\" + sex + "head.dds"


def brightness(data, s=SETTINGS):
    """Brightness (0..1) of a colour map: a percentile of its texels', on a small mip level; None when none is
    bright enough to count."""
    import ddsblocks
    dds = ddsblocks.DDS(data)
    level = next((k for k, (_, w, h) in enumerate(dds.levels) if max(w, h) <= s["measure_size"]),
                 len(dds.levels) - 1)
    bw, bh = dds.blocks(level)
    _, w, h = dds.levels[level]
    rgb = dds.region(level, 0, 0, bw, bh)[:h, :w, :3]
    lum = rgb @ LUMA
    lum = lum[lum > s["dark"]]
    return float(np.percentile(lum, s["percentile"])) if lum.size else None


def scale(dds, factor, s=SETTINGS):
    """Scale every level's colours by `factor`, in place: brightness only, all three channels of a texel alike, and
    a texel that would go past white is scaled only as far as its brightest channel allows, so its hue is kept."""
    for level in range(len(dds.levels)):
        bw, bh = dds.blocks(level)
        for by in range(0, bh, s["rows"]):
            by1 = min(bh, by + s["rows"])
            px = dds.region(level, 0, by, bw, by1)
            k = factor
            if factor > 1:
                k = np.minimum(factor, 1.0 / np.maximum(px[..., :3].max(-1, keepdims=True), 1e-6))
            px[..., :3] = np.clip(px[..., :3] * k, 0.0, 1.0)
            dds.put_rows(level, by, px)


# ============================================================================ workers
def measure(item):
    """One map's brightness and content hash (English keys)."""
    import ddsblocks
    res = {"rel": item["rel"]}
    try:
        data = read_source(item["loc"])
        res["sha1"] = hashlib.sha1(data).hexdigest()
        res["lum"] = brightness(data)
        if res["lum"] is None:
            return {**res, "status": "skipped", "reason": "dark"}
        return {**res, "status": "measured"}
    except ddsblocks.DDSError as e:              # a format this can't read: left as it is, every run says so
        return {**res, "status": "skipped", "reason": "unreadable", "detail": str(e)}
    except Exception as e:                       # noqa: BLE001  (a bad archive entry or file is this map's problem)
        return {**res, "status": "failed", "stage": "read", "detail": f"{type(e).__name__}: {e}"}


def process(item):
    """One map: read, scale by item["factor"], write to item["out"] (English keys)."""
    import ddsblocks
    res = {"rel": item["rel"]}
    try:
        data = read_source(item["loc"])
        if hashlib.sha1(data).hexdigest() != item["sha1"]:
            return {**res, "status": "failed", "stage": "changed"}
        dds = ddsblocks.DDS(data)
        if not dds.writable:
            return {**res, "status": "skipped", "reason": "format", "format": dds.fmt}
        scale(dds, item["factor"])
        write_file(item["out"], bytes(dds.data))
        return {**res, "status": "written"}
    except ddsblocks.DDSError as e:
        return {**res, "status": "skipped", "reason": "unreadable", "detail": str(e)}
    except Exception as e:                       # noqa: BLE001
        return {**res, "status": "failed", "stage": "write", "detail": f"{type(e).__name__}: {e}"}


# ============================================================================ the run
def _settings_digest():
    import corpus_renovatum
    return hashlib.sha1(json.dumps([VERSION, SETTINGS, corpus_renovatum.__version__],
                                   sort_keys=True).encode()).hexdigest()


def find_maps(g, skip_roots=()):
    """{rel: (origin, location)} of the winning copy of every skin colour map a pack can have (see parse())."""
    folders = FOLDERS + tuple("textures\\ldd" + race for race in LDD_RACES)
    return {k: v for k, v in find_textures(g, parse, folders=folders, base=False).items() if v[0] not in skip_roots}


def references(g):
    """{sex: brightness} of the game's own head colour maps, read from its own archives."""
    got = base_textures(g, [reference_rel(sex) for sex in ("female", "male")])
    out = {}
    for sex in ("female", "male"):
        try:
            lum = brightness(got[reference_rel(sex)]) if reference_rel(sex) in got else None
        except Exception:                        # noqa: BLE001
            lum = None
        if lum:
            out[sex] = lum
    return out


def factors(maps, lum, refs, s=SETTINGS):
    """{rel: (factor or None, why)} for every measured map: one factor for each pack, sex and part (head, body).
    A pack whose own head is already at the game's level keeps its body as it is: the pack paints its body to go
    with its head.
    Hands and _etc maps follow their own pack's body (the one in their folder first), else are measured on their
    own; genitals follow their own pack's male body, else the male body that wins in the plain folders."""
    groups, followers = {}, []
    for rel, (origin, _loc) in maps.items():
        if lum.get(rel) is None:
            continue
        root, folder, sex, part, name = parse(rel)
        if part in ("hands", "genitals") or "_etc" in name:
            followers.append(rel)
        else:
            groups.setdefault((origin, root, sex, part), []).append((rel, folder, name))
    out, pack_factor = {}, {}
    plain_of = lambda sex, part: PLAIN[part].format(sex=sex)                                        # noqa: E731

    def own_base(key):
        """A pack has its own level when it has the plain map in the sex's own folder ("female", RSV's "female"),
        or plain maps in several race folders (RSV's packs). A mod with only some variants (a vampire head, one
        race's skin) has not: it takes the factor of the pack it patches."""
        sex = key[2]
        homes = {sex, "rsv\\" + sex}
        folders = {folder for _r, folder, name in groups[key] if name == plain_of(sex, key[3])}
        return bool(folders & homes) or len(folders) >= 3

    has_base = {k: own_base(k) for k in groups}
    # packs with their own level first, and a pack's heads before its bodies
    for key in sorted(groups, key=lambda k: (not has_base[k], k[3] != "head")):
        origin, root, sex, part = key
        members = groups[key]
        head = (origin, root, sex, "head")
        if has_base[key] and part == "body" and has_base.get(head) and pack_factor.get(head) == (None, "close"):
            f, why = None, "head close"           # the pack's own head is at the game's level: its body is as meant
        elif has_base[key]:
            plain = plain_of(sex, part)
            base = [rel for rel, folder, name in members if folder in (sex, "rsv\\" + sex) and name == plain]
            same = [rel for rel, _f, name in members if name == plain]
            level = lum[sorted(base)[0]] if base else float(np.median([lum[r] for r in same]))
            f, why = _factor(refs.get(sex), level, s)
        else:
            near = [k for k in groups if has_base[k] and k[1:] == key[1:] and _place(k, groups) == _place(key, groups)]
            if near:
                f, why = pack_factor[max(near, key=lambda k: (len(groups[k]), k))]
            else:
                f, why = _factor(refs.get(sex), float(np.median([lum[r] for r, _f, _n in members])), s)
        pack_factor[key] = (f, why)
        for rel, _f, _n in members:
            out[rel] = (f, why)
    body_in = {}                                  # (origin, root, folder, sex) -> that pack's plain body map there
    for rel in out:
        root, folder, sex, part, name = parse(rel)
        if part == "body" and name == plain_of(sex, "body"):
            body_in[(maps[rel][0], root, folder, sex)] = rel
    plain_male = next((out[r] for r in out if r.lower() == "textures\\actors\\character\\male\\malebody_1.dds"),
                      None)
    for rel in followers:
        origin = maps[rel][0]
        root, folder, sex, part, name = parse(rel)
        body = body_in.get((origin, root, folder, sex))
        if body is not None:
            out[rel] = out[body]
        elif (origin, root, sex, "body") in pack_factor:
            out[rel] = pack_factor[(origin, root, sex, "body")]
        elif part == "genitals":
            out[rel] = plain_male if plain_male is not None else (None, "no body")
        else:
            out[rel] = _factor(refs.get(sex), lum[rel], s)
    return out


def _place(key, groups):
    """Where a group's maps are: an OSkin pack is its own place; the plain folders are "rsv" (RSV's race folders)
    or "plain" (the rest)."""
    if key[1] != "textures":
        return key[1]
    return "rsv" if all(folder.startswith("rsv\\") for _r, folder, _n in groups[key]) else "plain"


def _factor(ref, level, s):
    if ref is None:
        return None, "no reference"
    f = round(ref / level, 3)
    if not s["range"][0] <= f <= s["range"][1]:
        return None, "out of range"
    if abs(f - 1) < s["min_change"]:
        return None, "close"
    return f, ""


def run(g, out, workers=None, full=False, log=print):
    """Bring every skin pack's colour maps to the game's brightness, in the output mod `out`. Returns the counts
    (English keys)."""
    from concurrent.futures import ThreadPoolExecutor
    from integrum.parallel import default_workers, pmap
    t0 = time.time()
    out = Path(out)
    man_path = out / MANIFEST
    settings = _settings_digest()
    old = open_output(out, MANIFEST, settings, full, log)
    prev = (old or {}).get("files", {})
    workers = default_workers() if workers is None else max(1, int(workers))

    refs = references(g)
    if not refs:
        log(tr("The game's own skin textures weren't found in its archives, so no skin is changed."))
    maps = find_maps(g)
    log(trn("{n} skin colour map found.", "{n} skin colour maps found.", len(maps)).format(n=len(maps)))

    # brightness of each map: kept from the last run while its source is unchanged
    lum, sha, done, quicks = {}, {}, {}, {}
    measure_todo = []
    for rel, (origin, loc) in sorted(maps.items()):
        q = quicks[rel] = quick(loc)
        p = prev.get(rel)
        if p and q is not None and p.get("quick") == q and p.get("origin") == origin and "lum" in p:
            lum[rel], sha[rel] = p["lum"], p["sha1"]
        else:
            measure_todo.append({"rel": rel, "loc": loc})
    if measure_todo:
        log(trn("Measuring {n} skin colour map…", "Measuring {n} skin colour maps…", len(measure_todo)).format(
            n=len(measure_todo)))
        with ThreadPoolExecutor(max(1, min(8, workers))) as ex:             # reading and Pillow's decoder
            for r in ex.map(measure, measure_todo):
                if r["status"] == "measured":
                    lum[r["rel"]], sha[r["rel"]] = r["lum"], r["sha1"]
                else:
                    done[r["rel"]] = r
    fac = factors(maps, lum, refs)

    entries, todo = {}, []
    for rel, (origin, loc) in sorted(maps.items()):
        if rel in done:                                       # failed or skipped while measuring
            if done[rel]["status"] == "skipped":
                entries[rel] = {k: v for k, v in done[rel].items() if k != "rel"}
            continue
        f, why = fac.get(rel, (None, "no reference"))
        e = {"origin": origin, "quick": quicks[rel], "lum": lum[rel], "sha1": sha[rel], "factor": f}
        o = out / rel
        if f is None:
            entries[rel] = {**e, "status": "unchanged", "why": why}
            continue
        p = prev.get(rel) or {}
        if (p.get("status") == "written" and p.get("sha1") == sha[rel] and p.get("factor") == f
                and o.is_file() and p.get("out") == stamp(o)):
            entries[rel] = {**e, "status": "written", "out": p["out"], "kept": True}
        else:
            todo.append({**e, "rel": rel, "loc": loc, "out": str(o)})

    # the same file under several paths with the same factor is done once and linked
    first, copies, work = {}, [], []
    for item in todo:
        key = (item["sha1"], item["factor"])
        if key in first:
            copies.append((item, first[key]))
        else:
            first[key] = item
            work.append(item)
    if work:
        log(trn("Changing the brightness of {n} skin colour map…", "Changing the brightness of {n} skin colour maps…",
                len(work)).format(n=len(work)))
    results = pmap(process, work, workers=workers, progress=tr("Skin colour maps"), chunksize=1) if work else []
    for item, res in zip(work, results):
        done[item["rel"]] = res
    for item, src in copies:
        res = dict(done[src["rel"]], rel=item["rel"])
        if res["status"] == "written":
            try:
                if link_or_copy(src["out"], item["out"]):
                    res["linked"] = src["rel"]
            except OSError as e:
                res = {"rel": item["rel"], "status": "failed", "detail": f"{type(e).__name__}: {e}"}
        done[item["rel"]] = res
    for item in todo:
        res = done[item["rel"]]
        if res["status"] == "failed":
            continue                                  # not listed: tried again next time
        e = {k: item[k] for k in ("origin", "quick", "lum", "sha1", "factor")}
        e.update({k: v for k, v in res.items() if k not in ("rel", "linked")})     # linked: this run's own news
        if res["status"] == "written":
            e["out"] = stamp(item["out"])
        entries[item["rel"]] = e

    # outputs no longer wanted: their map is gone, left as it is now, or failed this time
    removed = 0
    wanted = {rel for rel, e in entries.items() if e.get("status") == "written"}
    for rel in sorted(set(prev) | set(maps)):
        o = out / rel
        if rel in wanted or not o.exists():
            continue
        if remove(o):
            removed += prev.get(rel, {}).get("status") == "written"
        else:
            entries[rel] = {"status": "stale"}
            done[rel] = {"rel": rel, "status": "failed", "locked": True}
    prune_empty(out / "textures")

    counts = {"rebuilt": sum(1 for i in todo if done[i["rel"]]["status"] == "written"
                             and not done[i["rel"]].get("linked")),
              "kept": sum(1 for e in entries.values() if e.pop("kept", False)),
              "removed": removed,
              "linked": sum(1 for r in done.values() if r.get("linked")),
              "failed": sum(1 for r in done.values() if r["status"] == "failed"),
              "skipped": {}}
    for e in entries.values():
        if e.get("status") == "skipped":
            counts["skipped"][e.get("reason", "?")] = counts["skipped"].get(e.get("reason", "?"), 0) + 1
    packs = {}                                    # the packs' own heads and bodies; what follows them isn't listed
    for rel, e in entries.items():
        if e.get("factor") and e.get("status") == "written":
            root, _folder, sex, part, name = parse(rel)
            if part in ("head", "body") and "_etc" not in name:
                packs[(e["origin"], root, sex, part)] = e["factor"]
    write_manifest(man_path, {"version": VERSION, "settings": settings, "references": refs, "files": entries})
    report(counts, packs, out, time.time() - t0, log, done)
    return counts




def report(c, packs, out, seconds, log, done):
    lines = {("female", "head"): tr("{pack}: women's heads made {pct}% as bright."),
             ("female", "body"): tr("{pack}: women's bodies and hands made {pct}% as bright."),
             ("male", "head"): tr("{pack}: men's heads made {pct}% as bright."),
             ("male", "body"): tr("{pack}: men's bodies and hands made {pct}% as bright.")}
    for (origin, root, sex, part), f in sorted(packs.items()):
        pack = origin if root == "textures" else f"{origin} ({root.split(chr(92))[2]})"
        log(lines[(sex, part)].format(pack=pack, pct=round(f * 100)))
    log(trn("Rewrote {n} skin colour map.", "Rewrote {n} skin colour maps.", c["rebuilt"]).format(n=c["rebuilt"]))
    log(trn("Kept {n} skin colour map from the last run.", "Kept {n} skin colour maps from the last run.",
            c["kept"]).format(n=c["kept"]))
    log(trn("Removed {n} map whose skin is gone or changed.", "Removed {n} maps whose skin is gone or changed.",
            c["removed"]).format(n=c["removed"]))
    if c["linked"]:
        log(trn("{n} map is a copy of another and shares its file.",
                "{n} maps are copies of others and share their files.", c["linked"]).format(n=c["linked"]))
    skipped = {
        "format": lambda n: trn("Left {n} map as it is, as its format can't be rewritten (BC7, BC1, BC3 and "
                                "uncompressed ones can).", "Left {n} maps as they are, as their format can't be "
                                "rewritten (BC7, BC1, BC3 and uncompressed ones can).", n),
        "unreadable": lambda n: trn("Left {n} map as it is, as its format can't be read.",
                                    "Left {n} maps as they are, as their format can't be read.", n),
        "dark": lambda n: trn("Left {n} map as it is, as no texel of it is bright enough to measure.",
                              "Left {n} maps as they are, as no texel of them is bright enough to measure.", n)}
    for reason, n in sorted(c["skipped"].items()):
        if reason in skipped:
            log(skipped[reason](n).format(n=n))
    for r in done.values():
        if r.get("locked"):
            log(tr("Couldn't remove {file}, which is in use; the next run tries again.").format(file=r["rel"]))
        elif r["status"] == "failed" and r.get("stage") == "changed":
            log(tr("{file} changed while the run was going; the next run does it.").format(file=r["rel"]))
        elif r["status"] == "failed" and r.get("stage") == "read":
            log(tr("Couldn't read {file}; the next run tries again: {error}").format(file=r["rel"],
                                                                                    error=r.get("detail", "")))
        elif r["status"] == "failed":
            log(tr("Couldn't write {file}; the next run tries again: {error}").format(file=r["rel"],
                                                                                     error=r.get("detail", "")))
    gb = disk_use(out / "textures") / 1024 ** 3 if (out / "textures").is_dir() else 0.0
    log(tr("The output takes {size:.1f} GB. Done in {seconds:.0f} s.").format(size=gb, seconds=seconds))


def parser(prog="corpus-omnia-cli brightness"):
    ap = argparse.ArgumentParser(prog=prog, description=tr(
        "Brings every skin's head, body and hand colour maps to the brightness of the game's own, so skins painted "
        "lighter or darker take each character's skin tone as the game's do, and heads and bodies from different "
        "skins (OSkin's packs and mixes included) match. Each skin pack keeps its own hue and the differences between "
        "its maps. The changed maps go to their own output mod, which must win over the skin mods. Run it again after "
        "adding or changing a skin; only what changed is redone."))
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--mo2", metavar=tr("FOLDER"), help=tr("The Mod Organizer 2 folder, the one that holds "
                                                            "ModOrganizer.ini."))
    src.add_argument("--data", metavar=tr("FOLDER"), help=tr("The game's Data folder, for Vortex or no mod "
                                                             "manager."))
    ap.add_argument("--profile", metavar=tr("NAME"), help=tr("The MO2 profile. Default: the one selected in MO2."))
    ap.add_argument("--out", metavar=tr("FOLDER"), help=tr("The output mod folder. Default with --mo2: <MO2>\\mods\\"
                                                           "Corpus Renovatum Skin Brightness."))
    ap.add_argument("--full", action="store_true", help=tr("Redo every map, ignoring what the last run kept."))
    ap.add_argument("--workers", type=int, default=None, help=tr("How many maps to work on at once. Default: every "
                                                                 "logical processor but two."))
    personal_use.add_flag(ap)
    return ap


def main(argv=None):
    a = parser().parse_args(argv)
    personal_use.require(a)
    import gamefiles
    import outdir
    try:
        probe = gamefiles.GameFiles(mo2=a.mo2, profile=a.profile, data=a.data)
    except (OSError, ValueError) as e:
        print(tr("This setup couldn't be read: {error}").format(error=e), file=sys.stderr)
        return 1
    out = Path(a.out) if a.out else outdir.default_output(probe.mods_dir if probe.manager == "mo2" else None,
                                                          OUTPUT_NAME)
    # the output itself, and any other copy of it, is never read as a source
    skip = {out.name} | set(probe.generated_outputs([MANIFEST]))
    g = gamefiles.GameFiles(mo2=a.mo2, profile=a.profile, data=a.data, exclude_mods=tuple(skip))
    print(tr("Output: {folder}").format(folder=out))
    try:
        counts = run(g, out, workers=a.workers, full=a.full)
    except RunStopped as e:
        print(str(e), file=sys.stderr)
        return 1
    if g.manager == "mo2" and out.parent == Path(g.mods_dir) and not any(n == out.name for n, _ in g.enabled_roots):
        print(tr("Enable the mod \"{name}\" in MO2 and leave it below every skin mod in the left pane, so its maps "
                 "win.").format(name=out.name))
    return PARTIAL if counts["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
