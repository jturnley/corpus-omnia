"""heads.py helpers that need no game files or PyNifly.

    python -I tests/test_heads.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import heads  # noqa: E402


def test_eye_uv_weights_are_full_in_the_eyes_and_fade_out():
    (cx, cz), (hx, hz) = heads.EYE_UV_ZONE
    verts = np.array([
        (-cx, 6.0, cz),                                     # left eye: full
        (cx, 6.0, cz),                                      # right eye: full (the rule is the same on both sides)
        (-(cx + hx + heads.EYE_UV_FADE / 2), 6.0, cz),      # halfway through the fade
        (-(cx + hx + heads.EYE_UV_FADE * 2), 6.0, cz),      # past it
        (-cx, 6.0, cz + hz + heads.EYE_UV_FADE * 2),        # well above the eye
        (-cx, 2.0, cz),                                     # the back of the head
        (-cx, 6.0, cz),                                     # off HPH's surface
        (-cx, 6.0, cz),                                     # another UV island
    ])
    uvs = np.full((len(verts), 2), 0.5)
    ref = uvs + (0.006, 0.0)
    ref[-1] = uvs[-1] + (0.05, 0.0)
    dist = np.zeros(len(verts))
    dist[-2] = 0.1
    w = heads.eye_uv_weights(verts, uvs, ref, dist)
    assert np.allclose(w, [1, 1, 0.5, 0, 0, 0, 0, 0])


def test_uv_area_sign_shows_a_turned_triangle():
    tris = np.array([[0, 1, 2]])
    uvs = np.array([(0, 0), (1, 0), (0, 1)], float)
    assert heads._uv_area(uvs, tris)[0] > 0
    assert heads._uv_area(uvs[[0, 2, 1]], tris)[0] < 0



def _grid(n=12, y=0.0):
    xs = np.linspace(-3, 3, n)
    verts = np.array([(x, y, z) for z in xs for x in xs], float)
    tris = []
    for i in range(n - 1):
        for j in range(n - 1):
            a = i * n + j
            tris += [(a, a + 1, a + n), (a + 1, a + n + 1, a + n)]
    return verts, tris



def test_vanilla_fit_brings_the_vanilla_head_into_hph_plus_frame():
    """The game's femalehead.nif keeps its vertices in head-bone space, GT - Softbody's copy in model space like HPH+;
    the fit must come out the same from either (it used to take the vertices as they were, 120 units off)."""
    from types import SimpleNamespace
    th, ph = np.meshgrid(np.linspace(0.2, np.pi - 0.2, 12), np.linspace(0, 2 * np.pi, 24, endpoint=False),
                         indexing="ij")
    box = np.stack([np.sin(th) * np.cos(ph), np.sin(th) * np.sin(ph), np.cos(th)], -1).reshape(-1, 3) * 5
    tris = [t for i in range(11) for j in range(24) for t in
            ([i * 24 + j, i * 24 + (j + 1) % 24, (i + 1) * 24 + j],
             [i * 24 + (j + 1) % 24, (i + 1) * 24 + (j + 1) % 24, (i + 1) * 24 + j])]
    up = np.array([0.0, 0.0, 120.0])
    hp = SimpleNamespace(P=box * 1.002 + up, tris=tris, frame="hphp")
    shapes = {"bone": SimpleNamespace(verts=box, tris=tris, uvs=None, x=np.zeros(3)),
              "model": SimpleNamespace(verts=box + up, tris=tris, uvs=None, x=-up), "hphp": None}
    real = heads.pynifly, heads._bone_xf

    class Xf:
        def __init__(self, t):
            self.t = t

        def to_bone(self, v):
            return np.asarray(v) + self.t

        def from_bone(self, b):
            return np.asarray(b) - self.t
    heads.pynifly = SimpleNamespace(NifFile=lambda path: SimpleNamespace(shapes=[shapes[path]]))
    heads._bone_xf = lambda s: Xf(-up) if s == "hphp" else Xf(s.x)
    try:
        fits = [heads.VanillaFit(name, hp) for name in ("bone", "model")]
    finally:
        heads.pynifly, heads._bone_xf = real
    for f in fits:
        assert np.allclose(f.topology.verts, box + up)            # where HPH+ is
        assert np.median(f.dist) < 0.05
    assert np.allclose(fits[0].sculpt(box + up, fits[0].topology.verts), hp.P)   # no sculpt: HPH+ as it is


def test_cotr_fit_limits_decide_how_far_a_layout_may_lie():
    verts, tris = _grid()
    lip = [(v, 1.0) for v in range(len(verts)) if abs(verts[v, 0]) < 1.5 and abs(verts[v, 2]) < 1.5]
    head = [(v, 1.0) for v in range(len(verts)) if v not in {i for i, _ in lip}]
    ref = heads.Topology("ref", verts, tris, None, {"NPC Head [Head]": head, "Upper Lip Center": lip}, {}, [], "x.xml")
    other, _ = _grid(y=0.25)                    # the same face, a quarter unit in front
    assert not heads.CotrFit("women", other, tris, ref).ok
    fit = heads.CotrFit("men", other, tris, ref, limits=(0.35, 0.8))
    assert fit.ok and abs(fit.median - 0.25) < 1e-6
    assert fit.W[:, fit.bones.index("Upper Lip Center")].sum() == len(lip)


def _ball():
    """An open sphere of radius 5 (holes at both poles: the lower one is the neck edge), and its triangles."""
    th, ph = np.meshgrid(np.linspace(0.2, np.pi - 0.2, 12), np.linspace(0, 2 * np.pi, 24, endpoint=False),
                         indexing="ij")
    ball = np.stack([np.sin(th) * np.cos(ph), np.sin(th) * np.sin(ph), np.cos(th)], -1).reshape(-1, 3) * 5
    tris = [t for i in range(11) for j in range(24) for t in
            ([i * 24 + j, i * 24 + (j + 1) % 24, (i + 1) * 24 + j],
             [i * 24 + (j + 1) % 24, (i + 1) * 24 + (j + 1) % 24, (i + 1) * 24 + j])]
    return ball, tris


def test_ube_head_takes_the_sculpt_but_not_at_its_neck():
    from types import SimpleNamespace
    ball, tris = _ball()
    n = len(ball)
    lips = [v for v in range(n) if ball[v, 0] > 4]
    w = {"NPC Head [Head]": [(v, 0.5 if v in lips else 1.0) for v in range(n)],
         "Upper Lip Center": [(v, 0.5) for v in lips]}
    ube = SimpleNamespace(verts=ball * 1.01, tris=tris, uvs=[(0, 0)] * n, partitions=[], partition_tris=[],
                          normals=None, bone_weights=w, get_shape_skin_to_bone=lambda b: b)
    mouth = SimpleNamespace(verts=np.array([[4.0, 0.0, 0.0], [0.0, 0.0, -4.0]]))
    files = {"ube": SimpleNamespace(shapes=[ube], node_ids={},
                                    rootNode=SimpleNamespace(get_extra_data=lambda **kw: None)),
             "mouth": SimpleNamespace(shapes=[mouth])}
    hph = heads.Topology("HPH", ball, tris, None)
    real = heads.pynifly, heads._read_slot
    heads.pynifly = SimpleNamespace(NifFile=lambda path: files[path], NiNode=object)
    heads._read_slot = lambda nif, shape, i: f"textures\\ube\\{i}.dds"
    try:
        u = heads.UBEHead("ube", hph, "mouth")
    finally:
        heads.pynifly, heads._read_slot = real
    assert u.has_smp and u.smp_string == heads.UBE_XML_REL and u.head_name == heads.UBE_SHAPE
    assert 6 not in u.textures and u.textures[0] == "textures\\ube\\0.dds"     # the NPC's tint stays
    # without physics the lip bone's weights hang on the head bone
    assert set(u.native_w) == {"NPC Head [Head]"} and all(abs(x - 1) < 1e-9 for _, x in u.native_w["NPC Head [Head]"])
    assert np.allclose(u.sculpt(ball, ball), u.P)                       # no sculpt: UBE's head as it is
    moved = u.sculpt(ball + [0.0, 0.3, 0.0], ball)                      # the whole face 0.3 units sideways
    edge = np.flatnonzero(ball[:, 2] == ball[:, 2].min())
    assert np.allclose(moved[edge], u.P[edge])                          # the neck edge stays on UBE's body
    top = np.flatnonzero(ball[:, 2] > 0)
    assert np.allclose(moved[top] - u.P[top], [0.0, 0.3, 0.0])
    assert u.mouth_name == "00UBE_FemaleMouth"          # its head part's name, not its mesh's
    m = u.mouth_verts(moved)
    assert np.allclose(m[0], [4.0, 0.3, 0.0], atol=1e-6)               # the mouth follows its lips


def test_fits_made_without_init_still_sculpt():
    # the men's vanilla fit and Corpus Integrum's vanilla and COtR fits are made with VanillaFit.__new__
    fit = heads.VanillaFit.__new__(heads.VanillaFit)
    verts, tris = _grid()
    fit.hp = type("Hp", (), {"P": np.asarray(verts, dtype=float)})()
    fit.corner = np.arange(len(verts))[:, None].repeat(3, 1)
    fit.bary = np.full((len(verts), 3), 1 / 3)
    assert np.allclose(fit.sculpt(np.asarray(verts) + 1.0, verts), np.asarray(verts) + 1.0)


def test_ears_move_as_one_smooth_shape():
    # two sheets 0.2 apart at an ear: the front one is pulled up 2 units more than the back one's neighbour would be
    y, z = [a.ravel() for a in np.meshgrid(np.linspace(-1, 1, 21), np.linspace(-1, 1, 21))]
    src = np.concatenate([np.stack([np.full(441, x), y, z], 1) for x in (6.0, 6.2)])
    rng = np.random.default_rng(0)
    dst = np.concatenate([src[rng.permutation(882)[:300]] + [0.1, 0, 0], [[0.0, 0, 0], [-4.0, 0, 0]]])
    c = heads.EarCarry(src, dst)
    assert c.idx.tolist() == list(range(300))                          # nothing but the ears
    kept = np.full((302, 3), 7.0)
    affine = lambda p: 0.1 + 0.05 * p                                   # noqa: E731
    assert np.abs(c.apply(affine(src), kept)[:300] - affine(dst[:300])).max() < 0.03
    assert np.allclose(c.apply(np.ones_like(src), kept)[:300], 1.0) and np.allclose(c.apply(affine(src), kept)[300:], 7)
    torn = np.zeros_like(src)
    torn[:441, 2] = 2.0                                                 # the sheets part: the ear between doesn't
    got = c.apply(torn, kept)[:300, 2]
    assert got.std() < 0.3, got.std()
    assert len(heads.EarCarry(src, np.zeros((3, 3))).idx) == 0


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
