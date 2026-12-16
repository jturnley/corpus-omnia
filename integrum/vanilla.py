"""Vanilla FaceGen heads carried onto High Poly Head+, in memory, the way Corpus Renovatum converts them.

Bethesda's own heads for every base-game and DLC NPC are in "Skyrim - Meshes0.bsa". For training they are read from
there, never from the load order, so each one is the original that an overhaul replaced. The conversion is
Corpus Renovatum's: the head is brought into HPH+'s frame through both shapes' skin-to-head-bone transforms, its sculpt is
measured against Bethesda's own vanilla head mesh, and that sculpt is carried onto HPH+
(hph_male_plus.facegen.male_vanilla_fit, for both sexes). Nothing is written to the game.
"""
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from .i18n import noop
from .shared import hph

BASE_BSA = "Skyrim - Meshes0.bsa"
FACEGEOM_PREFIX = "meshes\\actors\\character\\facegendata\\facegeom\\"
VANILLA_HEAD = {"F": r"meshes\actors\character\character assets\femalehead.nif",
                "M": r"meshes\actors\character\character assets\malehead.nif"}
HPHP_HEAD = {"F": r"meshes\HPHP\head\femalehead.nif", "M": r"meshes\HPHP\head\malehead.nif"}


class VanillaArchive:
    """The base game's mesh archive: vanilla FaceGen heads and the vanilla head meshes."""

    def __init__(self, data_dir, scratch=None):
        gamefiles = hph("gamefiles")
        self.bsa = gamefiles.BSA(Path(data_dir) / BASE_BSA)
        self.scratch = Path(scratch or tempfile.mkdtemp(prefix="corpus_integrum_vanilla_"))

    def heads(self):
        """{(plugin, object id): archive key} for every FaceGen head in the archive."""
        out = {}
        for key in self.bsa.files:
            if key.startswith(FACEGEOM_PREFIX) and key.endswith(".nif"):
                plugin, name = key[len(FACEGEOM_PREFIX):].split("\\", 1)
                try:
                    out[(plugin, int(name[:-4], 16) & 0xFFFFFF)] = key
                except ValueError:
                    pass
        return out

    def extract(self, key):
        """The file at archive key `key`, written to the scratch folder (PyNifly reads files, not bytes)."""
        p = self.scratch / key
        if not p.is_file():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(self.bsa.read(key))
        return p


class VanillaToHPHP:
    """Converts one sex's vanilla FaceGen heads onto HPH+."""

    def __init__(self, sex, vanilla_head_nif, hphp_head_nif):
        heads = hph("heads")
        heads.load_pynifly()
        self.heads = heads
        s = heads.pynifly.NifFile(str(hphp_head_nif)).shapes[0]
        self.hp = SimpleNamespace(P=np.asarray(s.verts, dtype=float), tris=s.tris, frame=s)
        # male_vanilla_fit is VanillaFit with the vanilla head brought into HPH+'s frame through the skin-to-head-bone
        # transforms. It suits both sexes: the archive's femalehead.nif keeps its vertices in head-bone space too
        # (heads.VanillaFit assumes model space, which only holds for replacers such as GT - Softbody's copy).
        self.fit = hph("hph_male_plus.facegen").male_vanilla_fit(vanilla_head_nif, self.hp)
        self.ref_x = heads._bone_xf(s)
        if self.ref_x is None:
            raise ValueError("the HPH+ head isn't skinned to the head bone")

    def convert(self, facegen_nif, marks=False):
        """(HPH+ vertices, None), or (None, reason); with `marks`, a third item: the eye and mouth landmarks of its
        head parts in the same frame (regions.facegen_marks; NaN rows when a part is missing)."""
        from .regions import facegen_marks
        heads = self.heads
        nif = heads.pynifly.NifFile(str(facegen_nif))
        head, _ = heads.find_head(nif, [self.fit.topology])
        nothing = np.full((3, 3), np.nan)
        if head is None:
            return (None, "no vanilla head", nothing) if marks else (None, "no vanilla head")
        src_x = heads._bone_xf(head)
        if src_x is None:
            why = "head not skinned to the head bone"
            return (None, why, nothing) if marks else (None, why)
        verts = self.ref_x.from_bone(src_x.to_bone(head.verts))
        out = self.fit.sculpt(verts, self.fit.topology.verts)
        if not marks:
            return out, None
        parts = []
        for s in nif.shapes:
            sx = heads._bone_xf(s) if s is not head else None
            if sx is not None:
                parts.append((s.name, self.ref_x.from_bone(sx.to_bone(s.verts))))
        return out, None, facegen_marks(parts)


# Skip reasons are stored as these English keys; only the display is translated.
SKIP_TEXT = {
    "no record": noop("no winning NPC record"),
    "child or no race": noop("a child, or no race"),
    "no vanilla head": noop("not on the vanilla human head (beast races and custom heads)"),
    "head not skinned to the head bone": noop("head not skinned to the head bone"),
}


_CONVS = {}    # one worker's converters, built once by _init_convs


def _init_convs(paths):
    """Worker start: build the female and male converters from {sex: (vanilla head NIF, HPH+ head NIF)}."""
    for sex, (vanilla, hphp) in paths.items():
        _CONVS[sex] = VanillaToHPHP(sex, vanilla, hphp)


def _convert_one(task):
    """(verts or None, reason) for one extracted vanilla FaceGen head; runs in a worker."""
    sex, path = task
    return _CONVS[sex].convert(path, marks=True)


def capture(args):
    """Convert every vanilla FaceGen head onto HPH+ and pair it with the corpus head of the same NPC.

    Writes work/vanilla/<group>.npz (every converted head: verts, ids, marks) and work/pairs/<group>.npz (vanilla,
    overhaul, ids, mods, marks: one row per corpus head whose NPC has a vanilla head), grouped like the corpus (race,
    sex, HPH+ layout). marks: each vanilla head's eye and mouth landmarks (regions.facegen_marks), which place the face
    regions the mapping report is broken down by."""
    import json
    from collections import Counter, defaultdict

    from .corpus import group_name
    from .facegen import layout_key
    from .i18n import tr, trn
    from .records import base_race, is_child, load_npcs

    gamefiles = hph("gamefiles")
    work = Path(args.work)
    from .shared import game_files, source_key
    g = game_files(source_key(args))
    arc = VanillaArchive(g.game_data, work / "vanilla_bsa")
    from .parallel import pmap
    paths = {}
    for sex in ("F", "M"):
        hphp = g.find(HPHP_HEAD[sex])
        if hphp is None:
            raise FileNotFoundError(HPHP_HEAD[sex])
        paths[sex] = (str(arc.extract(gamefiles.norm(VANILLA_HEAD[sex]))), str(hphp))
    _init_convs({"F": paths["F"]})
    layout = layout_key(len(_CONVS["F"].hp.P), _CONVS["F"].hp.tris)
    print(tr("Reading NPC records from the plugins."))
    npcs = load_npcs(g, getattr(args, "workers", None))
    keys = arc.heads()
    print(trn("{n} vanilla head to convert.", "{n} vanilla heads to convert.", len(keys)).format(n=len(keys)))
    groups = defaultdict(lambda: {"rows": [], "ids": [], "marks": []})
    skipped = Counter()
    todo = []
    for key, akey in sorted(keys.items()):
        npc = npcs.get(key)
        if npc is None:
            skipped["no record"] += 1
            continue
        if is_child(npc.race) or not npc.race:
            skipped["child or no race"] += 1
            continue
        todo.append((npc, ("F" if npc.female else "M", str(arc.extract(akey)))))
    done = pmap(_convert_one, [t for _, t in todo], getattr(args, "workers", None), init=_init_convs,
                initargs=(paths,), progress=tr("Converting vanilla heads"))
    for (npc, _), (verts, why, marks) in zip(todo, done):
        if verts is None:
            skipped[why] += 1
            continue
        grp = groups[group_name(layout, base_race(npc.race), npc.female)]
        grp["rows"].append(verts.astype(np.float32))
        grp["ids"].append(npc.form)
        grp["marks"].append(marks)

    vdir, pdir = work / "vanilla", work / "pairs"
    vdir.mkdir(parents=True, exist_ok=True)
    pdir.mkdir(parents=True, exist_ok=True)
    try:                                         # the pairs the last run wrote: the only ones this run may delete
        earlier = [n for n, s in json.loads((vdir / "summary.json").read_text(encoding="utf-8"))["groups"].items()
                   if s.get("pairs")]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        earlier = []
    summary = {}
    for name, grp in sorted(groups.items()):
        V = np.stack(grp["rows"])
        ids = np.array(grp["ids"])
        marks = np.array(grp["marks"], dtype=np.float32)
        np.savez_compressed(vdir / f"{name}.npz", verts=V, ids=ids, marks=marks)
        n_pairs = 0
        cf = work / "corpus" / f"{name}.npz"
        if cf.is_file():
            c = np.load(cf)
            vindex = {str(i): j for j, i in enumerate(ids)}
            both = [(vindex[str(i)], k) for k, i in enumerate(c["ids"]) if str(i) in vindex]   # one per corpus head
            if both:
                vi, ci = map(list, zip(*both))
                np.savez_compressed(pdir / f"{name}.npz", vanilla=V[vi], overhaul=c["raw"][ci], ids=ids[vi],
                                    mods=c["mods"][ci], tris=c["tris"], marks=marks[vi])
                n_pairs = len(both)
        summary[name] = {"vanilla": len(V), "pairs": n_pairs}
        print(tr("{group}: {n} vanilla heads, {p} paired with a corpus head.").format(group=name, n=len(V), p=n_pairs))
    import os
    now = {os.path.normcase(n) for n, s in summary.items() if s["pairs"]}
    for name in earlier:                         # a group the corpus no longer has: its old pairs mustn't be fitted
        if os.path.normcase(name) not in now:
            (pdir / f"{name}.npz").unlink(missing_ok=True)
    for key, n in skipped.items():
        print(trn("Skipped {n} head: {reason}.", "Skipped {n} heads: {reason}.", n).format(
            n=n, reason=tr(SKIP_TEXT.get(key, key))))
    (vdir / "summary.json").write_text(json.dumps({"groups": summary, "skipped": dict(skipped)}, indent=1),
                                       encoding="utf-8")
