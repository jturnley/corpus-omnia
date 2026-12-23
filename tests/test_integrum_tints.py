"""Face tints in the corpus's style: the pattern transfer, the DDS writer, the donor choice, and bake writing,
keeping and removing tints.

    python -I tests/test_integrum_tints.py
"""
import io
import json
import struct
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from integrum import tints  # noqa: E402


def _tint(bg, lips, size=64):
    img = np.empty((size, size, 3)); img[:] = bg
    y = int(size * 0.58)                                       # where the lips sit on the FaceGen layout
    img[y:y + max(2, size // 16), size // 2 - size // 10:size // 2 + size // 10] = lips
    return img


def test_make_tint_keeps_the_own_skin_tone_and_takes_the_donor_pattern():
    donor = _tint((100, 80, 70), (50, 20, 20))
    own = _tint((200, 180, 170), (10, 10, 10), size=32)               # the own lips don't matter, the tone does
    new = tints.make_tint(own, donor, 64).astype(float)
    assert np.allclose(new[0, 0], (200, 180, 170), atol=1)
    assert np.allclose(new[38, 31], np.array((50, 20, 20)) / (100, 80, 70) * (200, 180, 170), atol=1)
    assert np.allclose(tints.background(donor), (100, 80, 70))
    assert tints.tint_size((2048, 2048, 3)) == 1024 and tints.tint_size((256, 256, 3)) == 512
    assert tints.tint_rel("Skyrim.esm:01338B") == \
        "textures\\actors\\character\\facegendata\\facetint\\skyrim.esm\\0001338b.dds"


def test_dds_has_a_full_mip_chain_and_reads_back():
    y, x = np.mgrid[0:512, 0:512]
    img = np.stack([x / 2, y / 2, np.full_like(x, 128.0)], -1).astype(np.uint8)
    data = tints.dds_bytes(img)
    assert data[:4] == b"DDS " and data[84:88] == b"DXT1"
    mips = struct.unpack_from("<I", data, 28)[0]
    assert mips == 8                                                 # 512 down to 4
    assert len(data) == 128 + sum(max(1, (512 >> i) // 4) ** 2 * 8 for i in range(mips))
    back = np.asarray(Image.open(io.BytesIO(data)).convert("RGB")).astype(int)
    assert back.shape == (512, 512, 3) and np.abs(back - img).mean() < 3


def test_donor_pools_borrow_from_related_races_and_pick_is_stable():
    found = {"NordRace_F": [(f"S.esm:00000{i}", f"n{i}") for i in range(4)],
             "BretonRace_F": [("S.esm:000010", "b0")],
             "ImperialRace_F": [("S.esm:000020", "i0"), ("S.esm:000021", "i1")]}
    related = {"human": ["NordRace", "BretonRace", "ImperialRace"]}
    kinds = {"n0": tints.PAINTED, "i0": tints.PAINTED, "i1": tints.PAINTED}
    pools = tints.donor_pools(found, related, kinds)
    P, Q = tints.PLAIN, tints.PAINTED
    assert pools["NordRace_F"][P] == found["NordRace_F"][1:]               # three plain of its own
    assert [x[1] for x in pools["NordRace_F"][Q]] == ["n0", "i0", "i1"]   # one painted: borrows the set's painted
    assert len(pools["BretonRace_F"][P]) == 4 and len(pools["BretonRace_F"][Q]) == 3
    assert "NordRace_M" not in pools                                       # nothing for the men
    alone = tints.donor_pools({"OrcRace_F": [("S.esm:000030", "o0")]}, {}, {})
    assert alone["OrcRace_F"][P] == alone["OrcRace_F"][Q] == [("S.esm:000030", "o0")]
    plain = pools["NordRace_F"][P]
    a = tints.pick(plain, "Skyrim.esm:0A0001")
    assert a == tints.pick(plain, "Skyrim.esm:0A0001")
    picks = {tints.pick(plain, f"Skyrim.esm:0A{i:04X}") for i in range(40)}
    assert len(picks) == 3                                                  # every donor gets used


def test_paint_is_told_from_makeup():
    plain = _tint((180, 160, 150), (90, 30, 30), size=256)                   # lips only
    plain[70:100, 70:110] = (170, 140, 140)                                   # and soft eye shadow
    painted = plain.copy()
    painted[120:200, 40:60] = (20, 20, 20)                                    # a war-paint stripe down a cheek
    freckles = plain.copy()
    rng = np.random.default_rng(1)
    for y, x in rng.integers(20, 236, size=(60, 2)):
        freckles[y, x] = (60, 40, 30)                                         # single dark dots
    blush = plain.copy()
    blush[80:120, 50:100] = (190, 140, 135)                                   # soft pink blush: keeps red
    tattoo = plain.copy()
    tattoo[150:214, 60:62] = (40, 60, 120)                                    # a thin blue line
    for k in (tints.own_kind, tints.donor_kind):
        assert k(plain) == k(freckles) == k(blush) == tints.PLAIN, k
        assert k(painted) == tints.PAINTED, k
    assert tints.donor_kind(tattoo) == tints.PAINTED                         # donors: any bold mark is paint
    assert tints.own_kind(tattoo) == tints.PLAIN                             # an NPC's own: only clear paint
    pools = tints.donor_pools({"OrcRace_F": [("S.esm:000030", "o0")]}, {}, {"o0": tints.PAINTED})
    assert pools["OrcRace_F"][tints.PLAIN] == []                             # a plain NPC never gets paint
    with tempfile.TemporaryDirectory() as d:
        own = Path(d) / "own.dds"
        _save(own, plain)
        got = tints.write_tint("S.esm:0A0009", own, pools["OrcRace_F"], Path(d) / "new.dds")
        assert got == (None, None, tints.PLAIN) and not (Path(d) / "new.dds").exists()
        _save(Path(d) / "o0.dds", painted)
        pools = {tints.PLAIN: [], tints.PAINTED: [("S.esm:000030", Path(d) / "o0.dds")]}
        got = tints.write_tint("S.esm:0A0009", own, pools, Path(d) / "new.dds", kind=tints.PAINTED)
        assert got[2] == tints.PAINTED and (Path(d) / "new.dds").is_file()  # the record's kind wins over the image
    assert tints.record_kind(None) is None and tints.record_kind(0.0) == tints.PLAIN
    assert tints.record_kind(tints.PAINT_LAYER) == tints.PAINTED and tints.record_kind(0.1) == tints.PLAIN


def rec_kind(work, form):
    rs = json.loads((Path(work) / "bake.json").read_text(encoding="utf-8"))["results"]
    return next(r for r in rs if r["form"] == form).get("tint_kind")


def _save(path, img):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.asarray(img, dtype=np.uint8)).save(path, "DDS", pixel_format="DXT1")


def test_bake_writes_keeps_and_removes_tints():
    import integrum.bake as bk
    made = []

    def fake_bake_one(src, dst, verts, textures=None):
        made.append(Path(dst).stem)
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        Path(dst).write_bytes(b"head")
        return {"head": "h"}

    with tempfile.TemporaryDirectory() as d:
        work = Path(d) / "work"
        mods = Path(d) / "mods"
        (work / "generate").mkdir(parents=True)
        (work / "corpus").mkdir()
        corpus_forms = [f"Skyrim.esm:00{0x100 + i:04X}" for i in range(3)]
        np.savez(work / "corpus" / "NordRace_F_L.npz", ids=np.array(corpus_forms), mods=np.array(["Overhaul"] * 3))
        for i, f in enumerate(corpus_forms):
            _save(mods / "Overhaul" / tints.tint_rel(f).replace("\\", "/"), _tint((90 + i, 80, 70), (40, 20, 20)))
        own = {}
        for f in ("Skyrim.esm:0A0001", "Skyrim.esm:0A0002", "Skyrim.esm:0A0003"):
            own[f] = mods / "Vanilla" / tints.tint_rel(f).replace("\\", "/")
            _save(own[f], _tint((200, 180, 170), (150, 0, 0)))
        out = mods / "Corpus Integrum Output"
        src = Path(d) / "src.nif"
        src.write_bytes(b"nif")

        class Game:
            mods_dir = mods
            game_data = None
            enabled_roots = []

            def generated_outputs(self, markers):
                return []

            def copies(self, rel, skip=(), archives=False):
                assert "Corpus Integrum Output" in skip
                hit = [p for p in own.values() if str(p).endswith(rel.replace("\\", "/").split("/")[-1])]
                return [("Vanilla", hit[0])] if hit else []

        def gen(targets):
            ts = []
            for f, extra in targets:
                v = work / "generate" / f"{f[-6:]}.npy"
                np.save(v, np.zeros((3, 3), np.float32))
                ts.append({"form": f, "file": f"meshes\\facegeom\\skyrim.esm\\{f[-6:]}.nif", "verts": v.name,
                           "src": str(src), "group": "NordRace_F", **extra})
            (work / "generate" / "generate.json").write_text(json.dumps({"targets": ts}), encoding="utf-8")

        real = bk.bake_one, bk._game, bk.hph
        bk.bake_one, bk._game, bk.hph = fake_bake_one, (lambda args: Game()), (lambda name: None)
        try:
            args = SimpleNamespace(work=work, out=str(out), workers=1, rebuild_all=False, mo2=None, data=None,
                                   profile=None, tints="corpus")
            gen([("Skyrim.esm:0A0001", {}), ("Skyrim.esm:0A0002", {"vampire": True}),
                 ("Skyrim.esm:0A0003", {})])
            bk.run(args)
            t1 = out / tints.tint_rel("Skyrim.esm:0A0001").replace("\\", "/")
            assert t1.is_file() and not (out / tints.tint_rel("Skyrim.esm:0A0002").replace("\\", "/")).exists()
            img = tints.read_image(t1)
            assert rec_kind(work, "Skyrim.esm:0A0001") == tints.PLAIN
            assert np.allclose(img[0, 0], (200, 180, 170), atol=6)                # its own skin tone
            assert img.shape == (512, 512, 3)
            rec = {r["form"]: r for r in json.loads((work / "bake.json").read_text(encoding="utf-8"))["results"]}
            assert rec["Skyrim.esm:0A0001"]["tint_stamp"] and "tint_file" not in rec["Skyrim.esm:0A0002"]

            made.clear()
            bk.run(args)
            assert made == []                                                       # nothing changed

            t1.write_bytes(b"edited")                                              # the tint changed on disk
            bk.run(args)
            assert made == ["0A0001"] and t1.read_bytes() != b"edited"

            made.clear()
            painted = _tint((60, 40, 30), (150, 0, 0))
            painted[40:56, 4:30] = (250, 250, 250)                                  # its own tint changed: painted
            _save(own["Skyrim.esm:0A0003"], painted)
            bk.run(args)
            assert made == ["0A0003"] and rec_kind(work, "Skyrim.esm:0A0003") == tints.PAINTED
            assert (work / "tints" / "kinds.json").is_file()

            made.clear()
            bk.run(SimpleNamespace(**{**vars(args), "tints": "own"}))              # tints off: they go
            assert made == ["0A0001", "0A0003"] and not t1.exists()
            assert (out / "meshes" / "facegeom" / "skyrim.esm" / "0A0001.nif").is_file()

            bk.run(args)
            gen([("Skyrim.esm:0A0003", {})])                                         # 0A0001 no longer a target
            bk.run(args)
            assert not t1.exists() and (out / tints.tint_rel("Skyrim.esm:0A0003").replace("\\", "/")).is_file()

            gen([("Skyrim.esm:000100", {})])                                         # a corpus NPC keeps its own
            bk.run(args)
            assert not (out / tints.tint_rel("Skyrim.esm:000100").replace("\\", "/")).exists()
        finally:
            bk.bake_one, bk._game, bk.hph = real


def test_bake_tint_edge_cases_keep_heads_and_stay_incremental():
    """Review findings: a plain NPC with only painted donors, an unreadable donor, an unreadable own tint, a pack NPC,
    sizes."""
    import integrum.bake as bk
    from integrum.corpus import SETTINGS
    made = []

    def fake_bake_one(src, dst, verts, textures=None):
        made.append(Path(dst).stem)
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        Path(dst).write_bytes(b"head")
        return {"head": "h"}

    assert tints.tint_size((730, 730, 3)) == 512 and tints.tint_size((1024, 2048, 3)) == 1024
    with tempfile.TemporaryDirectory() as d:
        work, mods = Path(d) / "work", Path(d) / "mods"
        (work / "generate").mkdir(parents=True)
        (work / "corpus").mkdir()
        painted_bg = _tint((90, 80, 70), (40, 20, 20), size=256)
        painted_bg[150:214, 20:60] = (250, 250, 250)                              # white paint on the cheek
        nord = [f"Skyrim.esm:00{0x100 + i:04X}" for i in range(3)]               # Nord women: painted only
        orc = [f"Skyrim.esm:00{0x200 + i:04X}" for i in range(4)]                # Orc women: plain, one unreadable
        pack = "Skyrim.esm:000300"                                               # a pack's NPC
        pack_dir = Path(d) / "download" / "Data"
        np.savez(work / "corpus" / "NordRace_F_L.npz", ids=np.array(nord), mods=np.array(["Overhaul"] * 3),
                 paths=np.array([""] * 3))
        np.savez(work / "corpus" / "OrcRace_F_L.npz", ids=np.array(orc + [pack]),
                 mods=np.array(["Overhaul"] * 4 + ["Pack"]),
                 paths=np.array([""] * 4 + [str(pack_dir / "meshes" / "actors" / "x.nif")]))
        (work / "corpus" / SETTINGS).write_text(json.dumps({"related": {}, "packs": {"Pack": str(pack_dir)}}),
                                                encoding="utf-8")
        for f in nord:
            _save(mods / "Overhaul" / tints.tint_rel(f).replace("\\", "/"), painted_bg)
        for i, f in enumerate(orc):
            q = mods / "Overhaul" / tints.tint_rel(f).replace("\\", "/")
            _save(q, _tint((70 + i, 90, 60), (30, 30, 30)))
            if i == 0:
                q.write_bytes(b"")                                                 # unreadable
        _save(pack_dir / tints.tint_rel(pack).replace("\\", "/"), _tint((10, 200, 10), (0, 0, 200)))
        own = {}
        for f in ("Skyrim.esm:0A0001", "Skyrim.esm:0A0002", "Skyrim.esm:0A0003", pack):
            own[f] = mods / "Vanilla" / tints.tint_rel(f).replace("\\", "/")
            _save(own[f], _tint((200, 180, 170), (150, 0, 0)))
        own["Skyrim.esm:0A0003"].write_bytes(b"not a dds")                          # its own tint is unreadable
        out = mods / "Corpus Integrum Output"
        src = Path(d) / "src.nif"
        src.write_bytes(b"nif")

        class Game:
            mods_dir = mods
            game_data = None
            enabled_roots = []

            def generated_outputs(self, markers):
                return []

            def copies(self, rel, skip=(), archives=False):
                name = rel.split("\\")[-1]
                hit = [q for q in own.values() if q.name == name]
                return [("Vanilla", hit[0])] if hit else []

        ts = []
        for f, grp in (("Skyrim.esm:0A0001", "NordRace_F"), ("Skyrim.esm:0A0002", "OrcRace_F"),
                       ("Skyrim.esm:0A0003", "OrcRace_F"), (pack, "OrcRace_F")):
            v = work / "generate" / f"{f[-6:]}.npy"
            np.save(v, np.zeros((3, 3), np.float32))
            ts.append({"form": f, "file": f"meshes\\facegeom\\skyrim.esm\\{f[-6:]}.nif", "verts": v.name,
                       "src": str(src), "group": grp})
        (work / "generate" / "generate.json").write_text(json.dumps({"targets": ts}), encoding="utf-8")
        real = bk.bake_one, bk._game, bk.hph
        bk.bake_one, bk._game, bk.hph = fake_bake_one, (lambda args: Game()), (lambda name: None)
        try:
            args = SimpleNamespace(work=work, out=str(out), workers=1, rebuild_all=False, mo2=None, data=None,
                                   profile=None, tints="corpus")
            bk.run(args)
            rec = {r["form"]: r for r in json.loads((work / "bake.json").read_text(encoding="utf-8"))["results"]}
            assert all("error" not in r for r in rec.values()), rec                 # every head baked
            nord_rec = rec["Skyrim.esm:0A0001"]
            assert nord_rec["tint_kind"] == tints.PLAIN and "tint_file" not in nord_rec   # no paint for a plain NPC
            assert rec["Skyrim.esm:0A0002"]["tint_file"]
            bad = mods / "Overhaul" / tints.tint_rel(orc[0]).replace("\\", "/")
            assert rec["Skyrim.esm:0A0002"]["tint_donor"] != str(bad)              # the unreadable donor isn't used
            assert rec["Skyrim.esm:0A0003"]["tint_error"] and "tint_file" not in rec["Skyrim.esm:0A0003"]
            assert rec[pack]["tint_donor"] == str(pack_dir / tints.tint_rel(pack).replace("\\", "/"))
            kinds = json.loads((work / "tints" / "kinds.json").read_text(encoding="utf-8"))["kinds"]
            assert bk.UNREADABLE in kinds.values()

            made.clear()
            bk.run(args)
            assert made == []                                                       # all kept, edge cases too
        finally:
            bk.bake_one, bk._game, bk.hph = real


def test_eye_sockets_are_shaded_dark_on_the_own_skin_tone():
    """The skin inside an eye socket (bake.eye_sockets) is marked in the tint by its UVs and shaded as a shadow of the
    NPC's own skin tone; the rest keeps the donor's pattern."""
    from integrum.bake import eye_sockets
    own, donor = _tint((180, 150, 140), (120, 40, 40)), _tint((200, 200, 200), (90, 30, 30))
    uvs = np.array([[0.30, 0.30], [0.40, 0.30], [0.35, 0.36], [0.7, 0.7], [0.9, 0.7], [0.8, 0.9]])
    tris = np.array([[0, 1, 2], [3, 4, 5]])
    m = tints.socket_mask(uvs, tris, np.array([1.0, 1.0, 1.0, 0.0, 0.0, 0.0]), 256)
    assert m[int(0.32 * 256), int(0.35 * 256)] > 0.95 and m[int(0.8 * 256), int(0.8 * 256)] < 0.01
    img = tints.make_tint(own, donor, 256, m)
    shade = np.array(tints.background(own)) * tints.SOCKET_SHADE
    assert np.abs(img[int(0.32 * 256), int(0.35 * 256)] - shade).max() <= 2
    plain = tints.make_tint(own, donor, 256)
    assert np.array_equal(img[200:, 200:], plain[200:, 200:])          # away from the socket, unchanged
    # a flat face at y = 0 with a shallow pit behind an eye: the pit's floor is socket, the face around it isn't
    g = np.linspace(-2, 2, 21)
    X, Z = np.meshgrid(g, g)
    Y = np.where(X * X + Z * Z < 1.0, -0.35, 0.0)
    H = np.c_[X.ravel(), Y.ravel(), Z.ravel()]
    q = np.arange(21 * 21).reshape(21, 21)
    T = np.concatenate([np.c_[q[:-1, :-1].ravel(), q[1:, :-1].ravel(), q[:-1, 1:].ravel()],
                        np.c_[q[1:, :-1].ravel(), q[1:, 1:].ravel(), q[:-1, 1:].ravel()]])
    t = np.linspace(0, 2 * np.pi, 13)[:-1]
    ring = np.c_[np.cos(t) * 1.2, np.full(12, -0.2), np.sin(t) * 1.2]
    eye = np.r_[ring, [[0.0, 0.1, 0.0]]]
    etris = np.array([[12, i, (i + 1) % 12] for i in range(12)])
    w = eye_sockets(H, T, [(eye + [0.01, 0, 0], etris)])
    pit = (X.ravel() ** 2 + Z.ravel() ** 2 < 0.5)
    assert w[pit].mean() > 0.5 and w[~pit & (np.abs(Y.ravel()) < 1e-9) & (X.ravel() ** 2 + Z.ravel() ** 2 > 2.0)].max() == 0

def test_a_data_folder_is_never_passed_over_for_its_ube_heads():
    from integrum import bake as bk, tints as T
    from integrum.shared import hph
    gf = hph("gamefiles")
    real = (T.corpus_tints, bk._donor_kinds)
    with tempfile.TemporaryDirectory() as d:
        g = SimpleNamespace(mods_dir=None, enabled_roots=[(gf.PLAIN_DATA, Path(d))],
                            generated_outputs=lambda m: [gf.PLAIN_DATA])
        T.corpus_tints, bk._donor_kinds = (lambda *a: ({}, set(), {})), (lambda *a: {})
        try:
            plan = bk._tint_plan(Path(d), g, Path(d) / "out", ube_mods=[gf.PLAIN_DATA, "My UBE"])
        finally:
            T.corpus_tints, bk._donor_kinds = real
    assert plan["skip"] == ("My UBE",), plan["skip"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
