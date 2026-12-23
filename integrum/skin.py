"""The skin the new heads wear, for bake's --skin.

own (the default): each head keeps the textures its NPC's FaceGen head named, and the NPC its body skin.

largest, or a corpus mod's name: the heads follow the skin of one corpus mod for each sex, by default the one that gave
the corpus the most heads of that sex (women and men may learn from different mods). For each race and sex, the skin most of that mod's NPCs of that race and sex wear (their WNAM skin
armor, or none: the race's own skin), and the head textures most of those heads name. Then, for each target:
  - an NPC that wears a skin armor of its own keeps it, and its head keeps its textures. Skin armors carry more than a
    body: wigs and hair (Racial Skin Variance's "keep skin-armor hair" problem), creature and corpse bodies, a
    follower's own body. A skin armor is never replaced, so nothing they carry is lost;
  - when the mod's NPCs wear their race's own skin, nothing changes: the heads already name the race's head textures,
    which a skin replacer (BnP and the like) replaces, and Racial Skin Variance (RSV) gives every NPC it covers its
    race's skin and head textures in game. RSV finds the head by its head part's name, which bake keeps. RSV's own
    textures are not written into the heads: an NPC RSV leaves alone (its RSVignore keyword: NPCs whose skin armor
    carries hair, NPCs a patch hub excludes) keeps the plain race skin on its body, and its head has to match that;
  - when they wear a skin armor, the head gets that mod's head textures (diffuse, normal, subsurface, specular; the
    complexion detail and the tint keep the NPC's paths; tints.py may write a new tint there) and the body that skin
    armor, through a SkyPatcher line
    (bake writes SKSE\\Plugins\\SkyPatcher\\npc\\Corpus Integrum\\CorpusIntegrum_Skin.ini). With RSV active the NPC
    also gets RSVignore, the keyword RSV checks, so RSV doesn't put its own skin over the one chosen; SkyPatcher adds
    it as the game loads, before RSV's distribution runs.
"""
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from .corpus import group_parts
from .i18n import tr
from .records import base_race
from .shared import hph

OWN = "own"
LARGEST = "largest"
SLOTS = (0, 1, 2, 7)        # diffuse, normal, subsurface, specular; 3 (detail) and 6 (tint) stay the NPC's own
RSV_PLUGIN = "Racial Skin Variance - SPID.esp"
RSV_IGNORE = f"{RSV_PLUGIN}|A0B"     # its RSVignore keyword
INI_REL = Path("SKSE") / "Plugins" / "SkyPatcher" / "npc" / "Corpus Integrum" / "CorpusIntegrum_Skin.ini"
LINE_NPCS = 100             # NPCs per SkyPatcher line
SKIN_VERSION = 1            # raise when what the heads or the INI get changes: it is in every head's bake key
MIN_SHARED = 2              # a skin armor fewer of the mod's heads wear is that NPC's own body, not a skin type


class OldCorpus(Exception):
    """The corpus was made before it recorded each head's file: the corpus step has to run again."""


def corpus_heads(corpus_dir):
    """{mod: [(form, race, sex, FaceGen file)]} of the corpus the corpus step wrote into `corpus_dir`."""
    corpus_dir = Path(corpus_dir)
    groups = json.loads((corpus_dir / "summary.json").read_text(encoding="utf-8"))["groups"]
    out = defaultdict(list)
    for name in sorted(groups):
        z = np.load(corpus_dir / f"{name}.npz")
        if "paths" not in z.files:
            raise OldCorpus(name)
        race, sex, _ = group_parts(name)
        for form, mod, path in zip(z["ids"], z["mods"], z["paths"]):
            out[str(mod)].append((str(form), race, sex, str(path)))
    return dict(out)


def contributor(heads, choice):
    """The corpus mod whose skin the heads follow: the one with the most heads for LARGEST (ties: by name), else the
    mod named `choice` (case ignored); None when there is no such mod."""
    if not heads:
        return None
    if choice == LARGEST:
        return min(heads, key=lambda m: (-len(heads[m]), m.lower()))
    return next((m for m in sorted(heads) if m.lower() == choice.strip().lower()), None)


def npc_key(form):
    """The records key, (plugin lower case, object id), of a "Plugin.esp:01A2B3" form."""
    plugin, oid = form.rsplit(":", 1)
    return plugin.lower(), int(oid, 16)


def skypatcher_form(form):
    """ "Plugin.esp:000D64" as SkyPatcher writes it: "Plugin.esp|D64"."""
    plugin, oid = form.rsplit(":", 1)
    return f"{plugin}|{int(oid, 16):X}"


def head_textures(path):
    """{slot: texture} of SLOTS on the head shape (the one with a FaceGen tint) of FaceGen file `path`; None when it
    can't be read."""
    heads = hph("heads")
    try:
        nif = heads.pynifly.NifFile(str(path))
        head = next((s for s in nif.shapes if (s.textures or {}).get("FacegenDetail")), None)
        if head is None:
            return None
        got = {slot: heads._read_slot(nif, head, slot) for slot in SLOTS}
        return {slot: t for slot, t in got.items() if t} or None
    except Exception:  # noqa: BLE001 (a head that can't be read just doesn't vote)
        return None


def _textures_task(path):
    t = head_textures(path)
    return None if t is None else sorted(t.items())


def worn_skin(npc, usable, rsv_ignored=None):
    """The skin `npc` (a corpus mod's NPC) wears in game, as plan() counts it: "" for its race's own; its skin armor
    when `usable` says the armor can go on other NPCs (no hair, wig or other head part); None when it can't. With
    Racial Skin Variance active (`rsv_ignored`, the NPCs it leaves alone, not None), an NPC it covers wears RSV's
    race skin whatever its record says, so counts as ""."""
    if npc is None or not npc.skin:
        return ""
    if rsv_ignored is not None and not ignored(npc, rsv_ignored):
        return ""
    return npc.skin if usable(npc.skin) else None


def ignored(npc, rsv_ignored):
    """Whether Racial Skin Variance leaves `npc` alone: rsv_ignored() names it by form or EditorID."""
    forms, edids = rsv_ignored
    return npc.form.lower() in forms or (npc.edid or "").lower() in edids


def plan(heads, npcs, usable=lambda skin: True, rsv_ignored=None, workers=None):
    """{(race, sex): {"skin": skin armor form or "" for the race's own, "textures": {slot: path} or None, "heads": n}}
    for one corpus mod's `heads` (from corpus_heads). `npcs`: records.load_npcs's result; `usable` and `rsv_ignored`:
    see worn_skin. The skin is the one most of that race's and sex's NPCs wear (ties: by name), counting only skins
    other NPCs could wear: the race's own, or a skin armor without head parts that at least MIN_SHARED of the mod's
    heads wear (one NPC's own body is no skin type). The textures, for a skin armor, are the set most of those heads
    name (ties: by text), so the result doesn't depend on the order or the worker count."""
    from .parallel import pmap
    by = defaultdict(list)
    for form, race, sex, path in heads:
        by[(base_race(race), sex)].append((worn_skin(npcs.get(npc_key(form)), usable, rsv_ignored), path))
    worn = Counter(s for rows in by.values() for s, _ in rows if s)
    out, todo = {}, []
    for k in sorted(by):
        votes = Counter(s for s, _ in by[k] if s is not None and (not s or worn[s] >= MIN_SHARED))
        if not votes:
            out[k] = {"skin": None, "textures": None, "heads": len(by[k])}
            continue
        skin = min(votes, key=lambda s: (-votes[s], s))
        out[k] = {"skin": skin, "textures": None, "heads": len(by[k])}
        if skin:
            todo += [(k, p) for s, p in by[k] if s == skin and p]
    read = pmap(_textures_task, [p for _, p in todo], workers) if todo else []
    sets = defaultdict(Counter)
    for (k, _), t in zip(todo, read):
        if t:
            sets[k][json.dumps(t)] += 1
    for k, c in sets.items():
        best = min(c, key=lambda t: (-c[t], t))
        out[k]["textures"] = {int(slot): p for slot, p in json.loads(best)}
    return out


def rsv_ignored(g):
    """({form lower case}, {EditorID lower case}) of the NPCs Racial Skin Variance leaves alone: those its RSVignore
    keyword goes to through SkyPatcher (keywordsToAdd naming it, filterByNpcs forms) or SPID (Keyword = RSVignore with
    a list of NPCs by EditorID or form). SPID lines that pick NPCs by name, faction or the like aren't followed; an
    NPC they cover counts as covered by RSV."""
    import os
    import re
    forms, edids = set(), set()
    kw = re.compile(r"racial skin variance - spid\.esp\|0*a0b\b|\brsvignore\b", re.I)
    for rel, path in sorted(g.walk(os.path.join("SKSE", "Plugins", "SkyPatcher", "npc")).items()):
        if ".ini" not in Path(rel).name:
            continue
        for line in _lines(path):
            if not kw.search(line.split("keywordsToAdd=", 1)[-1]) or "keywordsToAdd=" not in line:
                continue
            m = re.search(r"filterByNpcs=([^:]*)", line)
            for tok in (m.group(1).split(",") if m else []):
                if "|" in tok:
                    plugin, oid = tok.strip().rsplit("|", 1)
                    try:
                        forms.add(f"{plugin}:{int(oid, 16):06X}".lower())
                    except ValueError:
                        pass
    for path in _distr_files(g):
        for line in _lines(path):
            m = re.match(r"\s*Keyword\s*=\s*RSVignore\s*\|([^|]*)", line, re.I)
            if not m:
                continue
            for tok in m.group(1).split(","):
                tok = tok.strip()
                if not tok or tok.upper() == "NONE" or tok[0] in "-*" or "+" in tok:
                    continue
                if "~" in tok:
                    oid, plugin = tok.split("~", 1)
                    try:
                        forms.add(f"{plugin.strip()}:{int(oid, 16):06X}".lower())
                    except ValueError:
                        pass
                else:
                    edids.add(tok.lower())
    return forms, edids


def _lines(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def _distr_files(g):
    """SPID's *_DISTR.ini files in the Data folder's root, the winning copy of each."""
    if getattr(g, "vortex", None):
        return [p for rel, p in sorted(g.walk("").items()) if "\\" not in rel and "/" not in rel
                and rel.lower().endswith("_distr.ini")]
    seen = {}
    for _name, root in g.roots:
        try:
            for e in os.scandir(root):
                if e.is_file() and e.name.lower().endswith("_distr.ini"):
                    seen.setdefault(e.name.lower(), e.path)
        except OSError:
            pass
    return [seen[k] for k in sorted(seen)]


def choose(target, skins, npcs):
    """(textures for the head or None, the skin armor form for the body or None, why) for one generate.json
    target. why: "own skin" (it wears a skin armor of its own, kept), "no match" (the mod has no heads of its race
    and sex), "race skin" (the mod's NPCs wear their race's own skin: nothing changes), "no textures" (none of the
    mod's heads with that skin could be read), "vampire" (a vampire-race NPC keeps its race's skin and head
    textures: its pale vampire skin goes with the gaunt face), "ube" (an NPC on UBE's head and body, whose layout those
    textures aren't made for) or "skin"."""
    if target.get("ube"):
        return None, None, "ube"
    race = target.get("race") or ""
    if race != base_race(race):
        return None, None, "vampire"
    npc = npcs.get(npc_key(target["form"]))
    if npc is not None and npc.skin:
        return None, None, "own skin"
    s = skins.get((base_race(target.get("race") or ""), "F" if target.get("female") else "M"))
    if s is None or s["skin"] is None:
        return None, None, "no match"
    if not s["skin"]:
        return None, None, "race skin"
    if not s["textures"]:
        return None, None, "no textures"
    return s["textures"], s["skin"], "skin"


def _mods(mod):
    """{sex: mod} from bake's choice: one mod name (both sexes) or {sex: mod}."""
    return {"F": mod, "M": mod} if isinstance(mod, str) else dict(mod)


def ini_text(mod, reskinned, rsv):
    """The SkyPatcher INI for `reskinned`, [(target form, skin armor form)], sorted; "" when there is none. With
    `rsv`, those NPCs also get RSV's RSVignore."""
    if not reskinned:
        return ""
    names = " and ".join(sorted(set(_mods(mod).values())))
    lines = [f"; Corpus Integrum: the body skin of {names}, the corpus mod(s) the new heads follow, for the NPCs that",
             "; got their head textures. Written by Corpus Integrum's bake step, which rewrites or removes it."]
    by_skin = defaultdict(list)
    for form, skin in sorted(reskinned):
        by_skin[skin].append(skypatcher_form(form))
    for skin in sorted(by_skin):
        forms = by_skin[skin]
        for i in range(0, len(forms), LINE_NPCS):
            lines.append(f"filterByNpcs={','.join(forms[i:i + LINE_NPCS])}:skin={skypatcher_form(skin)}")
    if rsv:
        lines.append("; RSVignore, so Racial Skin Variance doesn't put its own skin over this one.")
        forms = sorted(skypatcher_form(f) for f, _ in reskinned)
        for i in range(0, len(forms), LINE_NPCS):
            lines.append(f"filterByNpcs={','.join(forms[i:i + LINE_NPCS])}:keywordsToAdd={RSV_IGNORE}")
    return "\n".join(lines) + "\n"


def report(why, mod, rsv, ini):
    """Print what the skin choice did: `why`, a Counter of choose()'s reasons."""
    from .i18n import trn
    mods = _mods(mod)
    if len(set(mods.values())) == 1 and len(mods) == 2:
        print(tr("The heads follow the skin of {mod}.").format(mod=mods["F"]))
    else:
        if mods.get("F"):
            print(tr("Women's heads follow the skin of {mod}.").format(mod=mods["F"]))
        if mods.get("M"):
            print(tr("Men's heads follow the skin of {mod}.").format(mod=mods["M"]))
    n = why.get("skin", 0)
    if n:
        print(trn("{n} NPC gets its head textures and body skin.", "{n} NPCs get its head textures and body skin.",
                  n).format(n=n))
        print(trn("Its body skin is set in {file}, which needs SkyPatcher.",
                  "Their body skin is set in {file}, which needs SkyPatcher.", n).format(file=ini))
        if rsv:
            print(trn("Racial Skin Variance is active: this NPC gets its RSVignore keyword, so it leaves the skin "
                      "alone.",
                      "Racial Skin Variance is active: these NPCs get its RSVignore keyword, so it leaves their skin "
                      "alone.", n))
    n = why.get("race skin", 0)
    if n:
        print(trn("{n} NPC wears its race's own skin, as that mod's NPCs do: nothing to change.",
                  "{n} NPCs wear their race's own skin, as that mod's NPCs do: nothing to change.", n).format(n=n))
        if rsv:
            print(trn("Racial Skin Variance is active and gives it its race's skin and head textures in game.",
                      "Racial Skin Variance is active and gives them their race's skin and head textures in game.",
                      n))
    n = why.get("ube", 0)
    if n:
        print(trn("{n} NPC on UBE's head and body keeps UBE's skin, as that mod's isn't made for UBE.",
                  "{n} NPCs on UBE's head and body keep UBE's skin, as that mod's isn't made for UBE.", n).format(n=n))
    n = why.get("vampire", 0)
    if n:
        print(trn("{n} NPC of a vampire race keeps its race's skin and head textures.",
                  "{n} NPCs of vampire races keep their races' skin and head textures.", n).format(n=n))
    n = why.get("own skin", 0)
    if n:
        print(trn("{n} NPC keeps the skin armor it wears, which may carry hair, a wig or a body of its own.",
                  "{n} NPCs keep the skin armors they wear, which may carry hair, wigs or bodies of their own.",
                  n).format(n=n))
    n = why.get("no match", 0)
    if n:
        print(trn("{n} NPC keeps its skin: that mod has no heads of its race and sex with a skin other NPCs can "
                  "wear.",
                  "{n} NPCs keep their skin: that mod has no heads of their race and sex with a skin other NPCs can "
                  "wear.", n).format(n=n))
    n = why.get("no textures", 0)
    if n:
        print(trn("{n} NPC keeps its skin: none of that mod's heads with the skin could be read.",
                  "{n} NPCs keep their skin: none of that mod's heads with the skin could be read.", n).format(n=n))
