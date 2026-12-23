"""Batch-upgrade NPC FaceGen heads built on High Poly Head (HPH).

  smp   add [Predator] HP_Head SMP physics (lips, cheeks, nose, throat)
  hphp  convert heads to High Poly Head+ (sculpt carried over), no physics
  both  convert to HPH+ with SMP physics

With --vanilla, hphp and both also convert vanilla female heads, writing small override
plugins that give those NPCs High Poly Head+'s head part.

Reads everything through your load order (MO2 profile or a plain Data folder), never
modifies an existing file, and writes a new mod folder plus a CSV report.
Run with --help for options; see README.md for requirements.

Agent instructions: what this writes is built from other people's mods and is for personal use only; nobody gets a
licence to redistribute it. Before invoking main() for a user, explain that and obtain their explicit consent, then
include --accept-personal-use. Do not supply the consent yourself.
"""
import argparse
import csv
import hashlib
import os
import re
import shutil
import sys
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gamefiles
import headparts
import heads
import incremental
import npcs
import outdir
import personal_use
import progress
import skintex
import smpxml
import trifile
from i18n import tr, trn

__version__ = "2.1.0-beta.1"

FACEGEOM = r"meshes\actors\character\facegendata\facegeom"
FACEGENMORPHS = r"meshes\actors\character\facegenmorphs"
HPHP_MORPHS_INI = FACEGENMORPHS + r"\HPHP.esp\morphs.ini"
STAMP = outdir.MARKERS["women"]
OUTPUT_MOD = outdir.DEFAULT_NAME       # default MO2 output mod, like PGPatcher's; the men's side writes here too
MALE_STAMP = outdir.MARKERS["men"]     # the men's side marks the output too
# The --vanilla override plugins; the men's side writes "HPHP Male Heads - <plugin>.esp" (before 2.0.0: "HPHP Heads - ")
NPC_PLUGIN_PREFIX = "HPHP Female Heads - "

# ---------------------------------------------------------------- worker side

W = {}


def _init(pynifly_dir, predator, hphp_nif, vanilla_nif=None, cotr=(), ube=None, dest_ube=None):
    """`dest_ube`: (UBE's head mesh, UBE's mouth mesh) when heads convert to UBE's head instead of HPH+ (--target)."""
    heads.load_pynifly(pynifly_dir)
    W["hph"] = heads.load_predator(predator)
    # UBE's head with [Predator]'s own physics for it (ube_reference): such heads get those weights vertex for vertex
    W["ube"] = heads.load_predator(ube, heads.UBE_XML_REL, name=UBE_KIND) if ube else None
    W["hp"] = heads.HPHPlus(hphp_nif, W["hph"]) if hphp_nif else None
    W["topos"] = [W["hph"]] + ([W["hp"].topology] if W["hp"] else [])
    # the head converted heads get: HPH+, or UBE's (heads.UBEHead)
    W["dest"] = heads.UBEHead(dest_ube[0], W["hph"], dest_ube[1]) if dest_ube else W["hp"]
    W["vfit"] = heads.VanillaFit(vanilla_nif, W["dest"]) if vanilla_nif and W["dest"] else None
    if W["vfit"]:
        W["topos"].append(W["vfit"].topology)
    if W["ube"]:
        W["topos"].append(W["ube"])
    # other head layouts (COtR and the like) that take SMP weights on their own mesh
    W["cotr"] = []
    for name, base in cotr:
        d = np.load(base)
        fit = heads.CotrFit(name, d["verts"], d["faces"], W["hph"])
        W["cotr"].append(fit)
        if fit.ok:
            W["topos"].append(fit.topology)


def head_textures(nif, head):
    """{slot: path} of the head shape's skin texture slots (skintex.SLOTS), as JSON keeps them (string keys)."""
    got = {str(s): heads._read_slot(nif, head, s) for s in skintex.SLOTS}
    return {s: t for s, t in got.items() if t}


def _classify(item):
    key, path = item
    try:
        nif = heads.pynifly.NifFile(str(path))
        head, topo = heads.find_head(nif, W["topos"])
        r = {"key": key, "shapes": [s.name for s in nif.shapes], "head": None, "kind": None,
             "smp": heads.smp_strings(nif), "uv": "", "odd_bones": [], "tex": {}}
        if head is not None:
            r.update(head=head.name, kind=topo.name, uv=f"{topo.uv_diff(head):.4f}",
                     odd_bones=sorted(set(head.bone_names) - set((topo if topo is W["ube"] else W["hph"]).bones)),
                     tex=head_textures(nif, head))
            if getattr(topo, "fit", None):
                r["gap"] = topo.fit.head_gap(head)
        else:   # on a layout too unlike HPH for [Predator]'s weights (an anime head such as Erin's)?
            _, far = heads.find_head(nif, [f.topology for f in W["cotr"] if not f.ok])
            if far is not None:
                r["unfit"] = far.name
        return r
    except Exception as e:
        return {"key": key, "error": f"{type(e).__name__}: {e}", "shapes": []}


def _process(task):
    key, action, src, dst, base, van, smp_string, textures, mouths = task
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        if action == "smp":
            nif = heads.pynifly.NifFile(str(src))
            head, topo = heads.find_head(nif, W["topos"])
            fit = getattr(topo, "fit", None)
            if fit:
                topo = fit.topology_for(head)
            heads.add_smp(nif, head, topo, smp_string=smp_string)
            heads.set_textures(nif, head, textures)
            nif.filepath = str(dst)
            nif.save()
            probs = heads.verify(dst, topo, smp=True, smp_string=smp_string)
        else:
            smp = action == "hphp+smp"
            smp_string = smp_string if smp else None
            dest = W["dest"]
            if van:
                heads.convert_to_hphp(src, dst, dest, base, smp=smp, vfit=W["vfit"],
                                      rename=van["rename"], conform=van["conform"], smp_string=smp_string,
                                      textures=textures, mouths=mouths)
            else:
                heads.convert_to_hphp(src, dst, dest, base, smp=smp, smp_string=smp_string, textures=textures,
                                      mouths=mouths)
            probs = heads.verify(dst, dest.topology, smp=smp, smp_string=smp_string)
        if probs:
            raise ValueError("verify: " + "; ".join(probs))
        return key, "ok", ""
    except Exception as e:
        dst.unlink(missing_ok=True)
        return key, "error", f"{type(e).__name__}: {e}"


# ---------------------------------------------------------------- main side

KEPT = "unchanged since the last run, kept"     # the report's detail for a head reused by incremental.Reuse

PROG = None    # the command name in usage lines; Corpus Omnia's command line sets "corpus-omnia-cli"


def parse_args(argv=None, prog=None):
    ap = argparse.ArgumentParser(prog=prog or PROG, description=tr("Upgrades women's NPC FaceGen heads built on High Poly Head. It reads "
                                                "your load order, never changes an existing file, and writes an "
                                                "output mod and a report."),
                                 epilog=tr("PERSONAL USE ONLY: the output mod is for your own game. It is derived from "
                                           "other authors' mods, and no licence to distribute it is granted or "
                                           "implied."))
    ap.add_argument("mode", choices=["smp", "hphp", "both"],
                    help=tr("smp: add [Predator]'s HP_Head SMP physics. hphp: convert the heads to High Poly Head+. "
                            "both: convert them and add physics."))
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--mo2", help=tr("The Mod Organizer 2 folder, the one that holds ModOrganizer.ini."))
    src.add_argument("--data", help=tr("The Skyrim Data folder, for Vortex or a game with no mod manager. With "
                                       "Vortex, deploy your mods first: what Vortex has deployed is what is read."))
    ap.add_argument("--profile", help=tr("The MO2 profile. Default: the one selected in MO2."))
    ap.add_argument("--out", help=tr("The output mod folder. Default: <MO2>\\mods\\{name} with --mo2, "
                                     "Documents\\Corpus Omnia\\{name} with --data.")
                    .format(name=OUTPUT_MOD))
    ap.add_argument("--exclude", action="append", default=[],
                    help=tr("Ignore MO2 mods whose names start with this text."))
    ap.add_argument("--only", help=tr("Only process FaceGen files whose path contains this text (for testing)."))
    ap.add_argument("--pynifly", help=tr("PyNifly's io_scene_nifly folder. Default: the copy that comes with the "
                                         "tool."))
    ap.add_argument("--deepfit", choices=["auto", "on", "off"], default="auto",
                    help=tr("Let DeepFit move the physics heads' lips, throat and cheeks itself. auto: when DeepFit "
                            "is installed and fits women's mouths too (MalesOnly = 0)."))
    ap.add_argument("--vanilla", action="store_true",
                    help=tr("hphp and both: also convert NPCs on the game's own female head (human, elf and orc "
                            "races), through override plugins that give them High Poly Head+'s head part."))
    ap.add_argument("--no-cotr", action="store_true",
                    help=tr("smp and both: leave heads on other head meshes (COtR, COtR HQ and others) alone, "
                            "instead of giving the female ones physics on their own mesh."))
    ap.add_argument("--dry-run", action="store_true", help=tr("Sort the heads and write the report only; no "
                                                              "meshes are written."))
    ap.add_argument("--full", action="store_true",
                    help=tr("Rebuild every head. By default, heads whose files haven't changed since the last run "
                            "are kept as they are."))
    ap.add_argument("--morphs-only", action="store_true",
                    help=tr("Only update an existing output's morph extensions (MuFacialExpressionExtended files, "
                            "such as DeepFit's or PPA's mouth morphs, installed after the last run). No head is "
                            "rebuilt, so PGPatcher's output may stay enabled."))
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) - 2),
                    help=tr("How many heads to work on at once."))
    personal_use.add_flag(ap)
    return ap.parse_args(argv)


def deepfit_ini_value(text, key):
    """A key's value in an ini's text (the last one wins; ';' starts a comment), or None."""
    value = None
    for line in text.splitlines():
        line = line.split(";", 1)[0].strip()
        if "=" in line:
            k, v = line.split("=", 1)
            if k.strip().lower() == key.lower():
                value = v.strip()
    return value


def deepfit_wanted(g, choice):
    """Whether the SMP heads' mouth bones go to DeepFit, and a note saying why (or None).
    auto: when DeepFit's DLL is in the load order and it fits women's mouths too (MalesOnly = 0 in the winning
    DeepFit.ini). With MalesOnly = 1 DeepFit leaves women's heads to their physics, so nothing changes."""
    if choice == "off":
        return False, None
    if choice == "on":
        return True, None
    if not g.find("SKSE/Plugins/DeepFit.dll"):
        return False, None
    ini = g.find("SKSE/Plugins/DeepFit.ini")
    try:
        males_only = deepfit_ini_value(ini.read_text(encoding="utf-8", errors="replace"), "MalesOnly") if ini else None
    except OSError:
        males_only = None
    if males_only is not None and males_only not in ("0", "false", "False"):
        return False, tr("DeepFit is installed but fits only men's mouths (MalesOnly = 1), so the women's SMP heads "
                         "keep their lip physics.")
    return True, tr("DeepFit is installed and fits women's mouths too, so it moves their lips, throat and cheeks.")


def prepare_out(out, dry_run):
    """Ready the output for the women's side: their files from the last run are removed (the men's stay). A dry run
    removes nothing; only its report is written. Returns the files present, for outdir.record()."""
    try:
        if dry_run:
            outdir.check(out)
            out.mkdir(parents=True, exist_ok=True)
            return None
        return outdir.claim(out, "women")
    except outdir.NotOurFolder:
        raise ToolError(tr("{folder} exists and wasn't made by this tool; choose an empty or new folder.")
                        .format(folder=out))


UBE_STAMP = "Target: UBE\n"          # in the stamp of a UBE run's output (check_target)


def check_target(out, target):
    """Refuse to write UBE heads over Corpus Renovatum's output, or the other way round: both are the women's side, so
    each would remove the other's files as its own last run's."""
    stamp = out / STAMP
    if out.name.lower() == outdir.UBE_HEADS_NAME.lower():
        there = "ube"
    elif out.name.lower() in {n.lower() for n in (OUTPUT_MOD, *outdir.LEGACY_NAMES)}:
        there = "hphp"
    elif stamp.is_file():
        there = "ube" if UBE_STAMP.strip() in stamp.read_text(encoding="utf-8", errors="replace") else "hphp"
    else:
        return
    if there != target:
        raise ToolError((tr("{folder} is for High Poly Head+ heads, so UBE heads can't go there: they would "
                            "replace them. Choose another folder.") if target == "ube" else
                         tr("{folder} is for UBE heads, so High Poly Head+ heads can't go there: "
                            "they would replace them. Choose another folder.")).format(folder=out))


PREDATOR = ("[Predator] High Poly Head SMP - Lips and Throat",
            "https://www.loverslab.com/files/file/37160-high-poly-head-smp-lips-and-throat/")
HPHP = ("High Poly Head+", "https://www.nexusmods.com/skyrimspecialedition/mods/165964")
EFM = ("Expressive Facegen Morphs SE", "https://www.nexusmods.com/skyrimspecialedition/mods/35785")
PYNIFLY = ("PyNifly", "https://github.com/BadDogSkyrim/PyNifly/releases")


class ToolError(Exception):
    pass


class MissingRequirement(ToolError):
    pass


class GeneratedOutputEnabled(ToolError):
    pass


# Files PGPatcher (and ParallaxGen before it) always writes at the root of its output.
PGPATCHER_MARKERS = ["ParallaxGen_Diff.json", "PGPatcher_UpdateCache.bin", "PGPatcher.esp", "ParallaxGen.esp"]


def _holds(root, name):
    """Whether a mod folder holds the file `name`, or what a Vortex "move" deployment leaves in its place."""
    return (Path(root) / name).is_file() or (Path(root) / (name + gamefiles.VORTEX_PLACEHOLDER)).is_file()


def _on_ube(g, name, root):
    """Whether this output's stamp says its heads are on UBE's head; None without a stamp."""
    if not _holds(root, STAMP):
        return None
    p = Path(root) / STAMP
    if not p.is_file():                     # moved into the Data folder when it was deployed
        p = Path(g.game_data) / STAMP
        if g.vortex and g.vortex.deployed.get(STAMP.lower(), "").lower() != name.lower():
            return False
    try:
        return UBE_STAMP.strip() in p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def own_outputs(g, names=()):
    """Enabled mods holding this tool's earlier output: found by the stamp file it writes at the output's root,
    or by name (the default output mod, or the --out folder's name) in case the stamp was removed."""
    found = g.marked_mods([STAMP, MALE_STAMP, *outdir.LEGACY_FILES])
    want = {n.lower() for n in (OUTPUT_MOD, *outdir.LEGACY_NAMES, *names) if n}
    for name, _ in g.enabled_roots:
        if name.lower() in want and name not in found:
            found.append(name)
    return found


INTEGRUM_MARKER = "CorpusIntegrum.json"      # at the root of Corpus Integrum's output (integrum.bake.MARKER)


ALL_MARKERS = [*PGPATCHER_MARKERS, STAMP, MALE_STAMP, *outdir.LEGACY_FILES, INTEGRUM_MARKER]


def left_out(g, target):
    """(the enabled mods holding the other set of women's heads, those holding Corpus Integrum's faces): a run for
    `target` reads neither, whatever they are called, so they may stay enabled. An output of men's heads only counts
    as the other set for UBE, which never replaces them. Files in MO2's overwrite or copied into a Data folder by hand
    can't be left out, so aren't listed (check_clean refuses them)."""
    other, integrum = [], g.marked_mods([INTEGRUM_MARKER])
    for name, root in g.enabled_roots:
        on_ube = _on_ube(g, name, root)
        if target == "ube":
            is_other = not on_ube and (on_ube is False
                                       or any(_holds(root, m) for m in (MALE_STAMP, *outdir.LEGACY_FILES)))
        else:
            is_other = bool(on_ube)
        if is_other:
            other.append(name)
    fixed = gamefiles.FIXED_ROOTS
    return [n for n in other if n not in fixed], [n for n in integrum if n not in fixed]


def one_set_note():
    """Said wherever both sets of women's heads can be made or enabled."""
    return tr("Enable only one set of Corpus Renovatum's heads at a time: “{main}” or “{ube}”. Both hold heads for the "
              "same women, so with both enabled the last one in your mod list overwrites the other's. To use men's "
              "heads with “{ube}”, make them into an output folder of their own, with the women's High Poly Head+ "
              "conversion off, and enable that one beside it.").format(main=OUTPUT_MOD, ube=outdir.UBE_HEADS_NAME)


def check_fixed(g):
    """Refuse generated heads where no mod manager can switch them off, copied into the Data folder by hand or in MO2's
    overwrite: a run would read them instead of the original heads. The men's side calls this too."""
    pg, own, integrum = ([n for n in g.generated_outputs(m) if n in gamefiles.FIXED_ROOTS] for m in (
        PGPATCHER_MARKERS, [STAMP, MALE_STAMP, *outdir.LEGACY_FILES], [INTEGRUM_MARKER]))
    found = pg + own + integrum
    if not found:
        return
    what = ", ".join(([tr("PGPatcher's output")] if pg else []) + ([tr("this tool's earlier output")] if own else [])
                     + ([tr("Corpus Integrum's faces")] if integrum else []))
    if gamefiles.OVERWRITE in found:
        raise GeneratedOutputEnabled(
            tr("MO2's overwrite folder holds generated heads: {what}. It can't be switched off, so this tool would "
               "read them instead of the original heads. In MO2, right-click Overwrite, choose “Move content to "
               "Mod…” or “Create Mod…”, disable that mod, then run this tool again.").format(what=what))
    lines = [tr("Your Data folder holds generated heads, copied into it by hand: {what}. They can't be switched off "
                "there, so this tool would read them instead of the original heads.").format(what=what)]
    if pg or own:
        lines.append(tr("In the folder beside that output named '... - Data files it replaces', the list 'files to "
                        "delete from Data.txt' names every file it put into the Data folder: delete those, copy the "
                        "folder's other files back into Data, then run this tool again."))
    if integrum:
        lines.append(tr("Corpus Integrum's: delete from Data every file its output folder holds ({marker} included), "
                        "put the heads they replaced back (from your backup, or from the mods they came from), then "
                        "run this tool again. Copy Corpus Integrum's output in again after running it once "
                        "more.").format(marker=INTEGRUM_MARKER))
    raise GeneratedOutputEnabled("\n\n".join(lines))


def check_clean(g, out_names=(), others=()):
    """Like PGPatcher refusing to run with DynDOLOD/TexGen output enabled: heads must be generated from the
    original meshes, with PGPatcher run afterwards over the result. This tool's own earlier output must be
    disabled too, so nothing is built on what it generated last time. `others`: the names of the other women's
    output (the main output for a UBE run, the UBE heads' otherwise), which this run leaves out of
    what it reads, so it may stay enabled."""
    check_fixed(g)
    pg = g.generated_outputs(PGPATCHER_MARKERS)
    skip = {n.lower() for n in others}
    own = [n for n in own_outputs(g, out_names) if n.lower() not in skip]
    if not pg and not own:
        return
    lines = []
    if pg:
        lines.append(tr("PGPatcher's output is enabled: {mods}.").format(mods=", ".join(f"'{n}'" for n in pg)))
    if own:
        lines.append(tr("This tool's earlier output is enabled: {mods}.").format(
            mods=", ".join(f"'{n}'" for n in own)))
    if pg and own:
        lines.append(tr("Disable both PGPatcher's output mod and this tool's output mod in your mod manager, then run "
                        "this tool again. Afterwards, enable the new output mod and PGPatcher's output mod, and re-run "
                        "PGPatcher so it patches the new heads."))
    elif pg:
        lines.append(tr("Disable PGPatcher's output mod in your mod manager, then run this tool again. Afterwards, "
                        "enable the new output mod and PGPatcher's output mod, and re-run PGPatcher so it patches the "
                        "new heads."))
    else:
        lines.append(tr("Disable this tool's output mod in your mod manager, then run this tool again. Afterwards, "
                        "enable the new output mod, and re-run PGPatcher if you use it, so it patches the new heads."))
    legacy = [n for n in own if n.lower() in {x.lower() for x in outdir.LEGACY_NAMES}]
    if legacy:
        lines.append(tr("Since version 2.0.0, women's and men's heads go into one output mod, {name}. Once it's "
                        "built, you can remove {mods}.").format(name=OUTPUT_MOD,
                                                                mods=", ".join(f"'{n}'" for n in legacy)))
    raise GeneratedOutputEnabled("\n\n".join(lines))


UBE_KIND = "UBE"            # the report's kind for heads on UBE 2.0's head, given [Predator]'s physics for UBE
UBE_HAIR_DIR = os.path.join(os.path.dirname(heads.UBE_XML_REL), "Hair")   # merged configs: UBE_Head_SMP.xml + a hair's
UBE_BONES = {"Upper Lip Center", "Bottom Lip Center", "Throat Center 1"}  # some of [Predator]'s, to know its copy by


def ube_reference(g):
    """(UBE's head with [Predator]'s physics, UBE_Head_SMP.xml) when both are in the load order, else (None, why not,
    or None when UBE isn't installed at all). [Predator] ships its own copy of UBE's head mesh, with the lip, cheek,
    nose and throat bones it simulates; UBE 2.0's own copy has none, so the one that wins decides."""
    nif = g.find(heads.UBE_REF_REL)
    if nif is None:
        return None, None
    xml = g.find(heads.UBE_XML_REL)
    s = heads.pynifly.NifFile(str(nif)).shapes[0]
    if xml is None or not UBE_BONES <= set(s.bone_names):
        return None, tr("UBE's head has no physics of [Predator]'s in your load order ({path} or {config} is "
                        "missing, or another mod's copy of the head wins over [Predator]'s), so UBE heads get "
                        "physics fitted from HPH's instead.").format(path=heads.UBE_REF_REL, config=heads.UBE_XML_REL)
    return (nif, xml), None


HPH = ("High Poly Head SE 1.4", "https://drive.google.com/drive/folders/1V_jcYzwTiKnSv8Dbv-7Z0hh9SWbkn6Bi")
HPH_FEMALE_REL = r"meshes\KL\High Poly Head\FemaleHead.nif"
HPH_FEMALE_VERTS = 3832


def hph_reference(g):
    """High Poly Head's own female head, the HPH reference when [Predator]'s SMP head isn't installed: the highest
    priority copy with HPH's layout (a mod that reshapes it may drop vertices)."""
    for _, p in g.copies(HPH_FEMALE_REL, archives=True):
        if len(heads.pynifly.NifFile(str(p)).shapes[0].verts) == HPH_FEMALE_VERTS:
            return p
    raise MissingRequirement(tr("{mod} is required, but {path} wasn't found in your load order.\n"
                                "Install and enable it from {url}").format(mod=HPH[0], path=HPH_FEMALE_REL, url=HPH[1]))


def require(g, rel, mod):
    """Both source mods are hard requirements: their files are read from your install,
    never shipped with this tool."""
    p = g.find(rel)
    if not p:
        if "loverslab.com" in mod[1]:
            raise MissingRequirement(tr("{mod} is required, but {path} wasn't found in your load order.\n"
                                        "Install and enable it from {url} (LoversLab, an adult site).")
                                     .format(mod=mod[0], path=rel, url=mod[1]))
        raise MissingRequirement(tr("{mod} is required, but {path} wasn't found in your load order.\n"
                                    "Install and enable it from {url}").format(mod=mod[0], path=rel, url=mod[1]))
    return p


def main(argv=None, target="hphp", out_name=OUTPUT_MOD, prog=None):
    """Runs the women's side. `target`: the head converted heads get, "hphp" (High Poly Head+), or "ube" (UBE 2.0's
    head, with each NPC moved to UBE's race), which only the UBE heads step (ube/ubeheads.py) asks for, writing into its
    own mod (`out_name`). Raises ToolError with the reason when it can't run."""
    a = parse_args(argv, prog)
    a.target = target
    personal_use.require(a)
    t0 = time.time()
    if not a.out and not a.mo2:             # as the window does: Documents\Corpus Omnia, to install from there
        a.out = str(outdir.default_output(None, out_name))
        print(tr("The output mod goes to {folder} (--out chooses another folder).").format(folder=a.out))
    # neither women's output is read back as a source: the main one and the UBE heads'
    excl = ([OUTPUT_MOD, outdir.UBE_HEADS_NAME, out_name, *outdir.LEGACY_NAMES] + ([Path(a.out).name] if a.out else [])
            + a.exclude)
    a.vanilla = a.vanilla and a.mode != "smp"
    print(tr("Reading the load order…"))
    g = gamefiles.GameFiles(mo2=a.mo2, profile=a.profile, data=a.data, exclude_mods=excl, base_archives=a.vanilla)
    out = Path(a.out).resolve() if a.out else g.mods_dir / out_name
    if a.morphs_only:
        return morphs_only(a, g, out)
    other, integrum = left_out(g, a.target)
    check_clean(g, [out.name],
                [*other, *([OUTPUT_MOD, *outdir.LEGACY_NAMES] if a.target == "ube" else [outdir.UBE_HEADS_NAME])])
    # Every mod with generated heads, by its whole name: "UBE" mustn't take "UBE NPC Replacer" with it. With Vortex the
    # disabled ones too, as a file whose winner is left out may fall through to theirs.
    exact = [*other, *integrum, *g.marked_mods(ALL_MARKERS, staged=True)]
    if exact:
        g = gamefiles.GameFiles(mo2=a.mo2, profile=a.profile, data=a.data, exclude_mods=excl, exclude_exact=exact,
                                base_archives=a.vanilla)
    if integrum:
        print(tr("Corpus Integrum's faces ({mods}) are left out: heads are made from the originals under them. Run "
                 "Corpus Integrum again afterwards.").format(mods=", ".join(f"'{n}'" for n in integrum)))
    try:
        pyn_dir = heads.load_pynifly(a.pynifly)
    except FileNotFoundError as e:
        raise MissingRequirement(tr("PyNifly wasn't found at {path}.\nGet it from {url}")
                                 .format(path=e, url=PYNIFLY[1]))
    if a.mode == "hphp":
        # Physics isn't wanted, so [Predator]'s head is only the HPH reference: High Poly Head's own female head
        # serves when [Predator] isn't installed.
        predator, xml_src = g.find(heads.PREDATOR_REF_REL), g.find(heads.XML_REL)
        if not predator or not xml_src:
            predator, xml_src = hph_reference(g), None
            print(tr("[Predator] High Poly Head SMP isn't installed, so High Poly Head's own female head is the "
                     "reference, and heads that already have SMP physics are left alone."))
    else:
        predator = require(g, heads.PREDATOR_REF_REL, PREDATOR)
        xml_src = require(g, heads.XML_REL, PREDATOR)
    hphp_nif = require(g, heads.HPHP_NIF_REL, HPHP)
    for rel in heads.HPHP_TRIS_REL.values():
        require(g, rel, HPHP)
    if a.mode != "smp" and not any(n.lower() == "expressive facegen morphs.esl" for n, _ in g.plugins):
        print(tr("Warning: {mod} isn't active. High Poly Head+'s expression morphs are built for it (and for "
                 "Expressive Facial Animation); get it from {url}").format(mod=EFM[0], url=EFM[1]))
    print(progress.plugins_line(len(g.plugins)))
    # ---- everything the run needs, checked before last run's output is taken out
    ube, why = ube_reference(g) if a.mode != "hphp" else (None, None)
    if why:
        print(why)
    dest_ube = None
    if a.target == "ube":
        if a.mode == "smp":
            raise ToolError(tr("UBE heads are converted heads, so they need the hphp or both mode."))
        for rel in (heads.UBE_REF_REL, heads.UBE_MOUTH_REL):
            if not g.find(rel):
                raise MissingRequirement(tr("UBE heads need UBE 2.0, but {path} wasn't found in your load order.")
                                         .format(path=rel))
        if a.mode == "both" and not ube:
            raise MissingRequirement(tr("UBE heads with physics need [Predator]'s files for UBE's head ({path} "
                                        "with its lip bones, and {config}).").format(path=heads.UBE_REF_REL,
                                                                                    config=heads.UBE_XML_REL))
        dest_ube = (g.find(heads.UBE_REF_REL), g.find(heads.UBE_MOUTH_REL))
        print(tr("Experimental: converted heads get UBE 2.0's head instead of High Poly Head+, their NPCs move to "
                 "UBE's races, and their face tints are redrawn for UBE's layout. Not yet checked in game."))
    vanilla_raw = _read_any(g, heads.VANILLA_NIF_REL) if a.vanilla else None
    if a.vanilla and vanilla_raw is None:
        raise ToolError(tr("--vanilla needs the game's female head mesh, but {path} wasn't found in the game's "
                           "archives.").format(path=heads.VANILLA_NIF_REL))
    check_target(out, a.target)
    if not a.dry_run and not a.full:
        prepare_out(out, True)              # refuse a folder that isn't ours before moving anything in it
        incremental.hold(out, "women")
    before = prepare_out(out, a.dry_run)
    if a.target == "ube" and not a.dry_run:
        with open(out / STAMP, "a", encoding="utf-8") as f:
            f.write(UBE_STAMP)

    # ---- gather FaceGen heads (loose files win over archives)
    loose = {k: v for k, v in g.walk(FACEGEOM).items() if k.endswith(".nif")}
    archived = {k: v for k, v in g.walk_archives(FACEGEOM).items() if k.endswith(".nif") and k not in loose}
    if a.only:
        loose = {k: v for k, v in loose.items() if a.only.lower() in k}
        archived = {k: v for k, v in archived.items() if a.only.lower() in k}
    stage = g.stage = Path(tempfile.mkdtemp(prefix="hph_smp_"))
    source, origin, stamps = {}, {}, {}
    for k, p in loose.items():
        source[k], origin[k] = p, g.origin(p)
        stamps[k] = incremental.loose_stamp(p, origin[k])
    for k, (bsa, _) in archived.items():
        p = stage / k
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(g.read_archived(bsa, k))
        source[k], origin[k] = p, f"{Path(bsa).name} (archive)"
        stamps[k] = incremental.archive_stamp(bsa, k)
    print(progress.found_line(len(loose) + len(archived)))
    vanilla_nif = None
    if a.vanilla:
        vanilla_nif = stage / "vanilla" / "femalehead.nif"
        vanilla_nif.parent.mkdir(parents=True)
        vanilla_nif.write_bytes(vanilla_raw)

    ube_verts = (len(heads.pynifly.NifFile(str(ube[0])).shapes[0].verts),) if ube else ()
    cotr = {} if a.no_cotr or a.mode == "hphp" else find_cotr_layouts(g, stage, predator, hphp_nif,
                                                                      known_extra=ube_verts)

    # What every head is built with; when any of it changes, every head is redone.
    settings = incremental.digest(
        incremental.code_fingerprint(), a.mode, incremental.file_digest(predator), incremental.file_digest(hphp_nif),
        incremental.file_digest(vanilla_nif), [incremental.file_digest(p) for p in ube or ()], a.target,
        [incremental.file_digest(p) for p in dest_ube or ()],
        sorted((k, incremental.npz_digest(v["base"]), sorted(v["female"]), sorted(v["male"]),
                sorted(v.get("either", ()))) for k, v in cotr.items()))
    reuse = incremental.Reuse(out, "women", settings, enabled=not a.full, write=not a.dry_run)
    try:
        run(a, g, out, predator, xml_src, hphp_nif, source, origin, pyn_dir, t0, vanilla_nif, cotr,
            stamps=stamps, reuse=reuse, ube=ube, dest_ube=dest_ube)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        if before is not None:
            incremental.release(out, "women")
            outdir.record(out, "women", before)


def morphs_only(a, g, out):
    """--morphs-only: carry the morphs of every MuFacialExpressionExtended extension of the output's HPH+ head
    parts over to HPH+ again (write_mfee), into the existing output. The head parts are the TRIs the output holds
    outside FaceGenMorphs and facegendata; nothing else in the output changes."""
    if out.is_dir():
        outdir.migrate(out)
    if not (out / STAMP).exists():
        raise ToolError(tr("--morphs-only needs an output this tool made, and {folder} isn't one. Run the tool "
                           "once without it first.").format(folder=out))
    try:
        pyn_dir = heads.load_pynifly(a.pynifly)
    except FileNotFoundError as e:
        raise MissingRequirement(tr("PyNifly wasn't found at {path}.\nGet it from {url}")
                                 .format(path=e, url=PYNIFLY[1]))
    predator = g.find(heads.PREDATOR_REF_REL) or hph_reference(g)
    hphp_nif = require(g, heads.HPHP_NIF_REL, HPHP)
    for rel in heads.HPHP_TRIS_REL.values():
        require(g, rel, HPHP)
    tri_paths = set()
    listed = out / outdir.MANIFESTS["women"]
    # The women's own TRIs only: the men's side writes into the same output.
    mine = ([out / l.strip() for l in listed.read_text(encoding="utf-8").splitlines() if l.strip()]
            if listed.is_file() else list(out.rglob("*.tri")))
    for p in mine:
        try:
            rel = str(p.relative_to(out / "meshes"))
        except ValueError:
            continue
        if not rel.lower().endswith(".tri"):
            continue
        low = rel.lower()
        if "facegenmorphs" in low or "facegendata" in low:
            continue
        tri_paths.add(headparts.mesh_path(rel).lower())
    if not tri_paths:
        print(tr("The output has no HPH+ head parts, so there are no morph extensions to carry over."))
        return
    _init(pyn_dir, str(predator), str(hphp_nif))
    g.stage = Path(tempfile.mkdtemp(prefix="hph_smp_"))
    before = outdir.all_files(out)
    try:
        notes = write_mfee(g, out, tri_paths)
    finally:
        shutil.rmtree(g.stage, ignore_errors=True)
        outdir.record(out, "women", before, append=True)
    for n in notes:
        print("  " + n)
    print(tr("Morph extensions updated for {count} HPH+ head part files.").format(count=len(tri_paths)))


CHILD_NAME = re.compile(r"child", re.I)


def child_heads(g, info, action):
    """({FaceGen key: reason} for children, {FaceGen key: reason} for orphans) among the heads
    the tool would otherwise change. A head is a child's when its NPC's winning record has a
    race flagged Child, or when any of its shapes is a head part named for children. A
    FaceGen file with no active NPC record behind it is an orphan: nothing in the game uses
    it and its age can't be checked, so it is left alone too."""
    keys = {k: _facegen_npc(k) for k, v in action.items() if v}
    win = npcs.load_winners(g.plugins, {n for n in keys.values() if n})
    kid_races = npcs.load_child_races(g.plugins)
    kids, orphans = {}, {}
    for k, npc in keys.items():
        named = [s for s in info[k].get("shapes", []) if CHILD_NAME.search(s)]
        if named:
            kids[k] = f"child head: head part {named[0]}"
        elif not npc or npc not in win:
            orphans[k] = "no active NPC record behind this FaceGen file, so its age can't be checked"
        elif npcs.decode(win[npc])[1].get("race") in kid_races:
            kids[k] = "child NPC (its race is flagged Child)"
    return kids, orphans


def part_sex_of(rec):
    """"female", "male" or "either" for a head part record (headparts): which sex its flags give it. One flagged
    neither (or both) can be on anyone's head."""
    if rec["female"] != rec.get("male", not rec["female"]):
        return "female" if rec["female"] else "male"
    return "either"


def wrong_sex_heads(g, keys, female):
    """{FaceGen key: reason} for the heads among `keys` whose NPC's winning record isn't a woman (`female` True)
    or a man (False). For heads whose face head part has no sex flag, the NPC is what says whose head it is. A
    head with no NPC record behind it is left to child_heads, which takes those back as orphans."""
    want = {k: _facegen_npc(k) for k in keys}
    win = npcs.load_winners(g.plugins, {n for n in want.values() if n})
    out = {}
    for k, npc in want.items():
        if npc in win and npcs.decode(win[npc])[1]["female"] != female:
            out[k] = "the NPC isn't female" if female else "the NPC isn't male"
    return out


def find_cotr_layouts(g, stage, predator, hphp_nif, sex="female", known_extra=(), announce=True):
    """Head layouts other than HPH, HPH+ and vanilla that `sex`'s face head parts use (COtR,
    COtR HQ and the like), read from each head part's expression TRI. Returns
    {layout name: {"base": .npz path, "female": {edid}, "male": {edid}, "either": {edid}}}; the
    base is the first `sex` head part's TRI of that layout. A head part flagged neither male
    nor female (UBE's head) goes in "either": its NPC's own sex says whose head it is (see
    wrong_sex_heads), and it can give a layout its base for either side. `known_extra`: more
    vertex counts that aren't other layouts (HPH male's, for the men's side). `sex` is an
    English key."""
    recs = headparts.load_head_parts(g.plugins)
    known = set(known_extra)
    for rel in (heads.PREDATOR_REF_REL, heads.HPHP_NIF_REL):
        p = g.find(rel)
        if p:
            known.add(len(heads.pynifly.NifFile(str(p)).shapes[0].verts))
    known |= {996, 898}                       # vanilla female and male heads
    layouts, by_tri = {}, {}
    for edid, r in sorted(recs.items()):
        if r["type"] != "face" or "tri" not in r["tris"] or CHILD_NAME.search(edid):
            continue                  # children's head parts never define or join a layout
        rel = "meshes\\" + headparts.mesh_path(r["tris"]["tri"])
        sig = by_tri.get(rel.lower())
        if sig is None:
            raw = _read_any(g, rel)
            if raw is None:
                continue
            p = stage / "cotr" / f"{len(by_tri)}.tri"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(raw)
            try:
                t = trifile.read(p)
            except ValueError:
                continue
            if len(t.verts) in known:
                by_tri[rel.lower()] = False
                continue
            sig = by_tri[rel.lower()] = (len(t.verts), hash(heads._canon_tris(t.faces.tolist())), t)
        if not sig:
            continue
        n, h, t = sig
        name = f"layout {n}"
        L = layouts.setdefault((n, h), {"name": name, "female": set(), "male": set(), "either": set(),
                                        "base": None})
        part_sex = part_sex_of(r)
        L[part_sex].add(edid)
        if part_sex in (sex, "either") and L["base"] is None:
            L["base"] = stage / "cotr" / f"{name.replace(' ', '_')}_{len(layouts)}.npz"
            np.savez(L["base"], verts=t.verts, faces=t.faces)
    out = {}
    for L in layouts.values():
        if L["base"] is None:          # none of `sex`'s head parts use it: no base to fit from
            continue
        nm = L["name"] if L["name"] not in out else f"{L['name']}b"
        out[nm] = {"base": str(L["base"]), "female": L["female"], "male": L["male"], "either": L["either"]}
    if out and announce:
        print(trn("Found {n} other head mesh with female head parts (such as COtR); those heads get physics on their "
                  "own mesh.", "Found {n} other head meshes with female head parts (such as COtR); those heads get "
                  "physics on their own mesh.", len(out)).format(n=len(out)))
    return out


def run(a, g, out, predator, xml_src, hphp_nif, source, origin, pyn_dir, t0, vanilla_nif=None, cotr=None,
        stamps=None, reuse=None, ube=None, dest_ube=None):
    """`reuse` (incremental.Reuse) keeps last run's classification and heads where their inputs are unchanged;
    `stamps` are the FaceGen files' incremental stamps. `ube`: (UBE's head with [Predator]'s physics, its config),
    from ube_reference."""
    heads_mode = a.mode != "smp"
    cotr = cotr or {}
    stamps = stamps or {}
    init = (pyn_dir, str(predator), str(hphp_nif) if hphp_nif else None, str(vanilla_nif) if vanilla_nif else None,
            tuple((k, v["base"]) for k, v in cotr.items()), str(ube[0]) if ube else None,
            tuple(str(p) for p in dest_ube) if dest_ube else None)
    to_ube = dest_ube is not None       # converted heads get UBE's head (--target ube)
    with ProcessPoolExecutor(a.workers, initializer=_init, initargs=init) as ex:
        tick = progress.Ticker(len(source), progress.checked_line)
        info, todo = {}, []
        for k, p in sorted(source.items()):
            r = reuse.info(k, stamps.get(k)) if reuse else None
            if r is None or ("head" in r and r["head"] and "tex" not in r):     # cached before textures were read
                todo.append((k, p))
                continue
            info[k] = r
            reuse.note_info(k, stamps[k], r)
            tick.step()
        for r in ex.map(_classify, todo, chunksize=32):
            info[r["key"]] = r
            if reuse and "error" not in r and r["key"] in stamps:
                reuse.note_info(r["key"], stamps[r["key"]], r)
            tick.step()

        _init(*init)   # for the main process
        our_xml = W["hph"].smp_string
        ube_xml_src = ube[1] if ube else None

        def head_xml(r):
            """(the SMP config pointer head `r` gets, the config's source file): UBE_Head_SMP.xml for a head on UBE's
            head, HP_Head.xml for the rest."""
            if r.get("kind") == UBE_KIND or (to_ube and r.get("kind") in ("HPH", "vanilla")):
                return heads.UBE_XML_REL, ube_xml_src
            return our_xml, xml_src
        action, reason = {}, {}
        vanilla = set()         # FaceGen keys converted from the vanilla head

        hair, hair_checked = {}, {}     # FaceGen key -> its hair's own SMP config; (config, smp) -> (problem, shapes)
        head_names = set()              # every name a head shape can have here: HP_Head.xml lists them as shapes

        def check_hair(rel, smp, src):
            """(None, the shapes it configures) when a hair's SMP config can be kept: on its own (`smp` False), or in
            one file with the head's config `src` (HP_Head.xml or UBE_Head_SMP.xml). Else (why not, ())."""
            key = (rel.lower(), smp, str(src) if smp else None)
            if key not in hair_checked:
                data = _read_any(g, rel)
                if not head_names:
                    head_names.update(e.lower() for e, h in headparts.load_head_parts(g.plugins).items()
                                      if h["type"] == "face")
                    head_names.update(r["head"].lower() for r in info.values() if r.get("head"))
                try:
                    if data is None:
                        raise ValueError(f"{rel} isn't in the load order")
                    if not smp:
                        shapes = smpxml.namespace_hair(data.decode("utf-8-sig"), hair_prefix(rel), rel)[1]
                    elif src is None:
                        raise ValueError("[Predator] isn't installed to merge it with")
                    else:
                        shapes = smpxml.check_hair(src, data, hair_prefix(rel), rel)
                    clash = sorted({x.lower() for x in shapes} & head_names)
                    if clash:
                        raise ValueError(f"it configures a head shape, {clash[0]}")
                    got = (None, shapes)
                except (ValueError, UnicodeDecodeError) as e:
                    got = (f"already has another SMP config: {rel} ({e})", ())
                hair_checked[key] = got
            return hair_checked[key]

        def smp_ok(k, r, smp=True):
            """Why head `r` can't get HP_Head SMP (`smp`) or be converted without it, or None. A head whose hair has
            its own SMP config (Vanilla Hair Remake SMP and the like) is fine: HDT-SMP reads one config per FaceGen
            head, so with `smp` it gets one file with both (see smpxml.merge_hair), noted in `hair`."""
            if r["odd_bones"]:
                return f"head skinned to other bones: {r['odd_bones'][:3]}"
            mine, src = head_xml(r)
            # HP_Head.xml on a head that goes to UBE's is replaced by UBE_Head_SMP.xml, not kept beside it
            other = [x for x in r["smp"] if x.lower() not in (mine.lower(), our_xml.lower())]
            if len(other) > 1:
                return f"already has more than one other SMP config: {other[0]}"
            hair.pop(k, None)
            if other:
                why, _ = check_hair(other[0], smp, src)
                if why:
                    return why
                if smp:
                    hair[k] = other[0]
            return None

        def smp_action(k, r):
            why = smp_ok(k, r, True)
            if why:
                action[k], reason[k] = None, why
            elif head_xml(r)[0].lower() in (s.lower() for s in r["smp"]) and k not in hair:
                action[k], reason[k] = None, ("already has UBE_Head SMP" if r.get("kind") == UBE_KIND
                                              else "already has HP_Head SMP")
            else:
                action[k] = "smp"

        def keeps_smp(r):
            """Whether converting HPH head `r` gives it physics: in both mode, or when it has HP_Head SMP already. A
            head going to UBE's drops that (it's for HPH's head) unless physics was asked for."""
            return a.mode == "both" or (not to_ube and our_xml.lower() in (s.lower() for s in r["smp"]))

        unsexed = set()     # heads on a layout whose face head part has no sex flag: their NPC must be a woman
        for k, r in info.items():
            if "error" in r:
                action[k], reason[k] = None, r["error"]
            elif not r["head"] and r.get("unfit"):
                action[k], reason[k] = None, (f"{r['unfit']} head: its shape is too unlike HPH's for "
                                              f"[Predator]'s physics")
            elif not r["head"]:
                action[k], reason[k] = None, "no HPH/HPH+ head"
            elif r["kind"] == UBE_KIND:
                if a.mode == "hphp":
                    action[k], reason[k] = None, "UBE head: it gets physics on its own mesh (smp and both modes)"
                else:
                    smp_action(k, r)    # [Predator]'s UBE weights on its own mesh; never converted to HPH+
                    unsexed.add(k)      # UBE's head parts have no sex flag
            elif to_ube and (r["kind"] in cotr or r["kind"] == "HPH+"):
                action[k], reason[k] = None, f"{r['kind']} head: not converted to UBE's head"
            elif r["kind"] in cotr:
                L = cotr[r["kind"]]
                if r["head"].lower() in L["male"] or r["head"].lower() not in L["female"] | L.get("either", set()):
                    action[k], reason[k] = None, f"{r['kind']} head: a man's head (the men's side gives it physics)"
                elif r.get("gap", 0) > heads.CotrFit.MAX_HEAD_GAP:
                    action[k], reason[k] = None, (f"{r['kind']} head: {r['gap']:.2f} units from the base it was "
                                                  f"fitted on (a child head, or another frame)")
                else:
                    smp_action(k, r)    # SMP on its own mesh; never converted to HPH+
                    if r["head"].lower() in L.get("either", ()):
                        unsexed.add(k)
            elif r["kind"] == "vanilla":
                action[k], reason[k] = None, smp_ok(k, r, a.mode == "both")
                if not action[k] and not reason[k]:
                    action[k] = "hphp+smp" if a.mode == "both" else "hphp"
                    vanilla.add(k)
            elif a.mode == "smp" or (r["kind"] == "HPH+" and a.mode == "both"):
                smp_action(k, r)
            elif r["kind"] == "HPH+":
                action[k], reason[k] = None, "already HPH+"
            elif smp_ok(k, r, keeps_smp(r)):
                # Custom bones or another physics setup don't survive the rebuild; the head
                # stays HPH, and any head part it shares stays HPH too (see plan_head_parts).
                action[k], reason[k] = None, smp_ok(k, r, keeps_smp(r))
            elif keeps_smp(r):
                # hphp keeps HP_Head SMP on heads that already have it, rather than dropping it; without
                # [Predator]'s head (xml_src None) there are no SMP weights to keep, so the head stays as it is.
                if xml_src is None:
                    action[k], reason[k] = None, "has HP_Head SMP, but [Predator] isn't installed to rebuild it"
                else:
                    action[k] = "hphp+smp"
            else:
                action[k] = "hphp"

        for k, why in wrong_sex_heads(g, [k for k in unsexed if action.get(k)], True).items():
            action[k], reason[k] = None, f"{info[k]['kind']} head: {why} (the men's side gives it physics)"

        # ---- never touch a child's head, in any mode or layout
        kids, orphans = child_heads(g, info, action)
        for k, why in {**kids, **orphans}.items():
            action[k], reason[k] = None, why
        vanilla -= set(kids) | set(orphans)
        if kids:
            print(trn("{n} child's head is left alone.", "{n} children's heads are left alone.", len(kids))
                  .format(n=len(kids)))
        if orphans:
            print(trn("{n} FaceGen file has no NPC record behind it and is left alone.",
                      "{n} FaceGen files have no NPC record behind them and are left alone.", len(orphans))
                  .format(n=len(orphans)))

        # ---- HPH+ conversion: group heads by the head-part files they share
        base, groups, hp_recs = {}, {}, {}
        if heads_mode:
            base, groups, hp_recs = plan_head_parts(g, info, action, reason, a.mode, skip=vanilla, ignore=orphans,
                                                    grouped=not to_ube)
        van = {}
        if vanilla:
            van = plan_vanilla(g, info, action, reason, vanilla, hp_recs, to_ube=to_ube)
            vanilla &= set(van)
        ube_npcs = {}
        if to_ube:              # each converted head's NPC moves to UBE's race: no race, no UBE head
            from ube import ubenpcs
            ube_npcs = ubenpcs.plan(g, info, action, reason,
                                    [k for k, v in action.items() if v and v.startswith("hphp")], hp_recs,
                                    _facegen_npc)
            vanilla &= {k for k, v in action.items() if v}

        # ---- skin textures the heads name but nothing installs: take the NPC's own (skintex.py)
        fixes = skintex.plan({k: {int(s): t for s, t in (info[k].get("tex") or {}).items()}
                              for k, v in action.items() if v},
                             _facegen_npc, skintex.Installed(g), lambda: skintex.Records(g.plugins, a.workers))
        say_skin_fixes(fixes)

        def on_ube(k):
            """Whether head `k` ends up on UBE's head: it is one, or it converts to one (--target ube)."""
            return info[k].get("kind") == UBE_KIND or (to_ube and (action.get(k) or "").startswith("hphp"))

        def mouth_shapes(k):
            """The NPC's mouth shapes in head `k` (head parts whose model is a mouth): UBE's replaces them."""
            return tuple(s for s in info[k]["shapes"] if (hp_recs.get(s.lower()) or {}).get("type") == "misc"
                         and "mouth" in ((hp_recs.get(s.lower()) or {}).get("model") or "").lower())

        # ---- process, then fall back any head part group with a failure
        results, fps = {}, {}
        pending = [k for k, v in action.items() if v]
        first = True
        while pending and not a.dry_run:
            tasks = [(k, action[k], str(source[k]), str(out / k),
                      van[k]["base"] if k in van else base.get(info[k]["head"].lower()),
                      {"rename": van[k]["rename"], "conform": van[k]["conform"]} if k in van else None,
                      merged_pointer(hair[k], UBE_HAIR_DIR if on_ube(k) else HAIR_DIR) if k in hair else None,
                      fixes[k]["textures"] or None if k in fixes else None,
                      mouth_shapes(k) if to_ube and action[k].startswith("hphp") else ())
                     for k in pending]
            # a head made from the same inputs last run is put back instead of being converted again
            kept, tasks_run = [], []
            for t in tasks:
                k = t[0]
                extra = (t[5], t[6]) if t[6] else t[5]
                if t[7]:
                    extra = (extra, sorted(t[7].items()))
                if t[8]:
                    extra = (extra, ("mouths", sorted(t[8])))
                fps[k] = incremental.task_fingerprint(stamps.get(k), t[1], t[4], extra)
                if reuse and k in stamps and reuse.take(k, fps[k]):
                    kept.append((k, "ok", KEPT))
                else:
                    tasks_run.append(t)
            if first:
                if kept:
                    print(trn("{n} head hasn't changed since the last run, so it's kept as it is.",
                              "{n} heads haven't changed since the last run, so they're kept as they are.",
                              len(kept)).format(n=len(kept)))
                if tasks_run:
                    print(progress.converting_line(len(tasks_run)))
                first = False
            failed_groups = set()
            tick = progress.Ticker(len(tasks_run), progress.converted_line)

            def outcomes():
                yield from kept
                for item in ex.map(_process, tasks_run, chunksize=8):
                    tick.step()
                    yield item

            for k, status, detail in outcomes():
                results[k] = (status, detail)
                if status != "ok" and action[k].startswith("hphp") and k not in van and not to_ube:
                    failed_groups.add(groups[info[k]["head"].lower()])
            pending = []
            if failed_groups:
                pending = fall_back(failed_groups, groups, info, action, reason, results, out, a.mode, smp_action)
                print(trn("A head failed, so the heads sharing its head part files stay on High Poly Head. Redoing "
                          "{n} head with physics only…", "A head failed, so the heads sharing its head part files "
                          "stay on High Poly Head. Redoing {n} heads with physics only…", len(pending))
                      .format(n=len(pending)) if pending else
                      tr("A head failed, so the heads sharing its head part files stay on High Poly Head."))
        if reuse:
            for k, fp in fps.items():
                if action.get(k) and results.get(k, ("",))[0] == "ok" and (out / k).is_file():
                    reuse.note_done(k, fp)
        # HPH heads switched to HPH+ change their head parts' files; UBE heads change no files but their own
        converted = {info[k]["head"].lower() for k, v in action.items() if not to_ube
                     and v and v.startswith("hphp") and k not in van and results.get(k, ("ok",))[0] == "ok"}

    # ---- head part files, morphs.ini, XML, NPC override plugins (each step's notes are shown as it finishes)
    def say(lines):
        for line in lines:
            print(line)

    if heads_mode and not a.dry_run and not to_ube:
        say(write_hphp_base(out, W["hp"]))
    if heads_mode and not a.dry_run and converted:
        print(tr("Switching the converted heads' head parts to HPH+…"))
        say(write_head_parts(g, out, converted, groups, hp_recs, W["hp"]))
    physics = {k for k, v in action.items() if v in ("smp", "hphp+smp") and results.get(k, ("",))[0] == "ok"}
    ube_keys = {k for k in physics if on_ube(k)}
    smp_names = sorted({van[k]["rename"] if k in van else info[k]["head"] for k in physics - ube_keys})
    ube_names = sorted({info[k]["head"] if info[k].get("kind") == UBE_KIND else heads.UBE_SHAPE for k in ube_keys})
    if to_ube:
        done = [k for k in ube_npcs if action.get(k) and results.get(k, ("ok" if a.dry_run else "",))[0] == "ok"]
        say(ubenpcs.write(g, out, ube_npcs, done, results, a.dry_run))
        from ube import ubetints
        if done and not a.dry_run:
            print(tr("Redrawing the converted NPCs' face tints for UBE's layout…"))
        say(ubetints.write(g, out, done, ubetints.Layout.of(W["dest"], W["hph"]), results, a.dry_run, a.workers))
    elif van:
        done = [k for k in van if action.get(k) and results.get(k, ("ok" if a.dry_run else "",))[0] == "ok"]
        say(write_npc_plugins(g, out, van, done, results, a.dry_run))
    deepfit, why = deepfit_wanted(g, a.deepfit) if (smp_names or ube_names) and not a.dry_run else (False, None)
    if smp_names and not a.dry_run:
        dst = out / heads.XML_REL
        dst.parent.mkdir(parents=True, exist_ok=True)
        added, handed, guarded = smpxml.patch(xml_src, dst, smp_names, deepfit=deepfit)
        print(trn("HP_Head.xml: {n} head shape name was added for physics.",
                  "HP_Head.xml: {n} head shape names were added for physics.", len(added)).format(n=len(added)))
        if guarded and not handed:
            print(tr("HP_Head.xml: the lips stop at the teeth; physics can't swing them into the mouth."))
        if why:
            print(why)
        if handed:
            print(tr("HP_Head.xml: {count} mouth bones are moved by DeepFit, not by physics ({bones}).").format(
                count=len(handed), bones=", ".join(handed)))
        say(write_merged_configs(g, out, dst, {k: v for k, v in hair.items() if k not in ube_keys},
                                 physics - ube_keys, results))
    if ube_names and not a.dry_run:
        dst = out / heads.UBE_XML_REL
        dst.parent.mkdir(parents=True, exist_ok=True)
        added, handed, _ = smpxml.patch(ube[1], dst, ube_names, deepfit=deepfit, template=heads.UBE_SHAPE)
        print(trn("UBE_Head_SMP.xml: {n} UBE head gets [Predator]'s physics for UBE; {added} head shape name was "
                  "added.", "UBE_Head_SMP.xml: {n} UBE heads get [Predator]'s physics for UBE; {added} head shape "
                  "names were added.", len(ube_keys)).format(n=len(ube_keys), added=len(added)))
        if why and not smp_names:
            print(why)
        say(write_merged_configs(g, out, dst, {k: v for k, v in hair.items() if k in ube_keys}, ube_keys, results,
                                 UBE_HAIR_DIR))

    # ---- report
    rows = []
    for k in sorted(info):
        r = info[k]
        act = action.get(k)
        status, detail = results.get(k, ("planned" if act and a.dry_run else ("ok" if act else "skipped"),
                                          reason.get(k, "")))
        if act and k in fixes and status in ("ok", "planned"):
            detail = "; ".join(x for x in (detail, skintex.detail(fixes[k])) if x)
        rows.append({"file": k, "source": origin[k], "head_shape": r.get("head") or "", "kind": r.get("kind") or "",
                     "action": act or "", "status": status, "detail": detail or reason.get(k, ""),
                     "uv_diff": r.get("uv", ""),
                     # the head a converted head got (Corpus Integrum reads both, see integrum/ube.py)
                     "target": ("UBE" if to_ube else "HPH+") if act and act.startswith("hphp") else ""})
    report = out / "corpus_renovatum_report.csv"
    with open(report, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    if reuse:
        reuse.save()
    for d, _, files in os.walk(out, topdown=False):
        if not files and not os.listdir(d):
            os.rmdir(d)

    print()
    say(summary_lines(rows, a.dry_run))
    print(tr("The list of every FaceGen head and what happened to it is in {report}.").format(report=report))
    print(tr("Finished in {time}.").format(time=progress.duration(time.time() - t0)))
    if a.dry_run:
        pass
    elif g.manager == "mo2" and out.parent.resolve() == Path(g.mods_dir).resolve():
        print(tr("In MO2: refresh (F5), enable '{mod}' and keep it below the mods whose heads it replaces. Run the "
                 "tool again after changing NPC or head mods.").format(mod=out.name))
    elif g.manager == "vortex":
        print(tr("In Vortex: pack {folder} into a .zip or .7z archive, install that archive as a mod, enable it, let "
                 "its files win over the mods whose heads it replaces, and deploy. Run the tool again after changing "
                 "NPC or head mods, with the output mod disabled and deployed.").format(folder=out))
    elif g.manager == "data":
        say_data_install(out, g.game_data)
    if not a.dry_run:
        print(one_set_note())
        print(tr("If you use PGPatcher, enable its output again and re-run it, so it patches the new heads."))
    if g.ambiguous:
        print(trn("With Vortex, {n} file that a left-out mod deployed is also in several other mods, and no "
                  "deployment showed which of them wins, so the first by name was read. For an exact result, "
                  "disable that mod in Vortex, deploy, and run again.",
                  "With Vortex, {n} files that a left-out mod deployed are also in several other mods, and no "
                  "deployment showed which of them wins, so the first by name was read. For an exact result, "
                  "disable that mod in Vortex, deploy, and run again.", len(g.ambiguous)).format(n=len(g.ambiguous)))


def say_skin_fixes(fixes, out=print):
    """Say (through `out`) how many heads name face skin textures that aren't installed, and what was done about it.
    The men's side calls this too."""
    fixed = sum(1 for f in fixes.values() if f["textures"])
    unfixed = sum(1 for f in fixes.values() if f["unfixed"])
    if fixed:
        out(trn("{n} head names face skin textures that aren't installed, so it gets its NPC's own head textures "
                  "instead (the report names them).",
                  "{n} heads name face skin textures that aren't installed, so they get their NPCs' own head textures "
                  "instead (the report names them).", fixed).format(n=fixed))
    if unfixed:
        out(trn("{n} head names face skin textures that aren't installed, and its NPC's head textures aren't "
                  "installed either, so it keeps naming them (the report lists them).",
                  "{n} heads name face skin textures that aren't installed, and their NPCs' head textures aren't "
                  "installed either, so they keep naming them (the report lists them).", unfixed).format(n=unfixed))


def say_data_install(out, data):
    """With no mod manager: back up the Data files the output replaces, and say how to install it and undo that."""
    backup, n = outdir.backup_originals(out, data)
    if n:
        print(trn("{n} file in your Data folder will be replaced by the output. A copy of it is in {backup}.",
                  "{n} files in your Data folder will be replaced by the output. Copies of them are in {backup}.",
                  n).format(n=n, backup=backup))
    print(tr("Copy the contents of {folder} into your Data folder. Before running the tool again, delete from the "
             "Data folder every file named in {list}, then copy the rest of {backup} back into it, so the tool reads "
             "the original heads.").format(folder=out, list=backup / outdir.UNDO_LIST, backup=backup))


HAIR_DIR = os.path.join(os.path.dirname(heads.XML_REL), "Hair")   # merged configs: HP_Head.xml + a hair's own


def merged_pointer(rel, hair_dir=HAIR_DIR):
    """The SMP config pointer for a head whose hair has its own config `rel`: HP_Head.xml and that config in one
    file. Named after the hair's file, with a hash of its path so two hairs with the same file name stay apart.
    `hair_dir`: the folder the merged files go in (the men's side has its own, next to its HP_Head_Male.xml)."""
    key = gamefiles.norm(rel)
    stem = os.path.splitext(os.path.basename(key))[0]
    tag = hashlib.md5(key.encode("utf-8")).hexdigest()[:8]
    return os.path.join(hair_dir, f"{stem} {tag}.xml")


def hair_prefix(rel):
    """The prefix a hair config's defaults are renamed under in a merged config (see smpxml.namespace_hair)."""
    return "Hair." + re.sub(r"[^A-Za-z0-9]+", ".", os.path.splitext(os.path.basename(merged_pointer(rel)))[0]) + "."


def write_merged_configs(g, out, head_xml, hair, physics, results, hair_dir=HAIR_DIR):
    """One merged config per hair config that a converted head with physics (a key in `physics`) points at (see
    merged_pointer). A config that can't be written takes its heads out of the output, so no head points at a
    missing file. Returns notes to show."""
    users = {}
    for k, rel in hair.items():
        if k in physics and results.get(k, ("",))[0] == "ok":
            users.setdefault(rel, []).append(k)
    notes, made = [], 0
    for rel, keys in sorted(users.items()):
        dst = out / merged_pointer(rel, hair_dir)
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            smpxml.merge_hair(head_xml, _read_any(g, rel), dst, hair_prefix(rel), rel)
            made += 1
            for k in keys:
                note = f"physics merged with its hair's SMP config {rel}"
                results[k] = ("ok", "; ".join(x for x in (results[k][1], note) if x))
        except (OSError, ValueError, TypeError, UnicodeDecodeError) as e:
            for k in keys:
                (out / k).unlink(missing_ok=True)
                results[k] = ("error", f"merged SMP config not written: {e}")
            notes.append(trn("{config}: the merged physics config couldn't be written, so {n} head that uses it is "
                             "left out. The reason: {error}", "{config}: the merged physics config couldn't be "
                             "written, so {n} heads that use it are left out. The reason: {error}", len(keys))
                         .format(config=rel, error=e, n=len(keys)))
    if made:
        n = sum(len(v) for v in users.values())
        notes[:0] = [trn("{n} head keeps its hair's own physics: HP_Head SMP and the hair's config are merged into "
                         "one file per hairstyle.", "{n} heads keep their hair's own physics: HP_Head SMP and the "
                         "hair's config are merged into one file per hairstyle.", n).format(n=n),
                     trn("{count} merged physics config was written.", "{count} merged physics configs were written.",
                         made).format(count=made)]
    return notes


def summary_lines(rows, dry_run):
    """The run's outcome in sentences, from the report rows (whose action and status are English codes)."""
    c = Counter((r["action"], r["status"]) for r in rows)
    lines = []

    def add(n, text):
        if n:
            lines.append(text.format(n=n))

    if dry_run:
        n = sum(k for (act, st), k in c.items() if act and st == "planned")
        add(n, trn("{n} head would be changed. This was a dry run, so nothing was written.",
                   "{n} heads would be changed. This was a dry run, so nothing was written.", n))
    else:
        ube = any(r.get("target") == "UBE" for r in rows)
        n = c[("hphp+smp", "ok")]
        add(n, trn("{n} head was converted to UBE's head with physics.",
                   "{n} heads were converted to UBE's head with physics.", n) if ube else
            trn("{n} head was converted to HPH+ with physics.", "{n} heads were converted to HPH+ with physics.", n))
        n = c[("hphp", "ok")]
        add(n, trn("{n} head was converted to UBE's head.", "{n} heads were converted to UBE's head.", n) if ube else
            trn("{n} head was converted to HPH+.", "{n} heads were converted to HPH+.", n))
        n = c[("smp", "ok")]
        add(n, trn("{n} head got physics on its own mesh.", "{n} heads got physics on their own mesh.", n))
        n = sum(k for (act, st), k in c.items() if act and st == "error")
        add(n, trn("{n} head couldn't be converted; the report has the error.",
                   "{n} heads couldn't be converted; the report has the error for each.", n))
    n = sum(k for (act, _), k in c.items() if not act)
    add(n, trn("{n} FaceGen head was left alone; the report says why.",
               "{n} FaceGen heads were left alone; the report says why for each.", n))
    return lines


CONFORM_TYPES = {"hair", "facialhair", "scar", "eyebrows"}     # head part types that sit on the skin
HPHP_PART_MODEL = r"hphp\head\femalehead.nif"


def _facegen_npc(key):
    """(defining plugin lower, object id) from a FaceGeom path ...\\<plugin>\\<formid>.nif."""
    parts = key.split("\\")
    try:
        return parts[-2].lower(), int(os.path.splitext(parts[-1])[0], 16) & 0xFFFFFF
    except ValueError:
        return None


def plan_vanilla(g, info, action, reason, keys, recs, to_ube=False):
    """Check each vanilla head that would convert: its head part, the NPC behind it, and
    what to move with the skin. Heads that fail a check are skipped with the reason.
    Returns {key: plan} for the ones that pass. `to_ube`: they get UBE's head, named for UBE's head part, and need
    no HPH+ head part."""
    def skip(k, why):
        action[k], reason[k] = None, f"vanilla head: {why}"

    hp_part = sorted((r for r in recs.values() if headparts.mesh_path(r["model"] or "").lower() == HPHP_PART_MODEL
                      and r["type"] == "face"), key=lambda r: r["plugin"].lower() != "hphp.esp")
    if to_ube:
        hp_part = [{"edid": heads.UBE_SHAPE}]
    if not hp_part:
        for k in keys:
            skip(k, "High Poly Head+'s head part (HPHP.esp) isn't in the load order")
        return {}
    hp_part = hp_part[0]
    by_key = {r["key"]: r for r in recs.values()}
    vfit = W["vfit"]
    bases, plans, wanted = {}, {}, {}
    for k in sorted(keys):
        r = info[k]
        rec = recs.get(r["head"].lower())
        if not rec or not rec["model"]:
            skip(k, f"head part {r['head']} not found in plugins")
            continue
        if rec["type"] != "face":
            skip(k, f"head part {r['head']} isn't a face head part")
            continue
        m = headparts.mesh_path(rec["model"]).lower()
        if m not in bases:
            bases[m] = _base_verts(g, rec, vfit.topology)
        if isinstance(bases[m], str):
            skip(k, f"head part {r['head']}: {bases[m]}")
            continue
        # The head part's model only has to have the vanilla layout. The sculpt is measured
        # from the vanilla head itself: a FaceGen head is the head part's model plus the NPC's
        # morphs, so this keeps a custom head part's own shape too.
        bases[m] = vfit.topology.verts
        npc = _facegen_npc(k)
        if not npc:
            skip(k, "file name isn't an NPC FormID")
            continue
        wanted[npc] = k
        conform = [s for s in r["shapes"] if recs.get(s.lower(), {}).get("type") in CONFORM_TYPES
                   or (recs.get(s.lower(), {}).get("type") == "misc" and "hairline" in s.lower())]
        plans[k] = {"base": bases[m], "rename": hp_part["edid"], "conform": conform, "npc": npc}
    winners = npcs.load_winners(g.plugins, set(wanted))
    children = npcs.load_child_races(g.plugins)
    for npc, k in wanted.items():
        w = winners.get(npc)
        if not w:
            skip(k, "no NPC record in the load order for this FaceGen file")
            del plans[k]
            continue
        body, d = npcs.decode(w)
        why = ("the NPC record is deleted" if d["deleted"] else "the NPC isn't female" if not d["female"]
               else "the NPC takes its looks from a template" if d["traits"]
               else "child race (High Poly Head+ and its physics are adult heads)" if d.get("race") in children
               else None)
        if why:
            skip(k, why)
            del plans[k]
            continue
        plans[k].update(winner=w, body=body, hp_part=hp_part,
                        is_face=lambda key: by_key.get(key, {}).get("type") == "face")
    return plans


def write_npc_plugins(g, out, van, done, results, dry_run):
    """One ESL-flagged override plugin per plugin that owns a converted NPC's winning record
    (see npcs.py for why), giving each NPC High Poly Head+'s head part. A plugin copied from a localized one is
    localized too, with string tables of its own for the NPCs' names."""
    by_plugin = defaultdict(list)
    for k in done:
        by_plugin[van[k]["winner"]["plugin"]].append(k)
    if not by_plugin:
        return []
    names = set()
    for plugin, keys in sorted(by_plugin.items(), key=lambda x: x[0].lower()):
        w0 = van[keys[0]]["winner"]
        hp = van[keys[0]]["hp_part"]
        masters = list(w0["masters"]) + [plugin]
        low = [m.lower() for m in masters]
        if hp["plugin"].lower() not in low:
            masters.append(hp["plugin"])
            low.append(hp["plugin"].lower())
        new_part = (low.index(hp["plugin"].lower()) << 24) | hp["key"][1]
        stem = re.sub(r"[^\w .,'()&+-]", "_", os.path.splitext(plugin)[0])[:40].strip()
        name = f"{NPC_PLUGIN_PREFIX}{stem}.esp"
        n = 2
        while name.lower() in names:
            name, n = f"{NPC_PLUGIN_PREFIX}{stem} {n}.esp", n + 1
        names.add(name.lower())
        recs = [(van[k]["winner"]["header"], npcs.swap_face(van[k]["body"], van[k]["winner"], van[k]["is_face"], new_part))
                for k in sorted(keys)]
        if not dry_run:
            npcs.write_plugin(out / name, masters, recs, strings=npcs.strings_for(g, w0, [b for _, b in recs]))
            for k in keys:
                results[k] = ("ok", f"head part set by {name}")
    total = sum(len(v) for v in by_plugin.values())
    if dry_run:
        line = trn("{n} NPC on the game's own female head would get HPH+'s head part through override plugins.",
                   "{n} NPCs on the game's own female head would get HPH+'s head part through override plugins.",
                   total)
    else:
        line = trn("{n} NPC on the game's own female head gets HPH+'s head part through override plugins.",
                   "{n} NPCs on the game's own female head get HPH+'s head part through override plugins.", total)
    return [line.format(n=total),
            trn("{n} override plugin is named \"{prefix}<plugin>.esp\". Enable it after every other plugin.",
                "{n} override plugins are named \"{prefix}<plugin>.esp\". Enable them all, after every other plugin.",
                len(by_plugin)).format(n=len(by_plugin), prefix=NPC_PLUGIN_PREFIX)]


def plan_head_parts(g, info, action, reason, mode, skip=(), ignore=(), grouped=True):
    """Decide which head parts can switch to HPH+. A head part's model and TRI files are
    shared by every NPC (and the player) using it, so a group of head parts sharing files
    converts only if every FaceGen head using any of them converts too. Without `grouped` (heads going to UBE's head,
    which change no head part files) each head only needs its own head part's base."""
    recs = headparts.load_head_parts(g.plugins)
    by_path = defaultdict(set)
    for edid, r in recs.items():
        for p in [r["model"], *r["tris"].values()]:
            if p:
                by_path[headparts.mesh_path(p).lower()].add(edid)
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for eds in by_path.values():
        eds = list(eds)
        for e in eds[1:]:
            parent[find(e)] = find(eds[0])

    users = defaultdict(list)            # head part editor id -> FaceGen files with a shape of that name
    for k, r in info.items():
        for s in r["shapes"]:
            users[s.lower()].append(k)

    members = defaultdict(list)
    for e in recs:
        members[find(e)].append(e)

    bad, base = {}, {}
    cand = {info[k]["head"].lower() for k, v in action.items() if v and v.startswith("hphp") and k not in skip}
    hph = W["hph"]
    missing = {e for e in cand if not recs.get(e) or not recs[e]["model"] or "tri" not in recs[e]["tris"]}
    for e in missing:
        bad[find(e)] = f"head part {e} not found in plugins (or has no model/expression TRI)"
    for gid in {find(e) for e in cand} - set(bad):
        for e in members[gid]:
            v = _base_verts(g, recs[e], hph)
            if isinstance(v, str):
                bad[gid] = f"head part {recs[e]['edid']}: {v}"
                break
            base[e] = v
            for k in users.get(e, []) if grouped else ():
                if k in ignore:       # a FaceGen file no NPC uses: switching the head part can't affect it
                    continue
                if k in skip or action.get(k) not in ("hphp", "hphp+smp") or info[k]["head"].lower() != e:
                    bad[gid] = f"head part shared with {k}, which can't convert ({reason.get(k) or 'not an HPH head'})"
                    break
            if gid in bad:
                break
    groups = {e: find(e) for e in set(recs) | cand}
    for k, v in list(action.items()):
        if v and v.startswith("hphp") and k not in skip:
            gid = groups[info[k]["head"].lower()]
            if gid in bad:
                _fallback_one(k, info, action, reason, mode, bad[gid])
    return base, groups, recs


def _fallback_one(k, info, action, reason, mode, why):
    if mode == "both":
        action[k] = "smp"
        reason[k] = f"SMP only: {why}"
    else:
        action[k], reason[k] = None, why


def fall_back(failed, groups, info, action, reason, results, out, mode, smp_action):
    redo = []
    for k, v in list(action.items()):
        if v and v.startswith("hphp") and groups[info[k]["head"].lower()] in failed:
            (out / k).unlink(missing_ok=True)
            status, detail = results.pop(k, ("ok", ""))
            why = (f"HPH+ conversion failed: {detail}" if status != "ok"
                   else "another head sharing this head part failed to convert")
            if mode == "both":
                smp_action(k, info[k])
                if action[k]:
                    reason[k] = f"SMP only: {why}"
                    redo.append(k)
            else:
                action[k], reason[k] = None, why
    return redo


def _base_verts(g, rec, hph):
    """The head part model's vertices, which a FaceGen head's sculpt is measured from.
    `hph` is the topology the model must have (HPH, or vanilla for --vanilla)."""
    rel = "meshes\\" + headparts.mesh_path(rec["model"])
    p = g.find(rel)
    if not p:
        hit = g.walk_archives(os.path.dirname(rel)).get(gamefiles.norm(rel))
        if not hit:
            # Some NPC mods ship only the TRIs (the game never loads an NPC's head part model).
            # Head part models on HPH topology are the stock HPH shape, so use that.
            return hph.verts.copy()
        p = g.stage / "headparts" / gamefiles.norm(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(g.read_archived(hit[0], gamefiles.norm(rel)))
    s = heads.pynifly.NifFile(str(p)).shapes[0]
    why = hph.matches(s)
    return why if why else heads.np.asarray(s.verts, dtype=float)


MFEE_DIR = r"SKSE\Plugins\MuFacialExpressionExtended"


def _read_any(g, rel):
    """Bytes of the winning copy of `rel` (loose, else from a plugin BSA), or None."""
    p = g.find(rel)
    if p:
        return p.read_bytes()
    hit = g.walk_archives(os.path.dirname(rel)).get(gamefiles.norm(rel))
    return g.read_archived(hit[0], gamefiles.norm(rel)) if hit else None


def write_mfee(g, out, tri_paths):
    """MuFacialExpressionExtended attaches extra morph TRIs to a head part's expression TRI
    by path ([Predator]'s PPA_HPH.ini adds PPA's mouth morphs to the HPH head this way).
    Those morphs are built on HPH's vertex layout, so for head parts now switched to HPH+
    carry them over to HPH+ and point the extension at the converted copy."""
    hp = W["hp"]
    n_hph, n_hp = len(hp.hph.verts), len(hp.P)
    base = None
    made, notes = {}, []
    for key, path in sorted(g.walk(MFEE_DIR).items()):
        if not key.endswith(".ini"):
            continue
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        edits = {}
        for i, line in enumerate(text.splitlines()):
            m = re.match(r"(\s*ExtensionFile\s*=\s*)(.*)$", line, re.I)
            parts = [x.strip() for x in m.group(2).split(",")] if m else []
            if len(parts) < 2 or headparts.mesh_path(parts[0]).lower() not in tri_paths:
                continue
            new = [parts[0]]
            for morph in parts[1:]:
                rel = headparts.mesh_path(morph)
                if rel.lower() not in made:
                    made[rel.lower()] = None
                    raw = _read_any(g, "meshes\\" + rel)
                    if raw is None:
                        notes.append(tr("MFEE: {path} wasn't found, so the HPH+ head parts don't get this morph "
                                        "extension.").format(path=rel))
                        continue
                    src = g.stage / "mfee" / gamefiles.norm(rel)
                    src.parent.mkdir(parents=True, exist_ok=True)
                    src.write_bytes(raw)
                    t = trifile.read(src)
                    if len(t.verts) == n_hp:
                        made[rel.lower()] = rel                      # already HPH+
                    elif len(t.verts) == n_hph:
                        if base is None:
                            base = trifile.read(g.find(heads.HPHP_TRIS_REL["tri"]))
                        conv = trifile.Tri(base.verts, base.faces, base.uvs, base.face_uvs,
                                           {k: hp.transfer(d) for k, d in t.morphs.items()})
                        stem, ext = os.path.splitext(rel)
                        made[rel.lower()] = stem + "_HPHP" + ext
                        dst = out / "meshes" / made[rel.lower()]
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        trifile.write(dst, conv)
                    else:
                        notes.append(tr("MFEE: {path} isn't built on High Poly Head ({count} vertices), so the HPH+ "
                                        "head parts don't get this morph extension.")
                                     .format(path=rel, count=len(t.verts)))
                if made[rel.lower()]:
                    new.append(made[rel.lower()])
            edits[i] = m.group(1) + ", ".join(new) if len(new) > 1 else None
        if edits:
            sub = os.path.dirname(os.path.relpath(key, gamefiles.norm(MFEE_DIR)))
            rel = os.path.join(MFEE_DIR, sub, path.name)    # keep the original file name's case
            # the men's side may change other lines of the same file
            outdir.write_edits(out, os.path.normpath(rel), text, "women", edits)
            notes.append(tr("MFEE: {file} now points at HPH+ copies of its morphs.").format(file=path.name))
    return notes


def write_hphp_base(out, hp):
    """HPH+'s own head with its eye UVs put back on HPH's layout (heads.eye_uv_weights), at HPH+'s path, so the
    player's head in RaceMenu gets them too. Nothing is written when HPH+'s UVs need no correction."""
    if not hp or not hp.uv_fixed:
        return []
    dst = out / heads.HPHP_NIF_REL
    dst.parent.mkdir(parents=True, exist_ok=True)
    heads.write_hphp_head(hp, dst)
    return [trn("HPH+'s head: {n} vertex around the eyes got High Poly Head's UVs back, so the skin texture's "
                "eye corners line up on both sides.",
                "HPH+'s head: {n} vertices around the eyes got High Poly Head's UVs back, so the skin texture's "
                "eye corners line up on both sides.", hp.uv_fixed).format(n=hp.uv_fixed)]


def write_head_parts(g, out, converted, groups, recs, hp=None):
    """HPH+ model and TRIs at every converted head part's paths, plus RaceMenu morphs.ini
    extensions so HPH+'s expression morphs (EFM/EFA) apply to them. The model is HPH+'s head with its eye UVs
    corrected (write_hphp_base) when `hp` has corrections."""
    gids = {groups[e] for e in converted}
    eds = sorted(e for e in recs if groups[e] in gids)   # every head part sharing files with a converted one
    src = {"model": g.find(heads.HPHP_NIF_REL), **{t: g.find(p) for t, p in heads.HPHP_TRIS_REL.items()}}
    written = set()
    for e in eds:
        r = recs[e]
        for kind, p in [("model", r["model"]), *r["tris"].items()]:
            if not p or not src.get(kind):
                continue
            dst = out / "meshes" / headparts.mesh_path(p)
            if str(dst).lower() not in written:
                dst.parent.mkdir(parents=True, exist_ok=True)
                if kind == "model" and hp is not None and hp.uv_fixed:
                    heads.write_hphp_head(hp, dst)
                else:
                    shutil.copyfile(src[kind], dst)
                written.add(str(dst).lower())
    notes = [trn("{n} head part was switched to HPH+.", "{n} head parts were switched to HPH+.", len(eds))
             .format(n=len(eds))]
    tri_paths = {headparts.mesh_path(p).lower() for e in eds for p in recs[e]["tris"].values() if p}
    notes += write_mfee(g, out, tri_paths)

    ini = g.find(HPHP_MORPHS_INI)
    extras = None
    if ini:
        for line in ini.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().lower().startswith("extension") and "femaleheadchargen.tri" in line.lower():
                parts = [x.strip() for x in line.split("=", 1)[1].split(",")]
                if parts[0].lower().endswith(r"hphp\head\femaleheadchargen.tri"):
                    extras = parts[1:]
    if not extras:
        return notes + [tr("HPH+'s morphs.ini wasn't found, so the switched head parts don't get its expression "
                           "morphs.")]
    by_plugin = defaultdict(list)
    for e in eds:
        r = recs[e]
        cg = r["tris"].get("chargen")
        if cg:
            for spelling in dict.fromkeys([headparts.mesh_path(cg), cg]):
                by_plugin[r["plugin"]].append(f"extension = {spelling}, {', '.join(extras)}")
    for plugin, lines in by_plugin.items():
        rel = rf"{FACEGENMORPHS}\{plugin}\morphs.ini"
        # The load order's copy, loose or in a BSA (High Poly Head.esm's is in High Poly Head.bsa); its lines for the
        # same chargen TRIs (packs for the old mesh) are commented out by write_block.
        text = g.read_text(rel)
        outdir.write_block(out, rel, text, "women",
                           outdir.HEADERS["women"] + ": HPH+ expression morphs for head parts switched to HPH+",
                           list(dict.fromkeys(lines)))
    notes.append(trn("RaceMenu's morphs.ini got HPH+'s expression morphs for {n} plugin's head parts.",
                     "RaceMenu's morphs.ini got HPH+'s expression morphs for {n} plugins' head parts.",
                     len(by_plugin)).format(n=len(by_plugin)))
    return notes


if __name__ == "__main__":
    try:
        main()
    except ToolError as e:
        sys.exit(f"ERROR: {e}")
