"""Make a new face from a donor face and a group's model (SCOPE.md, step 4).

The leading components carry identity: the big differences between faces that the vanilla sliders can also make
(jaw, brow ridge, nose length). The donor keeps its position along them, pulled back inside the realistic range.
The remaining components carry the fine detail that sliders can't reach and that makes faces look real; the
donor has almost none of it, so the new face gets detail drawn from the model with the NPC's own seed.
"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .model import FaceModel


@dataclass
class Settings:
    identity_variance: float = 0.80   # leading components that count as identity, by share of variance
    identity_weight: float = 1.0      # 1 keeps the donor's identity as it is; less moves it toward the average face
    max_distance: float = 3.0         # largest Mahalanobis distance the identity part may have
    detail_scale: float = 0.8         # how strongly drawn detail is applied (1 = as varied as the corpus)
    detail_max: float = 2.5           # each drawn detail coordinate is clipped to this many standard deviations


def _clamp_length(z, limit):
    n = float(np.linalg.norm(z))
    return z * (limit / n) if n > limit > 0 else z


def synthesize(model: FaceModel, donor, rng: np.random.Generator, s: Settings = Settings()):
    """The new face's vertex positions (d,) and a summary for the report."""
    z = model.project(donor)
    k_id = min(model.components_for(s.identity_variance), model.n_components)
    ident = _clamp_length(z[:k_id] * s.identity_weight, s.max_distance)
    detail = np.clip(rng.standard_normal(model.n_components - k_id), -s.detail_max, s.detail_max) * s.detail_scale
    new = model.reconstruct(np.concatenate([ident, detail]))
    info = {
        "group": model.group,
        "donor_distance": float(np.linalg.norm(z[:k_id])),
        "identity_distance": float(np.linalg.norm(ident)),
        "identity_components": k_id,
        "detail_components": model.n_components - k_id,
        "max_vertex_move": float(np.abs((new - np.asarray(donor)).reshape(-1, 3)).max()) if len(new) % 3 == 0 else None,
    }
    return new, info


# ---------------------------------------------------------------------- the generate step

def styled_prediction(m, weight, style, donor=None, race="", strength=1.0):
    """The mapping's prediction for a record weight (and, for a mapping that uses it, the NPC's own face `donor`;
    `race` for a pooled mapping), in one overhaul mod's style, or "blend": the average of every mod style the
    mapping learned. `strength`: how far a restyle mapping redraws the face (FaceMapping._restyle)."""
    v = donor if m.own_face else None
    levels = m.levels.get("mod", [])
    if style != "blend" or not levels:
        return m.predict(v, weight=weight, mod=style, race=race, strength=strength)
    return np.mean([m.predict(v, weight=weight, mod=lv, race=race, strength=strength) for lv in levels], axis=0)


def corpus_faces(work):
    """{form: (face (d,), mod)}: every corpus head as read (raw, the frame FaceGen heads share), first one wins."""
    out = {}
    for f in sorted((Path(work) / "corpus").glob("*.npz")):
        d = np.load(f)
        for i, raw, mod in zip(d["ids"], d["raw"], d["mods"]):
            out.setdefault(str(i), (raw.reshape(-1).astype(np.float64), str(mod)))
    return out


class UnreadableHead(Exception):
    """read_head's reason key (corpus.SKIP_TEXT) for a FaceGen head it can't read."""


def donor_face(path, ube=None):
    """The head vertices (d,) of a FaceGen NIF, as the corpus reads them; with `ube` (ube.references), of a UBE head,
    carried onto HPH+."""
    if ube:
        from .ube import bridge
        verts, why = bridge(ube).from_ube(path)
        if verts is None:
            raise UnreadableHead(why)
        return np.asarray(verts, dtype=np.float64).reshape(-1)
    from .facegen import parse_name, read_head
    key = parse_name(path) or ("", 0)
    head, why = read_head(path, *key)
    if head is None:
        raise UnreadableHead(why)
    return np.asarray(head.verts, dtype=np.float64).reshape(-1)


_MAPS = {}     # one worker's loaded mappings, by file


def _generate_one(task):
    """(face, entry) or (None, skip message) for one survey target that the corpus doesn't already cover; runs in a
    worker. The detail comes from the NPC's own seed, so a face doesn't depend on which worker made it."""
    from .mapping import FaceMapping
    from .records import base_race
    from .seed import npc_rng
    from .fingerprint import stamp
    t, map_file, style, scale, gaunt = task
    at = (map_file, tuple(stamp(map_file) or ()))      # a refit file is loaded again, also in a long-lived process
    if at not in _MAPS:
        _MAPS[at] = FaceMapping.load(map_file)
    m = _MAPS[at]
    plugin, oid = t["form"].split(":")
    try:
        donor = donor_face(t["src"], t.get("ube")) if m.own_face else None
    except UnreadableHead as e:
        from .corpus import SKIP_TEXT
        from .i18n import tr
        return None, tr("{npc}: skipped, its current head can't be read ({reason}).").format(
            npc=t.get("edid") or t["form"], reason=tr(SKIP_TEXT.get(str(e), str(e))))
    face = styled_prediction(m, t["weight"], style, donor, base_race(t.get("race") or ""), scale) + \
        m.detail(npc_rng(plugin, int(oid, 16)), scale)          # restyle: no drawn detail; scale is its strength
    if gaunt is not None:                              # a vampire: its living race's face, made gaunt (vampires.py)
        face = face + gaunt
    return face.reshape(-1, 3).astype(np.float32), None


def run(args):
    """New face per survey target: the mapping's prediction from the record (weight, mod style, and for a delta or
    vanilla mapping the NPC's current face) plus detail drawn from its residual model with the NPC's own seed
    (SCOPE.md, step 4). An NPC the corpus itself has a face for keeps that face, carried onto HPH+, unless
    --remake-corpus-npcs. Writes work/generate/. Faces are made on every core (--workers).

    A face whose inputs haven't changed since the last run (its fingerprint: the mapping's numbers or the corpus
    face, the record values, the options, and the stamp of the head it starts from) is kept as it is, unless
    --rebuild-all; faces of NPCs that are no longer targets are deleted from work/generate. NPCs that could be
    targets but this run leaves out (survey's --sex, --source or --count) keep their faces from the last run, listed
    in generate.json's "held" (and every such NPC in "held_forms", so bake keeps their heads too)."""
    import json

    from .fingerprint import GENERATE_VERSION, array_digest, digest, npz_digest, same_file, stamp
    from .i18n import tr, trn
    from .mapping import FaceMapping
    from .parallel import pimap

    work = Path(args.work)
    survey = json.loads((work / "survey.json").read_text(encoding="utf-8"))
    out = work / "generate"
    out.mkdir(parents=True, exist_ok=True)
    style, scale = getattr(args, "style", "blend"), getattr(args, "detail", 1.0)
    keep = {} if getattr(args, "remake_corpus_npcs", False) else corpus_faces(work)
    try:                                          # the last run's faces, and those it left out but kept
        last = json.loads((out / "generate.json").read_text(encoding="utf-8"))
        earlier = {e["form"]: e for e in last["targets"] + last.get("held", []) if e.get("key")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        earlier = {}
    prev = {} if getattr(args, "rebuild_all", False) else earlier
    # NPCs that could be targets but this run leaves out (survey's --sex, --source or --count): their faces are kept
    # as the last run made them, so a run for women only, a pilot or one mod's NPCs doesn't delete the others'.
    picked = {t["form"] for t in survey["targets"]}
    held_forms = sorted({t["form"] for t in survey.get("all", []) if "skip" not in t and t.get("form")} - picked)
    held_ube = sorted({t["form"] for t in survey.get("all", []) if t.get("ube")} & set(held_forms))
    held = [earlier[f] for f in held_forms if f in earlier and same_file(out / earlier[f]["verts"],
                                                                         earlier[f].get("verts_stamp"))]
    maps = {}

    def mapping_info(name):                       # (numbers' digest, reads the NPC's own face, keeps it)
        if name not in maps:
            f = work / "mappings" / f"{name}.npz"
            m = FaceMapping.load(f)
            maps[name] = (npz_digest(f), m.own_face, m.keeps_own, m.o_mean.size)
        return maps[name]

    from .records import base_race
    from .vampires import GAUNT_FILE, load as load_gaunt, shape_for
    shapes = load_gaunt(work / "mappings" / GAUNT_FILE) if any(t.get("vampire") for t in survey["targets"]) else None

    def gaunt_for(t, delta, size):
        """A vampire's gaunt shape, or None: not a vampire, or a mapping that keeps the NPC's own (already gaunt) face
        (delta or restyle). Raises LookupError when a vampire has no shape for its race, sex and head layout."""
        if not t.get("vampire") or delta:
            return None
        shape = shape_for(shapes or {}, base_race(t.get("race") or ""), t.get("female"), size)
        if shape is None:
            raise LookupError(t.get("edid") or t["form"])
        return shape

    slots, make, reused = [], [], 0      # survey order: a finished entry, or the index of a face to make
    gaunts = {}                          # form -> the vampire gaunt shape its face gets, or None
    for t in survey["targets"]:
        plugin, oid = t["form"].split(":")
        name = f"{plugin.lower()}_{oid.upper()}.npy"
        if t["form"] in keep:
            face, mod = keep[t["form"]]
            key = digest("corpus", GENERATE_VERSION, t["form"], array_digest({"face": face}), mod)
            entry = {**t, "verts": name, "style": "corpus", "corpus_mod": mod, "detail": 0.0, "key": key}
        else:
            mdig, donor, delta, size = mapping_info(t["mapping"])
            try:
                gaunt = gaunt_for(t, delta, size)
            except LookupError as e:
                print(tr("{npc}: skipped, there is no vampire look for its race and sex (run the mapping step "
                         "again).").format(npc=e))
                continue
            key = digest("made", GENERATE_VERSION, t["form"], t.get("weight"), t.get("race"), t["mapping"], mdig,
                         style, scale, t.get("src") if donor else None, stamp(t["src"]) if donor else None,
                         None if gaunt is None else array_digest({"gaunt": gaunt}))
            if donor and t.get("ube"):
                from .ube import key_part
                key = digest(key, key_part(t["ube"]))
            entry = {**t, "verts": name, "style": style, "detail": scale, "key": key, "gaunt": gaunt is not None}
            gaunts[t["form"]] = gaunt
        old = prev.get(t["form"])
        if old and old["key"] == key and old.get("verts") == name and same_file(out / name, old.get("verts_stamp")):
            slots.append({**entry, "verts_stamp": old["verts_stamp"], "verts_digest": old.get("verts_digest")})
            reused += 1
        elif t["form"] in keep:
            face = keep[t["form"]][0].reshape(-1, 3).astype(np.float32)
            np.save(out / name, face)
            slots.append({**entry, "verts_stamp": stamp(out / name), "verts_digest": array_digest({"verts": face})})
        else:
            slots.append(len(make))
            make.append((t, name, entry))
    tasks = [(t, str(work / "mappings" / f"{t['mapping']}.npz"), style, scale, gaunts.get(t["form"]))
             for t, _, _ in make]
    made = []
    for (face, why), (t, name, entry) in zip(pimap(_generate_one, tasks, getattr(args, "workers", None),
                                                   progress=tr("Making faces")), make):
        if face is None:
            print(why)
            made.append(None)
            continue
        np.save(out / name, face)
        made.append({**entry, "verts_stamp": stamp(out / name), "verts_digest": array_digest({"verts": face})})
    done = [s if isinstance(s, dict) else made[s] for s in slots]
    done = [d for d in done if d is not None]
    (out / "generate.json").write_text(json.dumps({"targets": done, "held": held, "held_forms": held_forms,
                                                    "held_ube": held_ube},
                                                  indent=1), encoding="utf-8")
    wanted = {d["verts"] for d in done} | {h["verts"] for h in held}
    gone = [f for f in out.glob("*.npy") if f.name not in wanted]
    for f in gone:                                # this folder is the step's own: faces of former targets go
        f.unlink()
    print(trn("Generated {n} face.", "Generated {n} faces.", len(done)).format(n=len(done)))
    if reused:
        print(trn("{n} of them was kept from the last run, since nothing it is made from changed.",
                  "{n} of them were kept from the last run, since nothing they are made from changed.",
                  reused).format(n=reused))
    kept = sum(1 for d in done if d["style"] == "corpus")
    if kept:
        print(trn("{n} of them is the corpus's own face for that NPC, carried onto HPH+.",
                  "{n} of them are the corpus's own faces for those NPCs, carried onto HPH+.", kept).format(n=kept))
    if held_forms:
        print(trn("{n} NPC this run leaves out (by sex, mod or count) keeps the face it has.",
                  "{n} NPCs this run leaves out (by sex, mod or count) keep the faces they have.",
                  len(held_forms)).format(n=len(held_forms)))
    if gone:
        print(trn("Deleted {n} face of an NPC that is no longer a target.",
                  "Deleted {n} faces of NPCs that are no longer targets.", len(gone)).format(n=len(gone)))
