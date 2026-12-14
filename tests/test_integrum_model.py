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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
