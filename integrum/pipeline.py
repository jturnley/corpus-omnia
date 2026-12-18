"""The steps the command line runs (SCOPE.md, "How it works"). Each one that isn't built yet raises NotBuilt with
the milestone that builds it; each will move into its own module when it is written.

Before a model or agent runs these steps for someone, it must have that person accept that the output is personal
use only, with no implied permission to distribute it (corpus_integrum.main enforces --accept-personal-use).
"""


class NotBuilt(Exception):
    def __init__(self, step, milestone):
        super().__init__(step, milestone)
        self.step, self.milestone = step, milestone


def survey(args):
    """Target NPCs: each NPC record whose winning FaceGen head isn't from a trusted overhaul, with race, sex, age
    (voice type, child race), the head's origin mod and layout (HPH, vanilla, other). Writes survey.json.
    Sources: Corpus Renovatum's reports, the winning NPC records (records.load_npcs), the coverage rules of
    2026-11-22."""
    from . import survey
    survey.run(args)


def corpus(args):
    """Read the heads of the mods allowed in corpus.toml through GameFiles, convert vanilla heads onto HPH
    (VanillaFit.sculpt), align them (geometry.rigid_align, weighted to the skull), drop outliers and write one
    corpus_<group>.npz per group with its rows and the mod and record of each row."""
    from . import corpus as c
    c.run(args)


def vanilla(args):
    """Convert Bethesda's own FaceGen heads onto HPH+ (in memory) and pair them with the corpus heads of the same
    NPCs, for learning how an overhaul changes a vanilla face."""
    from . import vanilla as v
    v.capture(args)


def mapping(args):
    """Learn what predicts an overhaul face (record weight, the vanilla face, the overhaul mod) from the pairs."""
    from . import mapstep
    mapstep.run(args)


def model(args):
    """Fit FaceModel per group (borrowing from related races when a group is small) and write model_<group>.npz
    plus eigenface renders for review."""
    from . import modelstep
    modelstep.run(args)


def generate(args):
    """For each target NPC: donor head onto HPH, generate.synthesize with seed.npc_rng, write the new vertex rows
    and a per-NPC summary (generate.json)."""
    from . import generate
    generate.run(args)


def bake(args):
    """Copy each target's current FaceGen NIF to Corpus Integrum Output with only the head's vertices replaced, head parts
    moved with the skin (VanillaFit.conform), normals and tangents recalculated; copy its tint DDS unchanged."""
    from . import bake
    bake.run(args)


def check(args):
    """Compare every output NIF with its record (head parts, race), run housecarl_check, render donor | new contact
    sheets and write report.md (targets, skipped NPCs and why, corpus share per mod)."""
    from . import check
    check.run(args)


# The order the steps run in, as the window runs them and "corpus-omnia-cli integrum all" does.
ORDER = ("corpus", "vanilla", "model", "mapping", "survey", "generate", "bake", "check")
OUTPUT_MOD = "Corpus Integrum Output"

STEPS = {"survey": survey, "corpus": corpus, "vanilla": vanilla, "model": model, "mapping": mapping, "generate": generate, "bake": bake, "check": check}
