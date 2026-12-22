"""The survey step: NPCs whose face in game is a plain vanilla-style head, so they have no overhaul (SCOPE.md, step 1).

For now a target is an NPC whose winning FaceGen head is Corpus Renovatum's HPH+ conversion of a vanilla-layout head
(its reports' kind "vanilla"), of an adult on a living race with a mapping. Those heads are already on HPH+ and their
NPCs already have the HPH+ head part, so a new face changes only vertex positions. Writes work/survey.json.
"""
import csv
import json
from collections import Counter
from pathlib import Path

from .facegen import parse_name
from .i18n import noop, tr, trn
from .records import base_race, is_child, load_npcs
from .shared import (MEN_REPORTS, WOMEN_REPORTS, NoModsFolder, game_files, hph, renovatum_dir, report, same_file,
                     source_key)

# Generated output that copies FaceGen heads for its own reasons (ParallaxGen's shader patching). It is rebuilt from
# whatever wins below it, so a head it overrides still counts as Corpus Renovatum's; the user re-runs the generator
# after installing Corpus Integrum's output. Found by these marker files at a mod's root.
GENERATED_MARKERS = ("ParallaxGen_Diff.json", "PGPatcher.esp")
REPORTS = ((WOMEN_REPORTS, "kind"), (MEN_REPORTS, "layout"))
# Skip reasons are stored as these English keys; only the display is translated.
SKIP_TEXT = {
    "no record": noop("no winning NPC record"),
    "child": noop("a child"),
    "vampire race": noop("a vampire race"),
    "no vampire look": noop("a vampire race, and the vampire look isn't measured yet (run the mapping step again)"),
    "face from a template": noop("the face comes from a template NPC"),
    "no mapping for the group": noop("no mapping for its race and sex yet"),
    "no corpus for the sex": noop("no corpus mod gives faces of its sex"),
    "another mod's head wins": noop("another mod's head wins in the load order"),
}


def candidates(output_dir, npcs, mapped_groups, vampires=None):
    """[target dict] for every vanilla-layout head Corpus Renovatum converted, with why it is or isn't a target.
    Vampire-race NPCs (Bethesda sculpted them gaunt) are targets with "vampire": True when `vampires` is True: they get
    their living race's new face, made gaunt (vampires.py). False: they keep their face (skip "vampire race"); None:
    they would be targets, but the gaunt shapes aren't there yet (skip "no vampire look")."""
    out = []
    for names, col in REPORTS:
        path = report(output_dir, names)
        if path is None:
            print(tr("{file} isn't in Corpus Renovatum's output; run that side of the tool first.").format(file=names[0]))
            continue
        with open(path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r[col] != "vanilla" or r["status"] != "ok" or r.get("target") == "UBE":   # not on HPH+
                    continue
                key = parse_name(r["file"])
                n = npcs.get(key) if key else None
                t = {"file": r["file"], "source": r["source"], "form": n.form if n else None}
                if n is None:
                    t["skip"] = "no record"
                else:
                    group = f"{base_race(n.race)}_{'F' if n.female else 'M'}"
                    t.update(edid=n.edid, race=n.race, female=n.female, weight=n.weight, group=group)
                    if is_child(n.race):
                        t["skip"] = "child"
                    elif n.race != base_race(n.race) and not vampires:
                        t["skip"] = "vampire race" if vampires is False else "no vampire look"
                    elif n.has_template:
                        t["skip"] = "face from a template"
                    elif group not in mapped_groups:
                        sex = "F" if n.female else "M"
                        t["skip"] = ("no mapping for the group" if any(m.endswith("_" + sex) for m in mapped_groups)
                                     else "no corpus for the sex")
                    elif n.race != base_race(n.race):
                        t["vampire"] = True
                out.append(t)
    return out


def take(picked, count):
    """The first `count` targets by FormID, half women and half men; when only one sex is there, all of that sex."""
    women = sorted((t for t in picked if t["female"]), key=lambda t: t["form"])
    men = sorted((t for t in picked if not t["female"]), key=lambda t: t["form"])
    half = count if not men else 0 if not women else count // 2
    return women[:half] + men[:count - min(half, len(women))]


def mapped_groups(report):
    """{race_sex: mapping file name} from the mapping report: a group's own mapping, or the pool it belongs to."""
    out = {}
    for g, v in report.items():
        if v.get("pool"):
            continue
        name = v.get("mapping") or (g if v.get("best") else None)
        if name:
            out[g.rsplit("_", 1)[0]] = name
    return out


def integrum_outputs(g, work):
    """The mods holding Corpus Integrum's own baked heads, which survey passes over (they replace Corpus Renovatum's
    heads on purpose): those with bake's marker file, and the folder the last bake wrote to when it holds nothing but
    that bake's heads (an output baked before the marker existed; bake.is_ours)."""
    from .bake import MARKER, is_ours
    from .fingerprint import norm
    ours = set(g.generated_outputs((MARKER,)))
    try:
        prev = json.loads((Path(work) / "bake.json").read_text(encoding="utf-8"))
        out = prev.get("out")
    except (OSError, ValueError, AttributeError):
        prev, out = None, None
    if out:
        for name, root in getattr(g, "enabled_roots", []):
            if norm(root) == norm(out) and is_ours(root, prev):
                ours.add(name)
    return ours


def run(args):
    work = Path(args.work)
    report = json.loads((work / "mappings" / "report.json").read_text(encoding="utf-8"))
    mapped = mapped_groups(report)
    from .vampires import GAUNT_FILE
    vampires = False if getattr(args, "skip_vampires", False) else (True if (work / "mappings" / GAUNT_FILE).is_file()
                                                                     else None)
    gamefiles = hph("gamefiles")
    g = game_files(source_key(args))
    out_dir = renovatum_dir(args, g)
    if out_dir is None:
        raise NoModsFolder()
    print(tr("Reading NPC records from the plugins."))
    targets = candidates(out_dir, load_npcs(g, getattr(args, "workers", None)), mapped, vampires)
    generated = set(g.generated_outputs(GENERATED_MARKERS)) - {gamefiles.GAME_DATA, gamefiles.PLAIN_DATA}
    ours = integrum_outputs(g, work) - {gamefiles.GAME_DATA, gamefiles.PLAIN_DATA}

    def renovatums(win, rel):
        """The winning head is Corpus Renovatum's: from its output mod (by name), or the same file as its output's
        copy (Vortex's mod under another name, or a copy in a Data folder with no mod manager)."""
        return g.origin(win) == out_dir.name or same_file(win, out_dir / rel)

    for t in targets:
        if "skip" in t:
            continue
        win = next((p for _, p in g.copies(t["file"], skip=generated | ours)), None)
        if win is None or not renovatums(win, t["file"]):
            t["skip"] = "another mod's head wins"
            t["winner"] = g.origin(win) if win else None
        else:
            t["mapping"] = mapped[t["group"]]
            t["src"] = str(win)
            top = g.find(t["file"])
            if top is not None and g.origin(top) in generated:
                t["regenerate"] = g.origin(top)
    picked = [t for t in targets if "skip" not in t]
    if args.source:
        picked = [t for t in picked if t["source"] == args.source]
    if getattr(args, "sex", None):
        picked = [t for t in picked if t["female"] == (args.sex == "F")]
    if args.count:
        picked = take(picked, args.count)
    (work / "survey.json").write_text(json.dumps({"targets": picked, "all": targets}, indent=1), encoding="utf-8")
    skipped = Counter(t["skip"] for t in targets if "skip" in t)
    regen = sorted({t["regenerate"] for t in picked if "regenerate" in t})
    print(trn("{n} target NPC.", "{n} target NPCs.", len(picked)).format(n=len(picked)))
    n = sum(1 for t in picked if t.get("vampire"))
    if n:
        print(trn("{n} of them is of a vampire race: it gets a new face of its living race, made gaunt.",
                  "{n} of them are of vampire races: they get new faces of their living races, made gaunt.",
                  n).format(n=n))
    for reason, n in skipped.items():
        print(trn("Not a target, {n} head: {reason}.", "Not targets, {n} heads: {reason}.", n).format(
            n=n, reason=tr(SKIP_TEXT.get(reason, reason))))
    if regen:
        print(tr("After installing the new heads, run again the tool that builds {mods}: it copies these heads "
                 "and must copy the new ones.").format(mods=", ".join(regen)))
