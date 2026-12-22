"""Corpus Translatum's UBE face tints (phase 4): an NPC's tint redrawn from the game's (and HPH's) layout onto UBE's,
through the surface point each pixel of UBE's layout lies on.

    python -I tests/test_translatum_ubetints.py
"""
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from translatum import ubetints  # noqa: E402

KEY = r"meshes\actors\character\facegendata\facegeom\skyrim.esm\0001a696.nif"


def grid(n, flip=False):
    """A flat square from (0, 0, 0) to (1, 1, 0) of n x n cells; its UVs are its x and y, or 1 - x and y."""
    xs = np.linspace(0, 1, n + 1)
    V = np.array([(x, y, 0.0) for y in xs for x in xs])
    T = []
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i
            T += [(a, a + 1, a + n + 1), (a + 1, a + n + 2, a + n + 1)]
    uv = V[:, :2].copy()
    if flip:
        uv[:, 0] = 1 - uv[:, 0]
    return V, np.array(T), uv


def test_paths():
    assert ubetints.tint_rel(KEY) == r"textures\actors\character\facegendata\facetint\skyrim.esm\0001a696.dds"
    assert ubetints.form_of(KEY) == "skyrim.esm:0001a696"
    assert [ubetints.side_for((s, s)) for s in (256, 512, 700, 1024, 4096)] == [512, 512, 512, 1024, 2048]


def test_each_pixel_takes_the_colour_at_its_surface_point():
    old_v, old_t, old_uv = grid(8)
    new_v, new_t, new_uv = grid(5, flip=True)           # the same surface, its layout mirrored left to right
    layout = ubetints.Layout(new_uv, new_t, new_v, old_v, old_t, old_uv)
    img = np.zeros((512, 512, 3))
    img[..., 0] = np.linspace(0, 255, 512)[None, :]     # red grows to the right in the old layout
    img[..., 1] = np.linspace(0, 255, 512)[:, None]     # green grows downwards
    out = layout.redraw(img).astype(float)
    assert out.shape == (512, 512, 3)
    assert np.abs(out[..., 0] - img[:, ::-1, 0]).max() <= 3      # mirrored
    assert np.abs(out[..., 1] - img[..., 1]).max() <= 3          # not moved up or down


def test_write_redraws_found_tints_and_notes_missing_ones():
    from PIL import Image
    from integrum import tints
    old_v, old_t, old_uv = grid(4)
    layout = ubetints.Layout(old_uv, old_t, old_v, old_v, old_t, old_uv)
    other = KEY.replace("0001a696", "0001a697")
    saved = tints.own_tint, tints.base_archives
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "src.png"
        Image.fromarray(np.full((512, 512, 3), 90, np.uint8)).save(src)
        tints.own_tint = lambda g, form, skip=(), base_bsas=None: str(src) if form.endswith("a696") else None
        tints.base_archives = lambda g: []
        try:
            results = {KEY: ("ok", "race 00UBE_NordRace"), other: ("ok", "")}
            lines = ubetints.write(None, d, [KEY, other], layout, results, dry_run=True)
            assert "1 face tint would be redrawn" in lines[0] and not (Path(d) / "textures").exists()
            assert results[KEY] == ("ok", "race 00UBE_NordRace")
            lines = ubetints.write(None, d, [KEY, other], layout, results, dry_run=False, workers=2)
            dst = Path(d) / ubetints.tint_rel(KEY)
            assert dst.is_file() and dst.read_bytes()[:4] == b"DDS "
            got = tints.read_image(dst)
            assert got.shape == (512, 512, 3) and abs(got.mean() - 90) < 3
            assert results[KEY][1] == "race 00UBE_NordRace; face tint redrawn for UBE"
            assert "no face tint" in results[other][1] and any("1 converted NPC has no" in x for x in lines)
        finally:
            tints.own_tint, tints.base_archives = saved


def test_each_map_is_made_once_however_many_threads_ask():
    from concurrent.futures import ThreadPoolExecutor
    v, t, uv = grid(4)
    layout, made = ubetints.Layout(uv, t, v, v, t, uv), []
    real = layout._make_warp
    layout._make_warp = lambda size: made.append(size) or real(size)
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda _: layout.warp(512), range(8)))
    assert made == [512]


def test_a_tint_in_a_format_pillow_cant_read_is_noted_not_fatal():
    from integrum import tints
    v, t, uv = grid(4)
    layout = ubetints.Layout(uv, t, v, v, t, uv)
    saved = tints.own_tint, tints.base_archives, tints.read_image

    def unreadable(path):
        raise NotImplementedError("Unimplemented DXGI format 72")
    tints.own_tint, tints.base_archives, tints.read_image = (lambda g, form, **kw: "x"), (lambda g: []), unreadable
    try:
        with tempfile.TemporaryDirectory() as d:
            results = {KEY: ("ok", "")}
            lines = ubetints.write(None, d, [KEY], layout, results, dry_run=False)
            assert "couldn't be redrawn" in results[KEY][1] and any("couldn't be read" in x for x in lines)
    finally:
        tints.own_tint, tints.base_archives, tints.read_image = saved


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
