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
        assert report["Women"]["best"] == "restyle" and report["Women"]["pairs"] == len(V)
        assert report["NordRace_F_L"] == {"pairs": 30, "status": "too_few", "mapping": "Women"}
        assert report["HighElfRace_F_L"]["mapping"] == "Women" and "OrcRace_F_L" not in report
        assert FaceMapping.load(out / "Women.npz").restyle and (out / "Women_review.png").is_file()
        small = {}
        fit_pool({"name": "Orcs", "sex": "F", "races": ["OrcRace"]}, src, out, small, {}, 40)
        assert small == {} and not (out / "Orcs.npz").exists()   # too few pairs: no mapping, no crash
        fit_pool({**pool, "inputs": ["delta+wieght"]}, src, out, {}, {}, 40)     # inputs: no longer used, no stop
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


def test_unseen_level_is_the_training_average():
    rng = np.random.default_rng(1)
    race = np.array(["A"] * 60 + ["B"] * 30)
    O = rng.normal(size=(90, 30)) * 0.1 + np.where(race[:, None] == "B", 2.0, 0.0)
    m = FaceMapping.fit(O, "t", categories={"race": race}, alpha=1.0)
    assert np.allclose(m.predict(race="Breton"), O.mean(axis=0))
    assert np.abs(m.predict(race="A") - m.predict(race="B")).mean() > 1.5


def _pairs(src, V, O, race, tris):
    for r, nm in (("Elf", "HighElfRace"), ("Human", "NordRace")):
        k = race == r
        ids = np.array([f"T.esp:{i:06X}" for i in np.flatnonzero(k)])
        np.savez(src / f"{nm}_F_L.npz", vanilla=V[k], overhaul=O[k], ids=ids, mods=np.array(["M"] * k.sum()),
                 tris=tris)


def test_small_groups_borrow_from_related_races():
    from integrum.mapstep import borrow_related, fit_pool
    V, O, race = delta_data()
    tris = np.array([[0, 1, 2], [2, 3, 4], [5, 6, 7]])
    with tempfile.TemporaryDirectory() as d:
        src, out = Path(d) / "pairs", Path(d) / "mappings"
        src.mkdir(), out.mkdir()
        _pairs(src, V, O, race, tris)                        # about 32 Nord pairs, 14 High Elf pairs
        related = {"people": ["NordRace", "HighElfRace", "BretonRace"], "elves": ["HighElfRace", "WoodElfRace"]}
        report = {"NordRace_F_L": {"pairs": 32, "best": "delta"}, "HighElfRace_F_L": {"pairs": 14, "status": "too_few"}}
        said = []
        import builtins
        real_print, builtins.print = builtins.print, lambda *a, **k: said.append(" ".join(map(str, a)))
        try:
            borrow_related(related, src, out, report, {}, 40)
        finally:
            builtins.print = real_print
        he, br, we = "related-HighElfRace-F-L", "related-BretonRace-F-L", "related-WoodElfRace-F-L"
        assert report["HighElfRace_F_L"] == {"pairs": 14, "status": "too_few", "mapping": he}, report
        assert report["BretonRace_F_L"]["mapping"] == br              # no pairs at all: its own, delta only
        assert report["WoodElfRace_F_L"]["mapping"] == we             # its set is too small: every set lends
        assert "mapping" not in report["NordRace_F_L"]                # its own mapping stays
        assert report[he]["borrower"] == "HighElfRace" and report[he]["lenders"] == ["NordRace"]
        assert not report[he]["widened"] and report[we]["widened"] and report[we]["related"] == "elves"
        ne, nn = int((race == "Elf").sum()), int((race == "Human").sum())
        assert abs(report[he]["lender_weight"] - max(0.5, (40 - ne) / nn)) < 1e-12   # raised if 50% is short of 40
        assert report[br]["lender_weight"] == 1.0 and report[br]["best"] == "restyle"
        assert report[he]["pairs"] == len(V) and (out / f"{he}.npz").is_file()
        assert any(s.startswith("HighElfRace (F)") for s in said), said
        m = FaceMapping.load(out / f"{he}.npz")
        assert m.restyle and sorted(m.rs_races) == ["HighElfRace", "NordRace"]   # each race kept apart

        from integrum.survey import mapped_groups
        assert mapped_groups(report) == {"NordRace_F": "NordRace_F_L", "HighElfRace_F": he, "BretonRace_F": br,
                                         "WoodElfRace_F": we}

        again = json_roundtrip(report)                                # a later run (--group) redoes the borrowing
        from integrum.mapstep import forget_borrowing
        forget_borrowing(again)
        borrow_related(related, src, out, again, {}, 40)
        assert again == report

        pooled = {"NordRace_F_L": {"pairs": 32, "best": "delta"}, "HighElfRace_F_L": {"pairs": 14, "status": "too_few"}}
        fit_pool({"name": "Women", "sex": "F", "races": ["HighElfRace"], "inputs": ["delta"]}, src, out, pooled, {}, 40)
        borrow_related(related, src, out, pooled, {}, 40)
        assert pooled["HighElfRace_F_L"]["mapping"] == "Women"          # an explicit pool wins over [related]
        assert pooled["BretonRace_F_L"]["mapping"] == br

        few = {"NordRace_F_L": {"pairs": 32, "best": "delta"}}
        borrow_related(related, src, out, few, {}, 1000)              # not enough pairs even together
        assert few == {"NordRace_F_L": {"pairs": 32, "best": "delta"}}


def json_roundtrip(x):
    import json
    return json.loads(json.dumps(x))


def test_corpus_list_settings():
    from types import SimpleNamespace

    from integrum.corpus import list_settings, min_group_size, related_races
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "c.toml"
        assert list_settings(p) is None and min_group_size(SimpleNamespace(min_group_size=None), None) == 40
        p.write_text('[settings]\nmin_group_size = 25\n[related]\nhuman = ["NordRace", "BretonRace", "NordRace"]\n'
                     '"dark elf" = ["DarkElfRace"]\n', encoding="utf-8")
        s = list_settings(p)
        assert s == {"min_group_size": 25, "related": {"human": ["NordRace", "BretonRace"], "dark elf": ["DarkElfRace"]}}
        assert min_group_size(SimpleNamespace(min_group_size=None), s) == 25
        assert min_group_size(SimpleNamespace(min_group_size=60), s) == 60
        assert related_races(s["related"], "BretonRace") == ("human", ["NordRace", "BretonRace"])
        assert related_races(s["related"], "OrcRace") == (None, [])
        from integrum.corpus import group_parts
        assert group_parts("kgcSpirit_RACE_Breton_F_5939-4068cca9") == ("kgcSpirit_RACE_Breton", "F", "5939-4068cca9")
        for bad in ('[related]\nhuman = "NordRace"\n', '[related]\nhuman = []\n', '[related]\nx = [" "]\n',
                    '[settings]\nmin_group_size = "40"\n', '[settings]\nmin_group_size = 9\n', "[[mod\n"):
            p.write_text(bad, encoding="utf-8")
            try:
                list_settings(p)
            except SystemExit as e:
                assert str(p) in str(e), e
            else:
                raise AssertionError(bad)


def test_borrowing_keeps_to_layouts_lends_to_every_set_and_is_forgotten():
    import integrum.mapstep as ms
    fitted = []

    def fake_fit(name, files, out, by_form, least, allowed=None, same_as=None, workers=None, race_weight=None,
                 extra_groups=()):
        fitted.append((name, sorted(f.stem for f in files), list(extra_groups), race_weight))
        return {"pool": True, "pairs": 0, "best": "restyle", "error": 0.1, "references": {}}

    real = ms._fit_pooled
    ms._fit_pooled = fake_fit
    try:
        with tempfile.TemporaryDirectory() as d:
            src = Path(d)
            for g, n in (("NordRace_F_A", 50), ("ImperialRace_F_A", 5), ("BretonRace_F_B", 45),
                         ("ArgonianRace_F_C", 46), ("KhajiitRace_F_K", 10), ("ReachmanRace_M_A", 12),
                         ("NordRace_M_A", 34)):
                np.savez(src / f"{g}.npz", ids=np.arange(n))
            related = {"human": ["NordRace", "ImperialRace", "BretonRace", "RedguardRace"],
                       "beast": ["ArgonianRace", "KhajiitRace"], "reach": ["NordRace", "ReachmanRace"]}
            report = {"NordRace_F_A": {"pairs": 50, "best": "delta"}, "BretonRace_F_B": {"pairs": 45, "best": "delta"},
                      "ImperialRace_F_A": {"pairs": 5, "status": "too_few"},
                      "ArgonianRace_F_C": {"pairs": 46, "best": "delta"}, "KhajiitRace_F_K": {"pairs": 10, "status": "too_few"},
                      "NordRace_M_A": {"pairs": 34, "status": "too_few"}, "ReachmanRace_M_A": {"pairs": 12, "status": "too_few"}}
            ms.borrow_related(related, src, src, report, {}, 40)
            from integrum.survey import mapped_groups
            mg = mapped_groups(report)
            fit = {f[0]: f for f in fitted}
            assert mg["NordRace_F"] == "NordRace_F_A" and mg["BretonRace_F"] == "BretonRace_F_B"   # own ones stay
            assert mg["ImperialRace_F"] == "related-ImperialRace-F-A"              # its own, on its own layout
            imp = fit["related-ImperialRace-F-A"]
            assert imp[1] == ["ImperialRace_F_A", "NordRace_F_A"] and imp[2] == ["ImperialRace_F_A"]
            assert imp[3] == {"NordRace": 35 / 50}                 # Imperial's 5 + 0.5 x 50 < 40: raised to 35/50
            assert mg["RedguardRace_F"] == "related-RedguardRace-F-A"              # no pairs: its set's biggest layout
            assert fit["related-RedguardRace-F-A"][2] == ["RedguardRace_F_A"]       # its own vanilla faces too
            assert "BretonRace_F_A" not in report and "NordRace_F_B" not in report  # no layouts made up
            assert "KhajiitRace_F" not in mg and "KhajiitRace_F_C" not in report   # Argonian heads aren't Khajiit's
            assert "ArgonianRace_M" not in mg and "KhajiitRace_M" not in mg       # no beast men: no layout to use
            assert mg["ReachmanRace_M"] == "related-ReachmanRace-M-A"
            reach = fit["related-ReachmanRace-M-A"]
            assert reach[1] == ["NordRace_M_A", "ReachmanRace_M_A"] and reach[3] == {"NordRace": 28 / 34}
            assert report["related-ReachmanRace-M-A"]["lenders"] == ["NordRace"]
            nord = report["related-NordRace-M-A"]                 # 34 human pairs are too few: every set lends
            assert mg["NordRace_M"] == "related-NordRace-M-A" and nord["widened"] and nord["related"] == "human"
            assert fit["related-NordRace-M-A"][3] == {"ReachmanRace": 0.5}
            assert mg["BretonRace_M"] == "related-BretonRace-M-A"                 # widened onto the human layout

            fitted.clear()                            # a human-only corpus: elf women's set has no pairs at all
            src = Path(d) / "work" / "pairs"
            src.mkdir(parents=True), (src.parent / "vanilla").mkdir()
            for g, n in (("NordRace_F_A", 50), ("ImperialRace_F_A", 5)):
                np.savez(src / f"{g}.npz", ids=np.arange(n))
            np.savez(src.parent / "vanilla" / "HighElfRace_F_A.npz", ids=np.arange(3))   # their vanilla heads: A
            elves = {"human": ["NordRace", "ImperialRace"], "elf": ["HighElfRace", "WoodElfRace"]}
            alone = {"NordRace_F_A": {"pairs": 50, "best": "delta"}}
            said = []
            import builtins
            real_print, builtins.print = builtins.print, lambda *a, **k: said.append(" ".join(map(str, a)))
            try:
                ms.borrow_related(elves, src, src, alone, {}, 40)
            finally:
                builtins.print = real_print
            he = alone["related-HighElfRace-F-A"]
            assert he["widened"] and he["lender_weight"] == 1.0
            fit_he = next(f for f in fitted if f[0] == "related-HighElfRace-F-A")
            assert fit_he[2] == ["HighElfRace_F_A"] and fit_he[1] == ["ImperialRace_F_A", "NordRace_F_A"]
            assert "WoodElfRace_F" not in mapped_groups(alone)                    # no vanilla heads, no set layout
            assert any(s.startswith("WoodElfRace (F)") and "no vanilla heads" in s for s in said), said

            ms.forget_borrowing(report)                                            # [related] taken out later
            assert not any(v.get("related") for v in report.values())
            assert "RedguardRace_F_A" not in report and "mapping" not in report["ImperialRace_F_A"]
            assert report["NordRace_F_A"] == {"pairs": 50, "best": "delta"}
    finally:
        ms._fit_pooled = real


def test_group_size_floor():
    from types import SimpleNamespace

    from integrum.corpus import min_group_size
    for bad in (5, 9):
        try:
            min_group_size(SimpleNamespace(min_group_size=bad), None)
        except SystemExit as e:
            assert "10" in str(e)
        else:
            raise AssertionError(bad)
    assert min_group_size(SimpleNamespace(min_group_size=10), None) == 10


def test_lender_weight_rule():
    from integrum.corpus import lender_weight
    assert lender_weight(25, 302, 40) == 0.5                   # plenty: lent pairs count half
    assert abs(lender_weight(5, 50, 40) - 0.7) < 1e-12         # 5 + 0.5 x 50 = 30 < 40: raised to reach 40
    assert lender_weight(5, 30, 40) == 1.0                     # even at full weight short: never above 1
    assert lender_weight(0, 80, 40) == 1.0 and lender_weight(10, 0, 40) == 1.0   # nothing of their own / nothing lent


def test_weighted_fit_counts_a_pair_like_copies_of_it():
    V, O, weight, mods = data(n=60)
    w = np.where(np.arange(60) < 20, 2.0, 1.0)                 # the first 20 pairs count twice
    rep = np.concatenate([np.arange(60), np.arange(20)])        # ... as if they were there twice
    a = FaceMapping.fit(O, "w", numeric={"weight": weight}, categories={"mod": mods}, alpha=1e-9, weights=w)
    b = FaceMapping.fit(O[rep], "d", numeric={"weight": weight[rep]}, categories={"mod": mods[rep]}, alpha=1e-9)
    for i in (0, 30, 59):
        assert np.allclose(a.predict(weight=weight[i], mod=mods[i]), b.predict(weight=weight[i], mod=mods[i]),
                           atol=1e-6)
    plain = FaceMapping.fit(O, "p", numeric={"weight": weight}, categories={"mod": mods}, alpha=1.0)
    ones = FaceMapping.fit(O, "o", numeric={"weight": weight}, categories={"mod": mods}, alpha=1.0,
                           weights=np.full(60, 3.0))
    assert np.allclose(plain.predict(weight=40, mod="A"), ones.predict(weight=40, mod="A"))
    cv1 = cross_validate(V, O, {"weight": weight}, {"mod": mods}, alphas=(1, 10), folds=3, workers=1)
    cv2 = cross_validate(V, O, {"weight": weight}, {"mod": mods}, alphas=(1, 10), folds=3, workers=1,
                         weights=np.ones(60))
    assert cv1["variants"] == cv2["variants"] and cv1["refs"] == cv2["refs"]
    try:
        FaceMapping.fit(O, "x", weights=np.zeros(60))
    except ValueError:
        pass
    else:
        raise AssertionError("all-zero weights must be refused")


def test_restyle_keeps_identity_and_takes_the_corpus_style():
    """A corpus whose authors draw faces more varied than Bethesda, along some directions more than others, and
    unrelated to the vanilla faces: the restyle keeps every NPC's place among the others, takes the corpus's mean and
    spread, and at strength 0 is delta exactly."""
    rng = np.random.default_rng(7)
    d, n, m = 90, 40, 160
    basis = rng.normal(size=(10, d))
    Vall = rng.normal(size=(m, 10)) @ basis + 5
    V = Vall[:n]
    stretch = np.diag(np.linspace(0.8, 2.5, 10))
    O = (rng.normal(size=(n, 10)) @ stretch) @ basis + 7                      # new faces, more varied
    mods = np.where(np.arange(n) < 25, "A", "B")
    O[mods == "B"] += 0.4
    mp = FaceMapping.restyled("g", V, O, Vall, mods=mods)
    new = Vall[n:]
    G = np.array([mp.predict(v) for v in new])
    G0 = np.array([mp.predict(v, strength=0.0) for v in new])
    delta = new + (O - V).mean(axis=0)
    assert np.allclose(G0, delta)                                              # strength 0: own face + the change

    def dist(X):
        X = X - X.mean(axis=0)
        return np.linalg.norm(X[:, None] - X[None], axis=2)[np.triu_indices(len(X), 1)]
    assert np.corrcoef(dist(new), dist(G))[0, 1] > 0.95                         # every NPC still itself
    spread = lambda X: np.linalg.norm(X - X.mean(axis=0), axis=1).mean()       # noqa: E731
    assert spread(G) > spread(new) * 1.2                                        # widened toward the corpus's
    assert abs(spread(G) / spread(O) - 1) < 0.35
    assert np.linalg.norm(G.mean(axis=0) - O.mean(axis=0)) < np.linalg.norm(new.mean(axis=0) - O.mean(axis=0)) / 2
    a, b = mp.predict(new[0], mod="A"), mp.predict(new[0], mod="B")
    assert np.linalg.norm(b - a) > 0.1                                          # a mod's own style is there
    with tempfile.TemporaryDirectory() as t:
        mp.save(Path(t) / "r.npz")
        m2 = FaceMapping.load(Path(t) / "r.npz")
    assert m2.restyle and m2.own_face and m2.keeps_own and m2.detail(rng) == 0.0
    assert np.allclose(m2.predict(new[3], mod="B"), mp.predict(new[3], mod="B"), atol=1e-3)
    try:
        mp.predict(None)
    except ValueError:
        pass
    else:
        raise AssertionError("a restyle mapping must refuse to predict without the NPC's face")


def test_restyle_keeps_races_apart():
    """Two races in one mapping: each NPC is measured from its own race's average face, so a race's look is not
    taken for the NPC's own and exaggerated."""
    rng = np.random.default_rng(8)
    d = 60
    basis = rng.normal(size=(6, d))
    elf_look = rng.normal(size=d) * 3
    Vh = rng.normal(size=(50, 6)) @ basis
    Ve = rng.normal(size=(50, 6)) @ basis + elf_look
    Vall = np.vstack([Vh, Ve])
    races_all = np.array(["Human"] * 50 + ["Elf"] * 50)
    pick = np.r_[0:20, 50:70]
    V, races = Vall[pick], races_all[pick]
    O = V + 1.0 + rng.normal(size=V.shape) * 0.5
    mp = FaceMapping.restyled("pool", V, O, Vall, races=races, all_races=races_all)
    elf = np.array([mp.predict(v, race="Elf") for v in Ve[20:]])
    assert np.linalg.norm(elf.mean(axis=0) - (Ve[20:].mean(axis=0) + 1.0)) < 1.0   # the elves where they were
    assert 0.7 < mp.rs_scale < 1.5 and sorted(mp.rs_races) == ["Elf", "Human"]     # few faces: no blow-up


def test_restyle_reads_faces_through_the_vanilla_span_and_keeps_fine_detail():
    """A head off the span of the vanilla faces (a mod's FaceGen head on another base mesh) is drawn from its part in
    that span, so the vanilla-to-corpus change isn't added onto a shape no vanilla face has; with the head's
    triangles, only the smooth sculpt is rescaled and the fine surface detail is kept as it is."""
    rng = np.random.default_rng(9)
    nv = 30                                                  # a strip of vertices, each joined to its neighbours
    d = nv * 3
    tris = np.array([[i, i + 1, i + 2] for i in range(nv - 2)])
    smooth = np.array([np.sin(np.linspace(0, np.pi * (j + 1) / 2, nv)) for j in range(4)])   # slow shapes
    basis = np.repeat(smooth, 3, axis=1) * np.tile([1.0, 0.5, 0.2], nv)
    Vall = rng.normal(size=(120, 4)) @ basis + 2
    V = Vall[:40]
    O = V * 1.0 + rng.normal(size=(40, 4)) @ basis * 0.8 + 0.3
    mp = FaceMapping.restyled("g", V, O, Vall, tris=tris)
    v = Vall[50]
    off = np.zeros(d)
    off[3 * 10:3 * 10 + 3] = [0.0, 0.0, 2.0]                 # a spike: its part no vanilla face has
    q = np.linalg.qr(basis.T)[0]
    off -= q @ (q.T @ off)
    assert np.allclose(mp.predict(v + off), mp.predict(v), atol=1e-6)
    fine = np.tile([0.0, 0.0, 0.1], nv) * np.repeat((-1.0) ** np.arange(nv), 3)
    Vf = Vall + rng.normal(size=(len(Vall), 1)) * fine                   # the vanilla faces vary in that detail too
    parted, whole = FaceMapping.restyled("g", Vf[:40], O, Vf, tris=tris), FaceMapping.restyled("g", Vf[:40], O, Vf)
    gap = [np.abs((m.predict(Vf[50] + fine) - m.predict(Vf[50])) - fine).max() for m in (parted, whole)]
    assert parted.rs_scale > 1.1 and gap[0] < 0.2 * gap[1], gap             # the detail kept, not rescaled
    with tempfile.TemporaryDirectory() as t:
        mp.save(Path(t) / "s.npz")
        m3 = FaceMapping.load(Path(t) / "s.npz")
    assert m3.rs_B is not None and m3.rs_smooth == mp.rs_smooth
    assert np.allclose(m3.predict(v + off), mp.predict(v), atol=1e-3)


def test_restyle_unknown_race_and_pinned_vertices():
    """A race the mapping never saw (a mod race with no Bethesda heads) keeps its own face and gets the average change;
    vertices no face moves (a pinned seam) don't pull the overall scale to nothing."""
    rng = np.random.default_rng(10)
    d = 60
    basis = rng.normal(size=(5, d))
    basis[:, :30] = 0                                          # half the coordinates never move
    Vall = rng.normal(size=(80, 5)) @ basis
    races_all = np.array(["A"] * 40 + ["B"] * 40)
    pick = np.r_[0:20, 40:60]
    V, races = Vall[pick], races_all[pick]
    O = V * 1.5 + 0.3
    mp = FaceMapping.restyled("pool", V, O, Vall, races=races, all_races=races_all)
    assert 1.2 < mp.rs_scale < 1.8, mp.rs_scale
    vC = rng.normal(size=d) * 4                                # far off the races' span
    change = np.mean(mp.rs_d, axis=0)
    for strength in (0.0, 1.0):
        assert np.allclose(mp.predict(vC, race="C", strength=strength), vC + change)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
