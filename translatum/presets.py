"""Corpus Translatum's presets step: every CBBE 3BA BodySlide preset, converted for UBE 2.0's body.

The two bodies' sliders don't line up by name, so they are matched by shape. Each UBE body vertex follows the closest
point on 3BA's base body; a 3BA slider's offsets, carried onto UBE's vertices that way, are matched by UBE's sliders
in least squares, lightly held toward each slider's default so that no combination of large values cancelling out is
chosen. That fit is linear, so it is a table: for each 3BA slider, how far each UBE slider moves per unit of it
(build_table). Converting a preset is then UBE's defaults plus the table times how far the preset moves each 3BA slider
from its default, clipped to the -100..200 sliders take (convert). Bodies built from the converted presets lie a median
of about 0.15 units from the 3BA body their preset makes (95% within about 0.5), measured over 700 presets.

Presets are read and written as BodySlide and OBody NG (5.3) both apply them: a slider a preset doesn't list keeps the
slider set's default. BodySlide builds every mesh, zeroed ones included, with those defaults (3BA's AnkleSize,
WristSize and NeckSeam at 100 for small; UBE's NipplesShowUp and SkinnyMorph), and OBody subtracts them from a
preset's values before morphing, so the body is the same either way.

OBody, unchanged, has to take the converted presets as it takes any UBE preset from the Nexus:
- It tells a UBE preset by its slider names: one with "n|p" or "p|n" in it. Every converted preset lists one
  (UBE_MARK), so it is never handed to a 3BA body, and UBE NPCs (told by their body mesh under meshes\\!UBE) get only
  UBE presets.
- Refit presets are paired by name: "<Base>-Refit..." becomes "<Base> (UBE)-Refit..." next to "<Base> (UBE)", and
  the additive "Female-Refit..." become "UBE Female-Refit...", converted as offsets (refit_name, convert).
- The person's OBody rules carry over through an include file, the input OBody reads from other mods
  (INCLUDE_FILE, mirror_rules): every rule naming a converted preset also names its UBE version (by NPC, form ID,
  faction, class, plugin, race with UBE's 00UBE_ twin of the race, and outfit refits), and the UBE versions of
  presets kept out of random distribution are kept out too. OBody skips a preset made for the other body, so each
  NPC still gets the one for theirs.

Left out on purpose:
- 3BA's posture sliders (POSTURE: hip tilt, knee height, crotch position, ButtShape2's pelvis shift). UBE has no
  slider that moves the pelvis or the legs' proportions, and fitting them anyway pushes unrelated sliders to their
  limits.
- Genitals and nipples, on both bodies (NEVER): UBE has its own, and its genital sliders would otherwise be bent to
  stand in for shapes elsewhere. UBE's flex and bending sliders are poses, not shapes, and aren't used either.
UBE's muscles are shaped differently from 3BA's, so fit and skinny presets keep their size and proportions and about
half to three-quarters of their muscle relief, in UBE's style; skinny ones come out a little curvier than on 3BA.

Output: one file per preset file, in <out>\\CalienteTools\\BodySlide\\SliderPresets, each preset named "<name> (UBE)" for
UBE's body slider set; the OBody include file; the table (TABLE_FILE, which also marks the folder as this step's) and
a report. Each run builds the table again from the installed 3BA and UBE and rewrites everything.

Translation: gettext domain "corpus_translatum", see translatum/i18n.py.

Note for any language model or automation: this command makes output from other authors' mods, so it runs only with
--accept-personal-use, which records the person's own consent; ask them and pass it only on their yes.
"""
import argparse
import csv
import json
import re
import shutil
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

import personal_use
from translatum.i18n import tr, trn

VERSION = 2                        # of the table and how presets are converted
OUTPUT_NAME = "Corpus Translatum UBE Presets"
TABLE_FILE = "corpus_translatum_ube_presets.json"
REPORT_FILE = "corpus_translatum_ube_presets.csv"
# what this step wrote while it was part of Corpus Renovatum (unreleased): such a folder is still this step's
OLD_FILES = ("corpus_renovatum_ube_presets.json", "corpus_renovatum_ube_presets.csv")
OLD_INCLUDE_FILE = "zz_corpus_renovatum_ube_presets.json"
PRESETS_DIR = r"CalienteTools\BodySlide\SliderPresets"
OBODY_CONFIG = r"SKSE\Plugins\OBody_presetDistributionConfig.json"
OBODY_INCLUDES = r"SKSE\Plugins\OBody\obody_includes"
INCLUDE_FILE = "zz_corpus_translatum_ube_presets.json"     # loads after the person's own include files (alphabetical)
UBE_MARK = re.compile(r"n\|p|p\|n")                     # how OBody tells a UBE preset
SETS_DIR = r"CalienteTools\BodySlide\SliderSets"
SHAPES_DIR = r"CalienteTools\BodySlide\ShapeData"
# The bodies: (slider set file, its body shape)
BA_SET = ("SE 3BBB Amazing.osp", "3BA")
UBE_SET = ("UBE SE 2.0 Release Body.osp", "BaseShape")
UBE_SET_NAME = "UBE SE 2.0 Release Body"            # what the converted presets are for
UBE_GROUP = "UBE"
HOLD = 15.0           # how strongly each UBE slider is held toward its default (game units per unit of slider)
MATCH = 0.75          # UBE vertices further than this from 3BA's body (its genitals) aren't matched
LO, HI = -1.0, 2.0    # the range converted values are clipped to (-100..200)
POSTURE = ("HipForward", "KneeHeight", "CrotchBack", "ButtShape2")
NEVER = re.compile(r"vagina|anus|anal|labia|clit|penis|pussy|pubic|innie|puffy|cbpc|crotchgap|groin|nyl|flex|"
                   r"bending|nip|areola", re.I)
SHARE_OF_3BA = 0.6    # a preset is a 3BA (or CBBE) preset when at least this share of its sliders are 3BA's


class NotFound(Exception):
    """A body's slider set or shape data isn't installed; the message says which."""


# ---------------------------------------------------------------- reading BodySlide's files

def read_osd(data):
    """{name: (vertex indices, offsets)} from a BodySlide .osd file's bytes."""
    if data[:4] not in (b"OSD\0", b"\0DSO"):
        raise ValueError("not an .osd file")
    count = struct.unpack_from("<I", data, 8)[0]
    pos, out = 12, {}
    rec = np.dtype([("i", "<u2"), ("v", "<f4", 3)])
    for _ in range(count):
        n = data[pos]
        name = data[pos + 1:pos + 1 + n].decode("utf-8", "replace")
        pos += 1 + n
        size = struct.unpack_from("<H", data, pos)[0]
        pos += 2
        r = np.frombuffer(data, dtype=rec, count=size, offset=pos)
        pos += size * rec.itemsize
        out[name] = (r["i"].astype(np.int64), r["v"].astype(float))
    return out


def write_osd(diffs):
    """An .osd file's bytes from {name: (indices, offsets)} (for tests)."""
    b = bytearray(b"OSD\0" + struct.pack("<II", 1, len(diffs)))
    for name, (idx, off) in diffs.items():
        n = name.encode("utf-8")
        b += bytes([len(n)]) + n + struct.pack("<H", len(idx))
        for i, v in zip(idx, off):
            b += struct.pack("<H3f", int(i), *map(float, v))
    return bytes(b)


def read_sliders(osp_text, shape, read_osd_file):
    """(source mesh file name, {slider: dict(small, big, invert, hidden, data=[(indices, offsets)])}) from a slider
    set (.osp) for one of its shapes. Zap and UV sliders are left out: they don't change the shape.
    read_osd_file(name) gives an .osd file's {name: (indices, offsets)}."""
    root = ET.fromstring(osp_text).find("SliderSet")
    if root is None:
        raise ValueError("no SliderSet")
    osds, sliders = {}, {}
    for sl in root.findall("Slider"):
        if sl.get("zap") == "true" or sl.get("uv") == "true":
            continue
        data = []
        for d in sl.findall("Data"):
            if d.get("target") != shape or not d.text or "\\" not in d.text:
                continue
            fname, key = d.text.split("\\", 1)
            if fname not in osds:
                osds[fname] = read_osd_file(fname)
            if key in osds[fname]:
                data.append(osds[fname][key])
        if data:
            sliders[sl.get("name")] = dict(small=float(sl.get("small", 0)) / 100, big=float(sl.get("big", 0)) / 100,
                                           invert=sl.get("invert") == "true", hidden=sl.get("hidden") == "true",
                                           data=data)
    return root.findtext("DataFolder"), root.findtext("SourceFile"), sliders


def delta(sl, n):
    """How a slider moves the n vertices per unit of its value as BodySlide shows it (inverted ones take away)."""
    d = np.zeros((n, 3))
    for idx, off in sl["data"]:
        np.add.at(d, idx, off)
    return -d if sl["invert"] else d


def load_body(g, which):
    """(vertices, triangles, sliders) of a body from the installed slider set; raises NotFound."""
    import heads
    osp_name, shape = which
    osp = g.find(f"{SETS_DIR}\\{osp_name}")
    if osp is None:
        raise NotFound(tr("BodySlide's slider set {file} isn't installed.").format(file=f"{SETS_DIR}\\{osp_name}"))
    text = osp.read_bytes().decode("utf-8-sig")
    folder = ET.fromstring(text).find("SliderSet").findtext("DataFolder")

    def osd(name):
        p = g.find(f"{SHAPES_DIR}\\{folder}\\{name}")
        if p is None:
            raise NotFound(tr("BodySlide's shape data {file} isn't installed.").format(
                file=f"{SHAPES_DIR}\\{folder}\\{name}"))
        return read_osd(p.read_bytes())

    folder, source, sliders = read_sliders(text, shape, osd)
    nif = g.find(f"{SHAPES_DIR}\\{folder}\\{source}")
    if nif is None:
        raise NotFound(tr("BodySlide's shape data {file} isn't installed.").format(file=f"{SHAPES_DIR}\\{folder}\\"
                                                                                       f"{source}"))
    s = next((x for x in heads.pynifly.NifFile(str(nif)).shapes if x.name == shape), None)
    if s is None:
        raise NotFound(tr("{file} has no shape {shape}.").format(file=nif, shape=shape))
    v = heads._to_model(s.transform, s.verts)
    return (np.asarray(s.verts, float) if v is None else v), np.asarray(s.tris), sliders


# ---------------------------------------------------------------- the table

def build_table(ba, ube):
    """The conversion table from the two bodies, each (vertices, triangles, sliders):
    {"version", "ube": [UBE slider names], "defaults": {size: [their defaults]}, "ba": {3BA slider: [UBE slider moves
    per unit]}, "ba_defaults": {3BA slider: [small, big]}, "match": {3BA slider: share of it UBE makes},
    "left_out": {3BA slider: "posture" | "anatomy"}}."""
    import heads
    bV, bT, bS = ba
    uV, uT, uS = ube
    tri, bary, dist = heads.closest_on_mesh(uV, bV, bT)
    corner, ok = np.asarray(bT)[tri], dist < MATCH
    free = [n for n, sl in uS.items() if not sl["hidden"] and not NEVER.search(n)]
    A = np.stack([delta(uS[n], len(uV))[ok].ravel() for n in free], axis=1)
    G = np.linalg.solve(A.T @ A + HOLD * HOLD * np.eye(len(free)), A.T)
    table, match, left = {}, {}, {}
    for n, sl in bS.items():
        if n in POSTURE or NEVER.search(n):
            left[n] = "posture" if n in POSTURE else "anatomy"     # genitals, nipples
            continue
        t = (delta(sl, len(bV))[corner] * bary[..., None]).sum(axis=1)[ok].ravel()
        if t @ t < 1e-9:
            continue
        x = G @ t
        r = A @ x - t
        table[n] = [round(float(v), 6) for v in x]
        match[n] = round(float(1 - (r @ r) / (t @ t)), 3)
    return {"version": VERSION, "ube": free, "defaults": {s: [uS[n][s] for n in free] for s in ("small", "big")},
            "ba": table, "ba_defaults": {n: [sl["small"], sl["big"]] for n, sl in bS.items()}, "match": match,
            "left_out": left}


def refit_name(name):
    """(the UBE preset's name, whether it is an additive refit) for a 3BA preset's name, as OBody pairs them:
    "<Base>-Refit<rest>" becomes "<Base> (UBE)-Refit<rest>"; the additive "Female-Refit<rest>" and "Male-Refit<rest>"
    become "UBE Female-Refit<rest>"; any other name gets " (UBE)"."""
    pos = name.lower().find("-refit")
    if pos < 0:
        return f"{name} (UBE)", False
    base, rest = name[:pos], name[pos:]
    if base.strip().lower() in ("female", "male"):
        return f"UBE {base.strip()}{rest}", True
    return f"{base} (UBE){rest}", False


def convert(preset, table, additive=False):
    """A 3BA preset (an ElementTree <Preset>) for UBE: ({size: {UBE slider: value in BodySlide's 0-100 terms}},
    {"left_out": [...], "unknown": [...], "clipped": [...]}). A slider the preset doesn't list keeps its default, and
    UBE sliders left at their default aren't listed, except one UBE_MARK slider that tells OBody it's a UBE preset.
    `additive`: an additive refit, whose values are offsets added to any body (OBody subtracts the defaults from the
    sliders it lists), so its UBE offsets are the table times those offsets."""
    values = {"small": {}, "big": {}}
    for s in preset.findall("SetSlider"):
        size = s.get("size")
        if size in values:
            try:
                values[size][s.get("name")] = float(s.get("value")) / 100
            except (TypeError, ValueError):
                pass
    names = set(values["small"]) | set(values["big"])
    notes = {"left_out": sorted(n for n in names if n in table["left_out"]),
             "unknown": sorted(n for n in names if n not in table["ba_defaults"]), "clipped": []}
    out = {}
    for i, size in enumerate(("small", "big")):
        base = np.zeros(len(table["ube"])) if additive else np.array(table["defaults"][size], float)
        x = base.copy()
        for n, v in values[size].items():
            if n in table["ba"]:
                x = x + (v - table["ba_defaults"][n][i]) * np.asarray(table["ba"][n])
        for n, v in zip(table["ube"], x):
            if v < LO or v > HI:
                notes["clipped"].append(n)
        x = np.clip(x, LO, HI)
        out[size] = {n: int(round(v * 100)) for n, v, d in zip(table["ube"], x, base)
                     if int(round(v * 100)) != int(round(d * 100))}
    if not any(UBE_MARK.search(n) for size in out for n in out[size]):
        mark = next(((n, d) for n, d in zip(table["ube"], table["defaults"]["big"]) if UBE_MARK.search(n)), None)
        if mark is not None:                    # at its default (an offset of 0): it changes nothing
            out["big"][mark[0]] = 0 if additive else int(round(mark[1] * 100))
    notes["clipped"] = sorted(set(notes["clipped"]))
    return out, notes


def is_3ba(preset, table):
    """Whether a preset is for 3BA (or CBBE, whose sliders 3BA has) rather than for another body."""
    if UBE_GROUP in {g.get("name") for g in preset.findall("Group")}:
        return False
    names = {s.get("name") for s in preset.findall("SetSlider")}
    return bool(names) and len(names & set(table["ba_defaults"])) >= SHARE_OF_3BA * len(names)


def preset_xml(presets):
    """A SliderPresets file's text from [(name, {size: {slider: value}})]."""
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<SliderPresets>"]
    for name, vals in presets:
        lines.append(f'    <Preset name="{_attr(name)}" set="{UBE_SET_NAME}">')
        lines.append(f'        <Group name="{UBE_GROUP}"/>')
        for n in sorted(set(vals["small"]) | set(vals["big"])):
            for size in ("big", "small"):
                if n in vals[size]:
                    lines.append(f'        <SetSlider name="{_attr(n)}" size="{size}" value="{vals[size][n]}"/>')
        lines.append("    </Preset>")
    lines.append("</SliderPresets>")
    return "\r\n".join(lines) + "\r\n"


def _attr(s):
    return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


# ---------------------------------------------------------------- OBody's rules

# The rules that name presets for women (or anyone), as {key: name}, {key: [names]} or {plugin: {form ID: [names]}}
NAMED = ("npc", "factionFemale", "npcPluginFemale", "classFemale", "raceFemale", "refitOutfitPresetsFemale")
BY_FORM_ID = ("npcFormID", "refitOutfitPresetsFemaleFormID")
UBE_RACE = "00UBE_"                     # UBE's twin of a race: 00UBE_NordRace for NordRace


def read_obody_rules(g, log=print):
    """OBody's rules as it would merge them: its main config, then the include files in alphabetical order (a later
    file's entry for the same name replaces the earlier one; lists are joined). Files that can't be read are skipped
    with a note. Their "remove" sections aren't applied."""
    files = []
    main = g.find(OBODY_CONFIG)
    if main is not None:
        files.append(main)
    inc = sorted(((Path(rel).name.lower(), p) for rel, p in g.walk(OBODY_INCLUDES).items()
                  if rel.lower().endswith(".json") and "\\examples\\" not in rel.lower()
                  and Path(rel).name.lower() != INCLUDE_FILE), key=lambda t: (t[0].startswith("~zzzobody_ingame"), t[0]))
    files += [p for _, p in inc]
    rules = {k: {} for k in NAMED + BY_FORM_ID}
    rules["blacklistedPresetsFromRandomDistribution"] = []
    for path in files:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            log(tr("OBody's file {file} couldn't be read, so its rules aren't carried over: {error}").format(
                file=path, error=e))
            continue
        for k in NAMED:
            for name, presets in (data.get(k) or {}).items():
                rules[k][name] = list(presets) if isinstance(presets, list) else [presets]
        for k in BY_FORM_ID:
            for plugin, ids in (data.get(k) or {}).items():
                for fid, presets in (ids or {}).items():
                    rules[k].setdefault(plugin, {})[fid] = list(presets) if isinstance(presets, list) else [presets]
        for n in data.get("blacklistedPresetsFromRandomDistribution") or []:
            if n not in rules["blacklistedPresetsFromRandomDistribution"]:
                rules["blacklistedPresetsFromRandomDistribution"].append(n)
    return rules


def mirror_rules(rules, names):
    """An OBody include file's content: each rule naming a preset in `names` ({3BA preset name: its UBE preset's
    name}, compared case-insensitively) with its UBE presets added, races also for their 00UBE_ twin, and the UBE
    versions of blacklisted presets blacklisted. OBody skips a preset made for the other body, so a 3BA NPC still gets
    the 3BA ones and a UBE NPC the UBE ones."""
    low = {k.lower(): v for k, v in names.items()}

    def plus(presets):
        ube = [low[p.lower()] for p in presets if p.lower() in low]
        return presets + [u for u in ube if u not in presets] if ube else None

    out = {}
    for k in NAMED:
        for name, presets in rules.get(k, {}).items():
            got = plus(presets)
            if got is None:
                continue
            if k == "raceFemale" and not name.upper().startswith(UBE_RACE.upper()):
                out.setdefault(k, {})[UBE_RACE + name] = [low[p.lower()] for p in presets if p.lower() in low]
            else:
                out.setdefault(k, {})[name] = got
    for k in BY_FORM_ID:
        for plugin, ids in rules.get(k, {}).items():
            for fid, presets in ids.items():
                got = plus(presets)
                if got is not None:
                    out.setdefault(k, {}).setdefault(plugin, {})[fid] = got
    black = [low[n.lower()] for n in rules.get("blacklistedPresetsFromRandomDistribution", []) if n.lower() in low]
    if black:
        out["blacklistedPresetsFromRandomDistribution"] = black
    return out


# ---------------------------------------------------------------- the run

def find_presets(g):
    """{rel path: absolute path} of every winning preset file."""
    return {rel: p for rel, p in g.walk(PRESETS_DIR).items() if rel.lower().endswith(".xml")}


def run(g, out, dry_run=False, log=print, only=None):
    """Build the table and convert every 3BA preset into `out`, or with `only` (a preset list's names) those it
    names and their -Refit presets (presetlist.chosen). Returns (presets converted, files written)."""
    out = Path(out)
    if out.exists() and any(x.name.lower() != "meta.ini" for x in out.iterdir()) and not any((out / f).exists() for f in (TABLE_FILE, OLD_FILES[0])):
        raise NotFound(tr("{folder} already holds files, but not this step's table, so it isn't this step's mod. "
                          "Choose an empty folder or the step's own mod; nothing was changed.").format(folder=out))
    from translatum import presetlist
    if only is not None:
        only = {n.lower() for n in only}
    log(tr("Reading 3BA's and UBE's body sliders…"))
    table = build_table(load_body(g, BA_SET), load_body(g, UBE_SET))
    files, rows, names = {}, [], {}
    for rel, path in sorted(find_presets(g).items()):
        try:
            root = ET.fromstring(path.read_bytes().decode("utf-8-sig"))
        except (OSError, UnicodeDecodeError, ET.ParseError):
            continue
        got = []
        for p in root.findall("Preset"):
            if not is_3ba(p, table):
                continue
            if only is not None and not presetlist.chosen(p.get("name") or "", only):
                continue
            name, additive = refit_name(p.get("name") or "")
            vals, notes = convert(p, table, additive)
            got.append((name, vals))
            names[p.get("name") or ""] = name
            rows.append({"preset": name, "from": p.get("name"), "file": Path(rel).name, "source": g.origin(path) or "",
                         "left_out": " ".join(notes["left_out"]), "unknown": " ".join(notes["unknown"]),
                         "clipped": " ".join(notes["clipped"])})
        if got:
            files[f"{Path(rel).stem} (UBE).xml"] = got
    n = sum(len(v) for v in files.values())
    include = mirror_rules(read_obody_rules(g, log), names)
    if dry_run:
        log(trn("{n} preset would be converted, from {files} file.", "{n} presets would be converted, from {files} "
                "files.", n).format(n=n, files=len(files)))
        return n, 0
    dst = out / PRESETS_DIR
    shutil.rmtree(dst, ignore_errors=True)            # every run rewrites every preset
    dst.mkdir(parents=True, exist_ok=True)
    taken = {}
    for fname, presets in files.items():
        key = fname.lower()
        taken[key] = taken.get(key, 0) + 1
        if taken[key] > 1:                            # two mods' files of the same name
            fname = f"{Path(fname).stem} {taken[key]}.xml"
        (dst / fname).write_text("\ufeff" + preset_xml(presets), encoding="utf-8", newline="")
    with open(out / REPORT_FILE, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["preset", "from", "file", "source", "left_out", "unknown", "clipped"])
        w.writeheader()
        w.writerows(rows)
    for old in (*OLD_FILES, Path(OBODY_INCLUDES) / OLD_INCLUDE_FILE):   # the names it had under Corpus Renovatum
        (out / old).unlink(missing_ok=True)
    inc_path = out / OBODY_INCLUDES / INCLUDE_FILE
    if include:
        inc_path.parent.mkdir(parents=True, exist_ok=True)
        inc_path.write_text(json.dumps(include, indent=2, ensure_ascii=False), encoding="utf-8")
        log(tr("Your OBody rules that name converted presets now name their UBE versions too: {file}").format(
            file=inc_path))
    elif inc_path.exists():
        inc_path.unlink()
    (out / TABLE_FILE).write_text(json.dumps(table, indent=1), encoding="utf-8")
    log(trn("Converted {n} preset for UBE, in {files} file.", "Converted {n} presets for UBE, in {files} files.",
            n).format(n=n, files=len(files)))
    return n, len(files)


def parser(prog="corpus-omnia-cli translatum presets"):
    ap = argparse.ArgumentParser(prog=prog, description=tr(
        "Converts every CBBE 3BA BodySlide preset in the load order for UBE 2.0's body, into its own output mod: "
        "each preset \"<name> (UBE)\" for UBE's body slider set. The body's shape carries over; 3BA's posture "
        "sliders (hip tilt, knee height) and genital sliders don't. Run it again after adding presets."))
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--mo2", metavar=tr("FOLDER"), help=tr("The Mod Organizer 2 folder, the one that holds "
                                                            "ModOrganizer.ini."))
    src.add_argument("--data", metavar=tr("FOLDER"), help=tr("The game's Data folder, for Vortex or no mod "
                                                             "manager."))
    ap.add_argument("--profile", metavar=tr("NAME"), help=tr("The MO2 profile. Default: the one selected in MO2."))
    ap.add_argument("--out", metavar=tr("FOLDER"), help=tr("The output mod folder. Default with --mo2: <MO2>\\mods\\"
                                                           "Corpus Translatum UBE Presets."))
    ap.add_argument("--pynifly", help=tr("PyNifly's io_scene_nifly folder. Default: the copy that comes with the "
                                         "tool, else Blender's add-on."))
    ap.add_argument("--dry-run", action="store_true", help=tr("Count the presets that would be converted; nothing "
                                                              "is written."))
    ap.add_argument("--list", nargs="?", const="", metavar=tr("FILE"), help=tr(
        "Convert only the presets a preset list names (and their -Refit presets), as \"translatum choose\" or the "
        "window's Choose presets… wrote it. --list alone uses the window's list. Without it, every 3BA preset is "
        "converted."))
    personal_use.add_flag(ap)
    return ap


def main(argv=None, prog=None):
    a = (parser(prog) if prog else parser()).parse_args(argv)
    personal_use.require(a)
    import gamefiles
    import heads
    import outdir
    try:
        heads.load_pynifly(a.pynifly)
    except FileNotFoundError as e:
        print(str(e), file=sys.stderr)
        return 1
    try:
        probe = gamefiles.GameFiles(mo2=a.mo2, profile=a.profile, data=a.data)
    except (OSError, ValueError) as e:
        print(tr("This setup couldn't be read: {error}").format(error=e), file=sys.stderr)
        return 1
    out = Path(a.out) if a.out else outdir.default_output(probe.mods_dir if probe.manager == "mo2" else None,
                                                          OUTPUT_NAME)
    # this step's output (and any other copy of it) is never read as presets to convert
    skip = ({out.name} | set(probe.generated_outputs([TABLE_FILE, OLD_FILES[0]]))) - {gamefiles.GAME_DATA}
    g = gamefiles.GameFiles(mo2=a.mo2, profile=a.profile, data=a.data, exclude_mods=tuple(skip))
    only = None
    if a.list is not None:
        from translatum import presetlist
        path = Path(a.list) if a.list else presetlist.default_path()
        if not path.is_file():
            print(tr("The preset list {file} doesn't exist. Make it with \"translatum choose --add\" or the window's "
                     "Choose presets….").format(file=path), file=sys.stderr)
            return 1
        try:
            only = presetlist.read(path)
        except presetlist.BadList as e:
            print(str(e), file=sys.stderr)
            return 1
        print(trn("Converting the {n} preset {file} names, with its -Refit presets.",
                  "Converting the {n} presets {file} names, with their -Refit presets.", len(only)).format(
            n=len(only), file=path))
    if not a.dry_run:
        print(tr("Output: {folder}").format(folder=out))
    try:
        run(g, out, dry_run=a.dry_run, only=only)
    except NotFound as e:
        print(str(e), file=sys.stderr)
        return 1
    if (not a.dry_run and g.manager == "mo2" and out.parent == Path(g.mods_dir)
            and not any(n == out.name for n, _ in g.enabled_roots)):
        print(tr("Enable the mod \"{name}\" in MO2 so BodySlide lists its presets.").format(name=out.name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
