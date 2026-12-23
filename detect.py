"""What the load order has, for the window: requirements, optional mods (physics, DeepFit) and generated output that
must be disabled. Read-only; every check is a file or plugin lookup, so it takes a moment even on a large MO2 setup.

Keys and states are English codes the window maps to translated text; nothing here is shown as is.
"""
from dataclasses import dataclass, field

import gamefiles
import heads
import corpus_renovatum as tool
import outdir

# (key, name, download page). Names are product names and stay untranslated.
MODS = {
    "hph": ("High Poly Head SE 1.4", tool.HPH[1]),
    "hphp": ("High Poly Head+", tool.HPHP[1]),
    "racemenu": ("RaceMenu", "https://www.nexusmods.com/skyrimspecialedition/mods/19080"),
    "efm": ("Expressive Facegen Morphs SE", tool.EFM[1]),
    "predator": ("[Predator] High Poly Head SMP - Lips and Throat", tool.PREDATOR[1]),
    "smp": ("Faster HDT-SMP", "https://www.nexusmods.com/skyrimspecialedition/mods/57339"),
    "deepfit": ("DeepFit", "https://github.com/nicklo8382-sys/DeepFit"),
}

HPH_MALE_REL = r"meshes\KL\High Poly Head\MaleHead.nif"
SMP_DLLS = ("SKSE/Plugins/hdtSMP64.dll",)


@dataclass
class Found:
    """found: key -> True/False; deepfit: None (not installed), "all" or "men" (MalesOnly = 1);
    blocked: the GeneratedOutputEnabled message (English codes stay in the tool), or None."""
    found: dict = field(default_factory=dict)
    deepfit: str = None
    blocked: str = None
    blocked_ube: str = None     # the same for a UBE heads run, which may leave Corpus Renovatum's output enabled
    ube: bool = False           # UBE 2.0's head and mouth, which UBE heads need
    ube_physics: bool = False   # [Predator]'s physics config for UBE's head
    mods_dir: str = None
    manager: str = None         # gamefiles.GameFiles.manager: "mo2", "vortex" or "data"
    plugins_txt: str = None     # the load order read
    profile: str = None         # MO2: the profile read, and every profile there is
    profiles: list = field(default_factory=list)
    enabled: list = field(default_factory=list)    # the enabled mods, highest priority first (MO2, Vortex)
    error: str = None

    @property
    def physics(self):
        return self.found.get("predator", False)


def ube_physics(g):
    """Whether a UBE run can add physics: what the run itself checks, as UBE 2.0's own copy of its head, which has none
    of [Predator]'s bones, may win over [Predator]'s."""
    try:
        heads.load_pynifly()
        return bool(tool.ube_reference(g)[0])
    except Exception:                       # PyNifly or the mesh can't be read: the run says why
        return False


def detect(mo2=None, profile=None, data=None):
    r = Found()
    try:
        src = {"mo2": mo2, "profile": profile or None} if mo2 else {"data": data}
        g = gamefiles.GameFiles(**src, exclude_mods=[tool.OUTPUT_MOD, outdir.UBE_HEADS_NAME,
                                                       *outdir.LEGACY_NAMES])
    except Exception as e:                      # an unreadable folder or profile: shown, not fatal
        r.error = f"{type(e).__name__}: {e}"
        return r
    r.mods_dir = str(g.mods_dir) if g.mods_dir else None
    r.manager = g.manager
    r.enabled = [n for n, _ in g.enabled_roots] if g.mods_dir else []
    r.plugins_txt = str(g.plugins_txt) if g.plugins_txt else None
    if g.manager == "mo2":
        r.profile = g.profile
        try:
            r.profiles = sorted(d.name for d in g.profiles_dir.iterdir() if (d / "modlist.txt").is_file())
        except OSError:
            pass
    f = r.found
    f["hph"] = g.has(tool.HPH_FEMALE_REL) and g.has(HPH_MALE_REL)       # MaleHead.nif is only in HPH's BSA
    f["hphp"] = bool(g.find(heads.HPHP_NIF_REL)) and all(g.find(p) for p in heads.HPHP_TRIS_REL.values())
    f["racemenu"] = bool(g.find("SKSE/Plugins/skee64.dll"))
    f["efm"] = any(n.lower() == "expressive facegen morphs.esl" for n, _ in g.plugins)
    f["predator"] = bool(g.find(heads.PREDATOR_REF_REL) and g.find(heads.XML_REL))
    f["smp"] = any(g.find(p) for p in SMP_DLLS)
    f["deepfit"] = bool(g.find("SKSE/Plugins/DeepFit.dll"))
    if f["deepfit"]:
        wanted, _ = tool.deepfit_wanted(g, "auto")
        r.deepfit = "all" if wanted else "men"
    r.ube = bool(g.find(heads.UBE_REF_REL) and g.find(heads.UBE_MOUTH_REL))
    r.ube_physics = ube_physics(g) if r.ube else False
    try:
        # the other set of women's heads isn't read, so it may stay on
        tool.check_clean(g, others=[outdir.UBE_HEADS_NAME, *tool.left_out(g, "hphp")[0]])
    except tool.GeneratedOutputEnabled as e:
        r.blocked = str(e)
    try:
        tool.check_clean(g, [outdir.UBE_HEADS_NAME], [tool.OUTPUT_MOD, *outdir.LEGACY_NAMES, *tool.left_out(g, "ube")[0]])
    except tool.GeneratedOutputEnabled as e:
        r.blocked_ube = str(e)
    return r
