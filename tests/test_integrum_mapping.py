"""The conditional face model on made-up faces: it finds what really predicts a face, keeps mod styles apart,
survives saving, and draws seeded detail.

    python -I tests/test_mapping.py
"""
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from integrum.mapping import FaceMapping, cross_validate  # noqa: E402
from integrum.seed import npc_rng  # noqa: E402


def data(n=120, d=90, seed=0):
    """Overhaul faces driven by weight and the mod, with free variation; vanilla faces unrelated to them."""
    rng = np.random.default_rng(seed)
    weight = rng.uniform(0, 100, n)
    mods = np.where(rng.random(n) < 0.3, "B", "A")
    w_dir, b_dir = rng.normal(size=d), rng.normal(size=d)
    free = rng.normal(size=(n, 4)) @ rng.normal(size=(4, d)) * 0.3
    O = 10 + np.outer(weight / 50, w_dir) + np.outer(mods == "B", b_dir) * 2 + free
    V = rng.normal(size=(n, 6)) @ rng.normal(size=(6, d))
    return V, O, weight, mods


def test_weight_beats_vanilla_and_average():
    V, O, w, mods = data()
    cv = cross_validate(V, O, {"weight": w}, {"mod": mods}, alphas=(0.1, 1, 10), folds=4)
    best = min(cv["variants"], key=lambda k: cv["variants"][k][0])
    assert best == "weight", cv
    assert cv["variants"]["weight"][0] < cv["refs"]["average"]


def test_mod_style_and_save_load():
    V, O, w, mods = data()
    m = FaceMapping.fit(O, "g", numeric={"weight": w}, categories={"mod": mods}, alpha=0.1)
    a, b = m.predict(weight=50, mod="A"), m.predict(weight=50, mod="B")
    assert np.linalg.norm(a - b) > 1.0                       # each mod keeps its own style
    with tempfile.TemporaryDirectory() as d:
        m.save(Path(d) / "m.npz")
        m2 = FaceMapping.load(Path(d) / "m.npz")
    assert np.allclose(m2.predict(weight=30, mod="B"), m.predict(weight=30, mod="B"), atol=1e-4)
    x = m.detail(npc_rng("Skyrim.esm", 7))
    assert np.allclose(x, m.detail(npc_rng("Skyrim.esm", 7))) and np.abs(x).max() > 0


def test_vanilla_input():
    rng = np.random.default_rng(1)
    V = rng.normal(size=(80, 30))
    O = V @ rng.normal(size=(30, 30)) * 0.5 + 3                # here the vanilla face does predict the overhaul
    m = FaceMapping.fit(O[:60], "g", V=V[:60], alpha=0.01)
    err = np.mean([np.abs(m.predict(V[i]) - O[i]).mean() for i in range(60, 80)])
    assert err < 0.2 * np.abs(O[60:] - O[:60].mean(0)).mean(), err


def delta_data(n=46, d=60, seed=3):
    """Few pairs: each overhaul face is its own vanilla face plus one shared change, a race offset and noise."""
    rng = np.random.default_rng(seed)
    V = rng.normal(size=(n, 8)) @ rng.normal(size=(8, d)) * 2 + 5
    race = np.where(rng.random(n) < 0.3, "Elf", "Human")
    change, elf = rng.normal(size=d), rng.normal(size=d)
    O = V + change + np.outer(race == "Elf", elf) * 0.5 + rng.normal(size=(n, d)) * 0.05
    return V, O, race


def test_delta_keeps_identity_and_wins_on_few_pairs():
    V, O, race = delta_data()
    cv = cross_validate(V, O, {"weight": np.full(len(V), 50.0)}, {"race": race}, alphas=(0.1, 1, 10), folds=4)
    best = min(cv["variants"], key=lambda k: cv["variants"][k][0])
    assert best.startswith("delta"), cv
    assert cv["variants"][best][0] < cv["refs"]["shift"] * 1.05 < cv["refs"]["vanilla_as_is"]
    m = FaceMapping.fit(O, "pool", V=V, categories={"race": race}, alpha=0.1, delta=True)
    new_v = V[0] + 3.0                                     # a face the mapping never saw
    assert np.allclose(m.predict(new_v, race="Human") - m.predict(V[0], race="Human"), 3.0)
    a, b = m.predict(V[0], race="Human"), m.predict(V[0], race="Elf")
    assert np.linalg.norm(a - b) > 1.0                     # the race keeps its own change
    with tempfile.TemporaryDirectory() as d:
        m.save(Path(d) / "m.npz")
        m2 = FaceMapping.load(Path(d) / "m.npz")
    assert m2.delta and np.allclose(m2.predict(V[1], race="Elf"), m.predict(V[1], race="Elf"), atol=1e-3)
    try:
        m.predict(None, race="Elf")
    except ValueError:
        pass
    else:
        raise AssertionError("a delta mapping must refuse to predict without the NPC's face")


def test_pool_fits_and_names_members():
    from integrum.mapstep import fit_pool, load_pools
    V, O, race = delta_data()
    tris = np.array([[0, 1, 2], [2, 3, 4], [5, 6, 7]])
    with tempfile.TemporaryDirectory() as d:
        src, out = Path(d) / "pairs", Path(d) / "mappings"
        src.mkdir(), out.mkdir()
        for r, nm in (("Elf", "HighElfRace"), ("Human", "NordRace")):
            k = race == r
            ids = np.array([f"T.esp:{i:06X}" for i in np.flatnonzero(k)])
            np.savez(src / f"{nm}_F_L.npz", vanilla=V[k], overhaul=O[k], ids=ids, mods=np.array(["M"] * k.sum()),
                     tris=tris)
        np.savez(src / "OrcRace_F_L.npz", vanilla=V[:3], overhaul=O[:3], ids=np.array(["T.esp:F00001"] * 3),
                 mods=np.array(["M"] * 3), tris=tris)
        report = {"NordRace_F_L": {"pairs": 30, "status": "too_few"}}
        pool = {"name": "Women", "sex": "F", "races": ["NordRace", "HighElfRace"], "inputs": ["delta"]}
        fit_pool(pool, src, out, report, {}, 40)
        assert report["Women"]["best"] == "delta" and report["Women"]["pairs"] == len(V)
        assert report["NordRace_F_L"] == {"pairs": 30, "status": "too_few", "mapping": "Women"}
        assert report["HighElfRace_F_L"]["mapping"] == "Women" and "OrcRace_F_L" not in report
        assert FaceMapping.load(out / "Women.npz").delta and (out / "Women_review.png").is_file()
        small = {}
        fit_pool({"name": "Orcs", "sex": "F", "races": ["OrcRace"]}, src, out, small, {}, 40)
        assert small == {} and not (out / "Orcs.npz").exists()   # too few pairs: no mapping, no crash
        try:
            fit_pool({**pool, "inputs": ["delta+wieght"]}, src, out, {}, {}, 40)
        except SystemExit:
            pass
        else:
            raise AssertionError("an unknown input must stop the step")
        assert load_pools(Path(d) / "missing.toml") == []
        rep = {}
        fit_pool({**pool, "same_as": {"NordRaceSpirit": "NordRace"}}, src, out, rep, {}, 40)
        assert rep["NordRaceSpirit_F_L"]["mapping"] == "Women"
        w = FaceMapping.load(out / "Women.npz")
        assert np.allclose(w.predict(V[0], race="NordRaceSpirit"), w.predict(V[0], race="NordRace"))



def test_pca_fallback_matches_svd():
    # the Gram-matrix route (used when LAPACK's SVD doesn't converge) gives the same values and directions
    import integrum.mapping as M
    rng = np.random.default_rng(3)
    X = rng.normal(size=(40, 6)) @ rng.normal(size=(6, 300)) + 0.01 * rng.normal(size=(40, 300))
    Xc = X - X.mean(axis=0)
    s1, v1 = M._svd_rows(Xc)
    real = np.linalg.svd

    def fails(*a, **k):
        raise np.linalg.LinAlgError("SVD did not converge")
    np.linalg.svd = fails
    try:
        s2, v2 = M._svd_rows(Xc)
    finally:
        np.linalg.svd = real
    k = 6
    assert np.allclose(s1[:k], s2[:k], rtol=1e-8)
    for a, b in zip(v1[:k], v2[:k]):
        assert abs(abs(a @ b) - 1) < 1e-8                  # same direction, either sign


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
