"""Recast patch reading and per-mod outlier filtering, on made-up data.

    python -I tests/test_sources.py
"""
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from integrum.modelstep import drop_outliers_by_mod  # noqa: E402
from integrum.recast import read_patches  # noqa: E402


def test_read_patches():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "SKSE" / "Plugins" / "Recast" / "Patches" / "A"
        p.mkdir(parents=True)
        (p / "a.toml").write_text('[manifest]\nname = "A"\n\n[[npcs]]\ntarget = "Aela"\nface = "Aela_Clone"\n'
                                  'body = "B"\n\n[[npcs]]\ntarget = "NoFace"\n', encoding="utf-8")
        assert read_patches(d) == [("Aela", "Aela_Clone")]


def test_sculpted_minority_survives_outlier_filter():
    rng = np.random.default_rng(0)
    d = 300
    basis = np.linalg.qr(rng.normal(size=(d, 5)))[0].T
    sliders = rng.normal(size=(200, 5)) @ basis                   # most heads: a few directions
    sculpts = rng.normal(size=(30, 5)) @ basis + rng.normal(scale=0.5, size=(30, d))   # a few: far outside them
    X = np.vstack([sliders, sculpts])
    mods = np.array(["sliders"] * 200 + ["sculpts"] * 30)
    keep = drop_outliers_by_mod(X, mods, 0.98)
    assert (mods[keep] == "sculpts").sum() >= 28, (mods[keep] == "sculpts").sum()
    broken = X.copy()
    broken[0] += 50.0                                             # one broken head among its own mod's heads
    assert 0 not in drop_outliers_by_mod(broken, mods, 0.98)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
