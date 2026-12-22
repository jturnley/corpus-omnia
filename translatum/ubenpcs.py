"""Phase 3 of the UBE heads (docs/corpus_renovatum_ube_scope.md): every woman whose head goes to UBE's head moves to
UBE's race, with UBE's face and mouth head parts, through override plugins.

A UBE head's neck is cut for UBE's body, and the game gives UBE's body only to UBE's races, so a converted NPC has to
change race: NordRace becomes 00UBE_NordRace, NordRaceVampire 00UBE_NordRaceVampire, and so on (each UBE race's
editor ID is the vanilla one's with "00UBE_" in front). An NPC whose race has no UBE twin (Khajiit, Argonians,
elders, custom races) isn't converted at all, so no UBE head is written without the race it needs.

Each override copies the NPC's winning record and changes only:
- its race (RNAM), to the UBE twin;
- its head parts (PNAM): every face head part and every mouth (a misc head part whose model is a mouth) is replaced
  by UBE's 00UBE_FemaleHead and 00UBE_FemaleMouth. Eyes, brows, lashes, hair and scars stay the NPC's own, as the
  FaceGen head keeps them;
- its skin (WNAM) is taken out, so the NPC wears its UBE race's skin: a skin armor made for vanilla races has no body
  for UBE's, and the NPC would have none.
Name, tint layers, skin tone, height and weight stay as they are. The FaceGen head carries the baked tint, which
phase 4 redraws on UBE's UV layout.

As with Corpus Renovatum's vanilla heads (npcs.py), there is one ESL-flagged plugin per plugin that owns a winning
record, named PLUGIN_PREFIX + that plugin, with that plugin's masters in the same order so every copied FormID keeps its
meaning, followed by the plugins UBE's race and head parts come from.

Translation: gettext domain "corpus_translatum", see translatum/i18n.py; Corpus Renovatum's run prints what it
returns.
"""
import os
import re
from collections import defaultdict

import heads
import npcs
from translatum.i18n import tr, trn

PLUGIN_PREFIX = "UBE NPCs - "
RACE_PREFIX = "00ube_"            # UBE's race for a vanilla race: its editor ID with this in front
DROP = {b"WNAM"}                  # the NPC's own skin: UBE's races dress the NPC in UBE's


def is_mouth(rec):
    """Whether a head part record is a mouth: a misc head part whose model is a mouth mesh (as UBE's and HPH's are)."""
    return bool(rec) and rec.get("type") == "misc" and "mouth" in (rec.get("model") or "").lower()


def ube_races(races):
    """{race key: UBE twin key} for every race that has one (and every UBE race, onto itself), from npcs.load_races."""
    by_edid = {edid.lower(): k for k, (edid, _) in races.items() if edid}
    out = {}
    for k, (edid, _) in races.items():
        low = (edid or "").lower()
        if low.startswith(RACE_PREFIX):
            out[k] = k
        elif RACE_PREFIX + low in by_edid:
            out[k] = by_edid[RACE_PREFIX + low]
    return out


def plan(g, info, action, reason, keys, recs, facegen_npc):
    """Check every head that converts to UBE's head (`keys`): the NPC behind it, and a UBE race for its race. A head
    that fails a check isn't converted (`action` None, with `reason`). Returns {key: plan} for those that pass.
    `recs`: every head part, by editor ID lower (headparts.load_head_parts); facegen_npc(key): the NPC's key."""
    def skip(k, why):
        action[k], reason[k] = None, f"UBE head: {why}"

    face, mouth = recs.get(heads.UBE_SHAPE.lower()), recs.get(heads.UBE_MOUTH_SHAPE.lower())
    if not face or not mouth:
        for k in keys:
            skip(k, "UBE 2.0's head parts (UBE_AllRace.esp) aren't in the load order")
        return {}
    by_key = {r["key"]: r for r in recs.values()}
    wanted = {}
    for k in sorted(keys):
        npc = facegen_npc(k)
        if not npc:
            skip(k, "file name isn't an NPC FormID")
        else:
            wanted[npc] = k
    if not wanted:
        return {}
    races = npcs.load_races(g.plugins)
    twins = ube_races(races)
    winners = npcs.load_winners(g.plugins, set(wanted))
    plans = {}
    for npc, k in sorted(wanted.items(), key=lambda x: x[1]):
        w = winners.get(npc)
        if not w:
            skip(k, "no NPC record in the load order for this FaceGen file")
            continue
        body, d = npcs.decode(w)
        race = d.get("race")
        name = (races.get(race) or ("",))[0] or (f"{race[0]}:{race[1]:06X}" if race else "none")
        why = ("the NPC record is deleted" if d["deleted"] else "the NPC isn't female" if not d["female"]
               else "the NPC takes its looks from a template" if d["traits"]
               else f"no UBE race for {name}" if race not in twins else None)
        if why:
            skip(k, why)
            continue
        twin = twins[race]
        plans[k] = {"winner": w, "body": body, "race": (twin, races[twin][1]), "race_name": races[twin][0],
                    "face": face, "mouth": mouth,
                    "drop": lambda key: (by_key.get(key) or {}).get("type") == "face" or is_mouth(by_key.get(key))}
    return plans


def override(p, masters):
    """The UBE override of plan `p`'s NPC record, its FormIDs numbered by `masters` (which it extends with the
    plugins UBE's race and head parts come from)."""
    low = [m.lower() for m in masters]

    def ref(key, plugin):
        if key[0] not in low:
            masters.append(plugin)
            low.append(key[0])
        return (low.index(key[0]) << 24) | key[1]

    race = ref(*p["race"])
    parts = [ref(p["face"]["key"], p["face"]["plugin"]), ref(p["mouth"]["key"], p["mouth"]["plugin"])]
    return npcs.rewrite(p["body"], p["winner"], p["drop"], parts, race=race, drop=DROP)


def write(g, out, plans, done, results, dry_run):
    """One override plugin per plugin that owns a converted NPC's winning record. Returns the lines to print."""
    by_plugin = defaultdict(list)
    for k in done:
        by_plugin[plans[k]["winner"]["plugin"]].append(k)
    if not by_plugin:
        return []
    names, races = set(), defaultdict(int)
    for plugin, keys in sorted(by_plugin.items(), key=lambda x: x[0].lower()):
        w0 = plans[keys[0]]["winner"]
        masters = list(w0["masters"]) + [plugin]
        recs = [(plans[k]["winner"]["header"], override(plans[k], masters)) for k in sorted(keys)]
        stem = re.sub(r"[^\w .,'()&+-]", "_", os.path.splitext(plugin)[0])[:40].strip()
        name = f"{PLUGIN_PREFIX}{stem}.esp"
        n = 2
        while name.lower() in names:
            name, n = f"{PLUGIN_PREFIX}{stem} {n}.esp", n + 1
        names.add(name.lower())
        for k in keys:
            races[plans[k]["race_name"]] += 1
        if not dry_run:
            npcs.write_plugin(out / name, masters, recs, author="Corpus Translatum",
                              strings=npcs.strings_for(g, w0, [b for _, b in recs]))
            for k in keys:
                results[k] = ("ok", f"race {plans[k]['race_name']} and UBE's head parts set by {name}")
    total = sum(len(v) for v in by_plugin.values())
    line = (trn("{n} NPC would move to UBE's race, with UBE's head parts, through override plugins.",
                "{n} NPCs would move to UBE's races, with UBE's head parts, through override plugins.", total)
            if dry_run else
            trn("{n} NPC moves to UBE's race, with UBE's head parts, through override plugins.",
                "{n} NPCs move to UBE's races, with UBE's head parts, through override plugins.", total))
    return [line.format(n=total),
            tr("By race: {races}.").format(races=", ".join(f"{r} {n}" for r, n in sorted(races.items()))),
            trn("{n} override plugin is named \"{prefix}<plugin>.esp\". Enable it after every other plugin, Corpus "
                "Renovatum's included.",
                "{n} override plugins are named \"{prefix}<plugin>.esp\". Enable them all, after every other plugin, "
                "Corpus Renovatum's included.", len(by_plugin)).format(n=len(by_plugin), prefix=PLUGIN_PREFIX)]
