"""Face model, synthesis, seeds and alignment on made-up faces (no game files needed).

    python -I tests/test_model.py
"""
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from integrum.generate import Settings, synthesize  # noqa: E402
from integrum.geometry import flatten, rigid_align, unflatten  # noqa: E402
from integrum.model import FaceModel  # noqa: E402
from integrum.seed import npc_rng, npc_seed  # noqa: E402


def corpus(n=60, verts=200, modes=(5.0, 3.0, 2.0, 0.6, 0.4, 0.3, 0.2), seed=1):
    """Faces = a base face plus a few fixed modes of variation with the given standard deviations."""
    rng = np.random.default_rng(seed)
    base = rng.normal(size=verts * 3)
    dirs = np.linalg.qr(rng.normal(size=(verts * 3, len(modes))))[0].T
    coeff = rng.normal(size=(n, len(modes))) * np.array(modes)
    return base + coeff @ dirs, base, dirs


def test_fit_recovers_modes():
    X, _, dirs = corpus()
    m = FaceModel.fit(X, "test", keep_variance=0.99999)
    assert m.n_components == 7, m.n_components
    # leading component lines up with the largest mode
    assert abs(m.components[0] @ dirs[0]) > 0.95
    held_out, _, _ = corpus(n=5, seed=1)
    assert np.abs(m.residual(held_out[0])).max() < 1e-6


def test_save_load():
    X, _, _ = corpus()
    m = FaceModel.fit(X, "nord_f_adult", sources={"Mod A": 40, "Mod B": 20})
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "m.npz"
        m.save(p)
        m2 = FaceModel.load(p)
    assert m2.group == "nord_f_adult" and m2.sources == {"Mod A": 40, "Mod B": 20}
    assert np.allclose(m2.project(X[0]), m.project(X[0]), atol=1e-3)


def test_synthesize_keeps_identity_and_limits_extremes():
    X, base, dirs = corpus()
    m = FaceModel.fit(X, "test", keep_variance=0.99999)
    s = Settings(identity_variance=0.9, max_distance=3.0)
    k_id = m.components_for(0.9)
    donor = X[3]
    new, info = synthesize(m, donor, npc_rng("Skyrim.esm", 0x13BBD), s)
    assert np.allclose(m.project(new)[:k_id], m.project(donor)[:k_id], atol=1e-6)   # identity kept
    extreme = m.reconstruct(np.r_[np.full(k_id, 4.0), np.zeros(m.n_components - k_id)])
    new2, info2 = synthesize(m, extreme, npc_rng("Skyrim.esm", 1), s)
    assert info2["donor_distance"] > 3.0 and abs(info2["identity_distance"] - 3.0) < 1e-9


def test_seed_is_stable():
    assert npc_seed("Skyrim.esm", 0x01013BBD) == npc_seed("skyrim.esm", 0x13BBD)   # load-order byte and case ignored
    assert npc_seed("Skyrim.esm", 1) != npc_seed("Skyrim.esm", 2)
    a = npc_rng("Mod.esp", 5).standard_normal(3)
    b = npc_rng("Mod.esp", 5).standard_normal(3)
    assert np.array_equal(a, b)


def test_rigid_align():
    rng = np.random.default_rng(3)
    P = rng.normal(size=(50, 3))
    t = np.radians(20)
    R = np.array([[np.cos(t), -np.sin(t), 0], [np.sin(t), np.cos(t), 0], [0, 0, 1]])
    moved = P @ R.T + [1, 2, 3]
    assert np.allclose(rigid_align(moved, P), P, atol=1e-9)
    assert np.allclose(unflatten(flatten(P)), P)


def test_small_group_borrows_variation_keeps_its_average():
    from integrum.modelstep import borrowed_model
    nord, base, dirs = corpus(n=60, seed=1)
    imperial = corpus(n=6, seed=1)[0][:6] + 4.0                  # same ways of differing, another average face
    mods = np.array(["M"] * 60)
    parts = {"NordRace": (nord, mods), "ImperialRace": (imperial, mods[:6])}
    m, used, (err, avg), lw = borrowed_model("ImperialRace_F_L", imperial, parts, 0.99999, 40, "ImperialRace")
    assert used == {"ImperialRace": 6, "NordRace": 60} and m.group == "ImperialRace_F_L"
    assert abs(lw - 34 / 60) < 1e-12                             # 6 + 0.5 x 60 = 36 < 40: raised so 6 + w x 60 = 40
    m2, _, _, lw2 = borrowed_model("ImperialRace_F_L", imperial, parts, 0.99999, 20, "ImperialRace")
    assert lw2 == 0.5 and not np.allclose(m2.stdev[:3], m.stdev[:3])   # a different weight, a different model
    assert np.allclose(m.mean, imperial.mean(axis=0))
    for i in range(2):                                          # the leading modes are Nord's and Imperial's shared ones
        assert abs(m.components[i] @ dirs[i]) > 0.95, (i, m.components[i] @ dirs[i])
    assert err < avg
    assert borrowed_model("ImperialRace_F_L", imperial, parts, 0.99999, 100) is None


def test_weighted_face_model_counts_a_face_like_copies_of_it():
    from integrum.modelstep import held_out_error
    X = corpus(n=30, seed=4)[0]
    w = np.where(np.arange(30) < 10, 2.0, 1.0)
    rep = np.concatenate([np.arange(30), np.arange(10)])
    a = FaceModel.fit(X, "w", keep_variance=0.99999, weights=w)
    b = FaceModel.fit(X[rep], "d", keep_variance=0.99999)
    assert np.allclose(a.mean, b.mean)
    k = 3
    for i in range(k):
        assert abs(abs(a.components[i] @ b.components[i]) - 1) < 1e-8
    # weights average 1 (sum 30) where the copies sum to 40 rows: variances differ by (30/40) x (39/29) exactly
    assert np.allclose(a.stdev[:k] ** 2, b.stdev[:k] ** 2 * (30 / 40) * (39 / 29))
    assert held_out_error(X, 0.98) == held_out_error(X, 0.98, weights=np.ones(30))
    assert held_out_error(X, 0.98) != held_out_error(X, 0.98, weights=w)


def test_only_its_own_race_counts_fully():
    from integrum.corpus import lender_weight
    from integrum.modelstep import borrowed_model
    nord = corpus(n=60, seed=1)[0]
    imp = corpus(n=6, seed=2)[0] + 1.0
    bre = corpus(n=8, seed=3)[0] - 1.0
    mods = np.array(["M"] * 60)
    parts = {"NordRace": (nord, mods), "ImperialRace": (imp, mods[:6]), "BretonRace": (bre, mods[:8])}
    _, used, _, lw = borrowed_model("ImperialRace_F_L", imp, parts, 0.99, 42, "ImperialRace")
    total = sum(used.values())
    assert lw == lender_weight(used["ImperialRace"], total - used["ImperialRace"], 42)   # Breton lends like Nord


def test_model_step_borrows_from_related_races():
    import json
    from types import SimpleNamespace

    from integrum.modelstep import run
    verts = 200
    tris = np.array([[i, i + 1, i + 2] for i in range(0, verts - 2, 3)])
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        (work / "corpus").mkdir()
        for race, n, seed in (("NordRace", 60, 1), ("ImperialRace", 6, 2), ("OrcRace", 5, 3),
                              ("WoodElfRace", 7, 4)):
            X = corpus(n=n, verts=verts, seed=seed)[0]
            np.savez(work / "corpus" / f"{race}_F_L.npz", verts=X.reshape(n, -1, 3), mods=np.array(["M"] * n),
                     ids=np.array([f"T.esp:{race[:2]}{i:04X}" for i in range(n)]), tris=tris)
        lst = work / "corpus.toml"
        lst.write_text('[settings]\nmin_group_size = 30\n[related]\nhuman = ["NordRace", "ImperialRace"]\n'
                       'elf = ["WoodElfRace", "HighElfRace"]\n', encoding="utf-8")
        run(SimpleNamespace(work=work, corpus=lst, min_group_size=None, keep_variance=0.98, group=None))
        rep = json.loads((work / "models" / "report.json").read_text(encoding="utf-8"))
        assert "status" not in rep["NordRace_F_L"]
        assert rep["ImperialRace_F_L"]["status"] == "borrowed" and rep["ImperialRace_F_L"]["related"] == "human"
        assert rep["ImperialRace_F_L"]["borrowed_from"] == {"ImperialRace": 6, "NordRace": 60}
        assert not rep["ImperialRace_F_L"]["widened"]
        assert rep["OrcRace_F_L"] == {"heads": 5, "status": "too_few"}          # in no set
        wood = rep["WoodElfRace_F_L"]                                            # 7 elf heads: every set lends
        assert wood["status"] == "borrowed" and wood["widened"] and wood["related"] == "elf"
        assert wood["borrowed_from"] == {"ImperialRace": 6, "NordRace": 60, "WoodElfRace": 7}
        m = FaceModel.load(work / "models" / "ImperialRace_F_L.npz")
        X = np.load(work / "corpus" / "ImperialRace_F_L.npz")["verts"].reshape(6, -1)
        assert np.allclose(m.mean, X.mean(axis=0), atol=1e-3)
        assert (work / "models" / "ImperialRace_F_L_components.png").is_file()
        run(SimpleNamespace(work=work, corpus=work / "none.toml", min_group_size=None, keep_variance=0.98, group=None))
        rep = json.loads((work / "models" / "report.json").read_text(encoding="utf-8"))
        assert rep["ImperialRace_F_L"]["status"] == "too_few"        # no list: no related races, default size 40


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
