"""Vampires: the gaunt shape measured from vanilla faces, and generate adding it to a vampire's new face.

    python -I tests/test_integrum_vampires.py
"""
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from integrum import vampires                       # noqa: E402
from integrum.mapping import FaceMapping            # noqa: E402

LAYOUT = "L"
D = 12      # values per face: 4 vertices


def _group(folder, race, sex, humans, vamps, gaunt, seed):
    """A vanilla group file: `humans` faces around 0 and `vamps` faces around `gaunt`, with ids V<n> for vampires."""
    rng = np.random.default_rng(seed)
    H = rng.normal(0, 0.05, (humans, D))
    Vm = gaunt + rng.normal(0, 0.05, (vamps, D))
    ids = [f"T.esp:{race}{sex}H{i}" for i in range(humans)] + [f"T.esp:{race}{sex}V{i}" for i in range(vamps)]
    np.savez(Path(folder) / f"{race}_{sex}_{LAYOUT}.npz", verts=np.concatenate([H, Vm]).reshape(-1, 4, 3),
             ids=np.array(ids))


def _shapes(folder):
    files = sorted(Path(folder).glob("*.npz"))
    return vampires.gaunt_shapes(files, lambda i: "V" in i.split(":")[1][-3:])


def test_gaunt_shapes_blend_with_the_pooled_one_and_lend_it():
    g = np.linspace(-0.3, 0.3, D)
    with tempfile.TemporaryDirectory() as d:
        _group(d, "NordRace", "F", 200, 20, g, 1)
        _group(d, "BretonRace", "F", 200, 10, g * 1.5, 2)
        _group(d, "OrcRace", "F", 50, 2, -g, 3)                     # too few vampires: takes the pooled shape
        _group(d, "WoodElfRace", "F", 50, 0, g, 4)                  # none at all: the pooled shape too
        _group(d, "NordRace", "M", 200, 8, -g, 5)                   # the men's own pool
        s = _shapes(d)
        rev = vampires.gaunt_shapes(sorted(Path(d).glob("*.npz"), reverse=True),
                                    lambda i: "V" in i.split(":")[1][-3:])
    pooled = s[f"AnyRace_F_{LAYOUT}"][0]
    assert np.allclose(pooled, (20 * g + 10 * g * 1.5) / 30, atol=0.03)            # weighted by vampires
    nord, n, kind = s[f"NordRace_F_{LAYOUT}"]
    w = 20 / 30
    assert kind == "own" and n == 20 and np.allclose(nord, w * g + (1 - w) * pooled, atol=0.03)
    assert s[f"OrcRace_F_{LAYOUT}"][2] == "pooled" and np.allclose(s[f"OrcRace_F_{LAYOUT}"][0], pooled)
    assert np.allclose(s[f"WoodElfRace_F_{LAYOUT}"][0], pooled)
    assert np.allclose(s[f"AnyRace_M_{LAYOUT}"][0], -g, atol=0.05)
    assert all(np.array_equal(s[k][0], rev[k][0]) for k in s)                       # order doesn't matter


def test_shape_for_picks_the_race_then_the_pool_by_layout():
    a, b, c = np.ones(12), np.full(12, 2.0), np.full(9, 3.0)
    shapes = {"NordRace_F_L": a, "AnyRace_F_L": b, "AnyRace_F_K": c, "kgc_RACE_Nord_F_L": a * 5}
    assert vampires.shape_for(shapes, "NordRace", True, 12) is a
    assert vampires.shape_for(shapes, "OrcRace", True, 12) is b
    assert vampires.shape_for(shapes, "OrcRace", True, 9) is c                     # the head layout decides
    assert vampires.shape_for(shapes, "kgc_RACE_Nord", True, 12)[0] == 5          # underscores in a race name
    assert vampires.shape_for(shapes, "OrcRace", False, 12) is None
    with tempfile.TemporaryDirectory() as d:
        vampires.save(Path(d) / "g.npz", {k: (v, 3, "own") for k, v in shapes.items()})
        back = vampires.load(Path(d) / "g.npz")
        assert set(back) == set(shapes) and np.allclose(back["AnyRace_F_K"], c)
        assert vampires.load(Path(d) / "missing.npz") is None


def test_generate_adds_the_gaunt_shape_to_vampires_only():
    from integrum.generate import run
    rng = np.random.default_rng(3)
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        (work / "mappings").mkdir()
        (work / "corpus").mkdir()
        w = rng.uniform(0, 100, 40)
        O = rng.normal(size=(40, 30)) * 0.1 + w[:, None] * 0.01
        FaceMapping.fit(O, "NordRace_F_L", numeric={"weight": w}, alpha=1.0).save(work / "mappings" / "NordRace_F_L.npz")
        gaunt = np.linspace(-1, 1, 30)
        vampires.save(work / "mappings" / vampires.GAUNT_FILE, {"AnyRace_F_L": (gaunt, 20, "pooled")})

        def t(oid, race, vamp):
            e = {"form": f"Skyrim.esm:{oid}", "file": f"x\\{oid}.nif", "weight": 50.0, "race": race,
                 "female": True, "mapping": "NordRace_F_L", "src": "none.nif", "edid": oid}
            return {**e, "vampire": True} if vamp else e

        targets = [t("0C0001", "NordRaceVampire", True), t("0C0002", "NordRace", False),
                   t("0C0003", "OrcRaceVampire", True)]
        (work / "survey.json").write_text(json.dumps({"targets": targets}), encoding="utf-8")
        args = SimpleNamespace(work=work, style="blend", detail=0.0, remake_corpus_npcs=False, workers=1,
                               rebuild_all=False)
        run(args)
        g = work / "generate"
        f = {k: np.load(g / f"skyrim.esm_{k}.npy").reshape(-1) for k in ("0C0001", "0C0002")}
        assert np.allclose(f["0C0001"] - f["0C0002"], gaunt, atol=1e-5)            # same weight, plus the look
        out = {e["form"][-6:]: e for e in json.loads((g / "generate.json").read_text(encoding="utf-8"))["targets"]}
        assert out["0C0001"]["gaunt"] and not out["0C0002"]["gaunt"] and out["0C0003"]["gaunt"]
        before = (g / "skyrim.esm_0C0001.npy").stat().st_mtime_ns
        vampires.save(work / "mappings" / vampires.GAUNT_FILE, {"AnyRace_F_L": (gaunt * 2, 20, "pooled")})
        run(args)                                                                     # the look changed: made again
        assert (g / "skyrim.esm_0C0001.npy").stat().st_mtime_ns != before
        assert np.allclose(np.load(g / "skyrim.esm_0C0001.npy").reshape(-1) - f["0C0002"], gaunt * 2, atol=1e-5)
        vampires.save(work / "mappings" / vampires.GAUNT_FILE, {"AnyRace_M_L": (gaunt, 20, "pooled")})
        run(args)                                                                     # no look for women: left out
        kept = {e["form"][-6:] for e in json.loads((g / "generate.json").read_text(encoding="utf-8"))["targets"]}
        assert kept == {"0C0002"}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
