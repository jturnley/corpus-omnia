"""Vampire-race NPCs: a new face of their living race, made gaunt the way Bethesda made its vampires.

The generic vampires are on vampire races (NordRaceVampire and the like), and Bethesda's vampire FaceGen is gaunt:
sunken cheeks and temples. The corpus has too few overhauled vampires to learn a vampire style from (15 over every
group on a test load order, never more than 3 in one), and the overhauls mostly gave them ordinary faces. So a vampire
gets a new face from its living race's mapping, as any NPC of that race does, plus the gaunt shape: the average
vanilla vampire face of its race and sex minus the average vanilla face of the rest of that race and sex (work/vanilla,
every head on HPH+ in the frame FaceGen heads share, so the difference adds straight onto a generated face).

Each race's own shape is an average over few vampires (7 to 20), so it carries some of their individual faces. The
shapes of the races agree closely (correlation 0.6 to 0.9 with the shape pooled over every race of the same sex), so
a race's own shape is blended with the pooled one, by how many vampires it has (n / (n + PRIOR)), and a race with fewer
than MIN_OWN vampires, or none, takes the pooled shape. The mapping step works the shapes out (it has the NPC records)
and saves them as mappings/vampire_gaunt.npz; generate adds them.
"""
import json
from pathlib import Path

import numpy as np

GAUNT_FILE = "vampire_gaunt.npz"
MIN_OWN = 5          # vampires a race and sex needs for a gaunt shape of its own
MIN_REST = 10        # and other NPCs of that race and sex, to have an average to measure from
PRIOR = 10           # a race's own shape counts n / (n + PRIOR), the pooled one the rest
POOLED = "AnyRace"   # the race part of a pooled shape's name: "AnyRace_F_<layout>"


def gaunt_shapes(files, is_vampire):
    """{name: (shape (d,), vampires, kind)} from vanilla group files (work/vanilla/<race>_<sex>_<layout>.npz, with
    "verts" (n, v, 3) and "ids"): for each group with vampires and enough other NPCs, kind "own" (its own shape blended
    with the pooled one) or, for a race and sex with fewer than MIN_OWN vampires, "pooled"; plus "AnyRace_<sex>_<layout>",
    the shape pooled over every race with MIN_OWN or more, weighted by its vampires. is_vampire(form id) -> bool.
    The result doesn't depend on the order of `files`."""
    own, groups = {}, []
    for f in sorted(files, key=lambda p: Path(p).name):
        name = Path(f).stem
        try:
            race, sex, layout = name.rsplit("_", 2)
        except ValueError:
            continue
        d = np.load(f)
        V = d["verts"].reshape(len(d["ids"]), -1).astype(np.float64)
        vamp = np.array([bool(is_vampire(str(i))) for i in d["ids"]], dtype=bool)
        groups.append((name, sex, layout))
        if (~vamp).sum() >= MIN_REST and vamp.any():
            own[name] = (V[vamp].mean(axis=0) - V[~vamp].mean(axis=0), int(vamp.sum()))
    pooled = {}
    for (sex, layout) in sorted({(s, lay) for _, s, lay in groups}):
        use = [(o, n) for name, (o, n) in own.items() if n >= MIN_OWN and name.endswith(f"_{sex}_{layout}")]
        if use:
            pooled[(sex, layout)] = (sum(o * n for o, n in use) / sum(n for _, n in use), sum(n for _, n in use))
    out = {}
    for name, sex, layout in groups:
        pool = pooled.get((sex, layout))
        if pool is None:
            continue
        o, n = own.get(name, (None, 0))
        if n >= MIN_OWN:
            w = n / (n + PRIOR)
            out[name] = (w * o + (1 - w) * pool[0], n, "own")
        else:
            out[name] = (pool[0], n, "pooled")
    for (sex, layout), (shape, n) in pooled.items():
        out[f"{POOLED}_{sex}_{layout}"] = (shape, n, "pooled")
    return out


def save(path, shapes):
    """mappings/vampire_gaunt.npz: one array per name, and what each is made of."""
    meta = {k: {"vampires": n, "kind": kind} for k, (_, n, kind) in shapes.items()}
    np.savez_compressed(path, meta=json.dumps(meta), **{k: s.astype(np.float32) for k, (s, _, _) in shapes.items()})


def load(path):
    """{name: shape (d,)} from save's file, or None when there is none."""
    path = Path(path)
    if not path.is_file():
        return None
    with np.load(path) as f:
        return {k: f[k].astype(np.float64) for k in f.files if k != "meta"}


def shape_for(shapes, race, female, size):
    """The gaunt shape (d,) for a living race (base_race) and sex with `size` values: the race's own group of that
    head layout, else the pooled one of that sex and layout; None when there is neither."""
    sex = "F" if female else "M"
    for prefix in (f"{race}_{sex}_", f"{POOLED}_{sex}_"):
        for name in sorted(shapes):
            if name.startswith(prefix) and "_" not in name[len(prefix):] and shapes[name].size == size:
                return shapes[name]
    return None
