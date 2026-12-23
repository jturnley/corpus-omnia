"""Read the inputs from the load order: HPH+ female (P), HPH female (F), HPH male (M), and their TRIs. Read-only.

Paths and mod names are English keys, never translated.
"""
from dataclasses import dataclass
from pathlib import Path

from . import hph_tool_path, pynifly_path

# Corpus Renovatum's output replaces HPH's FemaleHead.nif with an HPH+ head; never read it as "HPH female".
EXCLUDE_DEFAULT = ("Corpus Renovatum Output", "HPHP_Tool_Output",   # the output, its 2.x name,
                   "HPH_SMP_Head_Output", "HPH_Male_Plus_Output")   # then the 1.x ones

P_NIF = r"meshes\HPHP\head\femalehead.nif"
P_TRIS = {"tri": r"meshes\HPHP\head\femalehead.tri",
          "chargen": r"meshes\HPHP\head\femaleheadchargen.tri",
          "race": r"meshes\HPHP\head\femaleheadraces.tri"}
F_NIF = r"meshes\KL\High Poly Head\FemaleHead.nif"
M_NIF = r"meshes\KL\High Poly Head\MaleHead.nif"
P_LAYOUT, F_LAYOUT, M_LAYOUT = (5939, 11649), (3832, 7164), (3598, 6992)   # (verts, tris)


class MissingInput(Exception):
    """An input file isn't in the load order or has the wrong layout. args: (code, path, detail)."""


@dataclass
class Head:
    path: Path
    mod: str
    nif: object          # pynifly.NifFile, kept open
    shape: object        # its head shape
    mesh: object         # fit.Mesh


# Files PGPatcher (and ParallaxGen) always write at the root of their output (as Corpus Renovatum checks).
INTEGRUM_MARKER = "CorpusIntegrum.json"      # at the root of Corpus Integrum's output, whose faces are never a source
PGPATCHER_MARKERS = ["ParallaxGen_Diff.json", "PGPatcher_UpdateCache.bin", "PGPatcher.esp", "ParallaxGen.esp"]


def game_files(mo2, profile, exclude=(), base_archives=False, data=None, roots=None, plugin_names=()):
    """The load order as MO2 builds it, minus our own and Corpus Renovatum's output, and minus PGPatcher's
    generated output and Corpus Integrum's: nothing is ever built on generated files (the originals underneath are
    read instead; re-run PGPatcher afterwards). `.generated` lists PGPatcher's mods left out, `.left_out` those and
    Corpus Integrum's. `base_archives` adds the base
    game's mesh archives (vanilla NPC FaceGen heads and the vanilla head mesh). `data` is a plain Skyrim Data folder
    (Vortex or a manual install) read instead of MO2; `roots` and `plugin_names` a fixed set of folders and their
    plugins (gamefiles.GameFiles), for the resource pack."""
    hph_tool_path()
    import gamefiles
    import outdir
    excl = list(EXCLUDE_DEFAULT) + list(exclude)
    if roots:
        src = {"roots": roots, "plugin_names": plugin_names}
    else:
        src = {"data": str(data)} if data else {"mo2": str(mo2), "profile": profile}
    probe = gamefiles.GameFiles(**src, exclude_mods=excl)
    generated = probe.generated_outputs(PGPATCHER_MARKERS)
    # by their whole names; this tool's own output too, whatever its name (men's heads in a folder of their own)
    own = [*outdir.MARKERS.values(), *outdir.LEGACY_FILES]
    left_out = generated + probe.marked_mods([*PGPATCHER_MARKERS, INTEGRUM_MARKER, *own], staged=True)
    g = gamefiles.GameFiles(**src, exclude_mods=excl, exclude_exact=left_out, base_archives=base_archives)
    g.generated, g.left_out = generated, left_out
    return g


def mods_folder(mo2, profile=None):
    """MO2's mods folder, as ModOrganizer.ini sets it (it can be moved off the instance folder)."""
    hph_tool_path()
    import gamefiles
    return gamefiles.GameFiles(mo2=str(mo2), profile=profile).mods_dir


def load_head(g, rel, nverts, ntris):
    """The highest-priority copy of `rel` with exactly the expected layout. Lower copies are tried when the winner
    was edited (DeepFit - Dynamic Mouths and Maws reshapes HPH male's mouth and drops triangles)."""
    hph_tool_path()
    import heads
    from .fit import Mesh
    found = []
    for name, p in g.copies(rel, archives=True):
        nif = heads.pynifly.NifFile(str(p))
        s = nif.shapes[0]
        found.append(f"{name}: {len(s.verts)}/{len(s.tris)}")
        if len(s.verts) == nverts and len(s.tris) == ntris:
            return Head(p, name, nif, s, Mesh(s.verts, s.tris, s.uvs))
    if not found:
        raise MissingInput("missing", rel, "")
    raise MissingInput("layout", rel, "; ".join(found))


def load_all(g, pynifly=None):
    """{'P': Head, 'F': Head, 'M': Head}."""
    hph_tool_path()
    import heads
    heads.load_pynifly(pynifly_path(pynifly))
    return {"P": load_head(g, P_NIF, *P_LAYOUT), "F": load_head(g, F_NIF, *F_LAYOUT),
            "M": load_head(g, M_NIF, *M_LAYOUT)}
