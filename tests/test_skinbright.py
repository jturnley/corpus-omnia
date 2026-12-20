"""skinbright: which maps a skin pack has, one factor per pack, sex and part, hands following their body, the maps
scaled to the level with hue and alpha kept, and runs after the first redoing only what changed.

    python -I tests/test_skinbright.py
"""
import json
import os
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ddsblocks  # noqa: E402
import skinbright as sb  # noqa: E402

SIZE = 64
REF = {"female": 0.30, "male": 0.32}
RGB = np.array([1.0, 0.8, 0.72])          # a skin's hue; scaled to the brightness wanted


def _image(n, lum, seed=0, alpha=255):
    """A skin-like colour map whose 85th-percentile brightness is about `lum`, with a few dark spots."""
    rng = np.random.default_rng(seed)
    base = lum / float(RGB @ sb.LUMA) / (1 + 1.036 * 0.03)              # the noise's 85th percentile
    v = base * (1 + rng.normal(0, 0.03, (n, n)))
    img = np.clip(v[..., None] * RGB, 0, 1)
    img[: n // 8, : n // 8] *= 0.3                                       # a dark mark
    a = np.full((n, n, 1), alpha / 255.0)
    return np.clip(np.rint(np.concatenate([img, a], -1) * 255), 0, 255).astype(np.uint8)


def _dds(lum, fmt="bc7", seed=0, alpha=255):
    levels, n = [], SIZE
    while n >= 1:
        levels.append(_image(max(n, 4), lum, seed, alpha)[:n, :n] if n >= 4 else _image(4, lum, seed, alpha)[:n, :n])
        n //= 2
    head = bytearray(128)
    head[:4] = b"DDS "
    struct.pack_into("<7I", head, 4, 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000, SIZE, SIZE, 0, 0, len(levels))
    struct.pack_into("<I", head, 108, 0x1000 | 0x400000 | 0x8)
    if fmt == "bc7":
        struct.pack_into("<2I4s", head, 76, 32, 0x4, b"DX10")
        head += struct.pack("<5I", 98, 3, 0, 1, 0)
        body = b""
        for lv in levels:
            h, w = lv.shape[:2]
            pad = np.zeros((max(4, (h + 3) // 4 * 4), max(4, (w + 3) // 4 * 4), 4), np.uint8)
            pad[:h, :w] = lv
            pad[h:, :] = pad[h - 1:h, :]
            pad[:, w:] = pad[:, w - 1:w]
            body += ddsblocks.encode_blocks(pad, "bc7").tobytes()
    else:
        struct.pack_into("<2I4s5I", head, 76, 32, 0x40 | 0x1, b"\0\0\0\0", 32, 0xFF0000, 0xFF00, 0xFF, 0xFF000000)
        body = b"".join(lv[..., [2, 1, 0, 3]].tobytes() for lv in levels)
    return bytes(head) + body


PACK = "textures\\oskin\\bright\\textures\\actors\\character\\"
FILES = {
    # an OSkin pack painted 1.6 times too light, with a vampire head that is lighter still on purpose
    PACK + "female\\femalehead.dds": ("Bright Pack", 0.48),
    PACK + "female\\femaleheadvampire.dds": ("Bright Pack", 0.56),
    PACK + "female\\femalebody_1.dds": ("Bright Pack", 0.45),
    PACK + "female\\femalehands_1.dds": ("Bright Pack", 0.40),          # hands follow the body
    # the plain folders: a skin at the game's level, and a mod patching only one variant
    "textures\\actors\\character\\female\\femalehead.dds": ("Good Skin", 0.31),
    "textures\\actors\\character\\female\\femalebody_1.dds": ("Good Skin", 0.30),
    "textures\\actors\\character\\female\\femaleheadvampire.dds": ("Vampire Patch", 0.50),
    # a man's skin whose body is darker than its head
    "textures\\actors\\character\\male\\malehead.dds": ("Man Skin", 0.32),
    "textures\\actors\\character\\male\\malebody_1.dds": ("Man Skin", 0.26),
    # a copy of the bright pack's head in a second pack
    "textures\\oskin\\copy\\textures\\actors\\character\\female\\femalehead.dds": ("Bright Pack", 0.48),
}


def _setup(d, files=FILES):
    src = Path(d) / "src"
    for rel, (_origin, lum) in files.items():
        p = src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        seed = 1 if "copy" in rel else hash(rel) % 1000
        p.write_bytes(_dds(lum, seed=0 if "femalehead.dds" in rel and "oskin" in rel else seed))
    return src


class _Patch:
    def __init__(self, src, files=FILES):
        self.src, self.files = src, files

    def __enter__(self):
        self.saved = (sb.find_maps, sb.references)
        sb.find_maps = lambda g, skip_roots=(): {rel: (o, self.src / rel) for rel, (o, _l) in self.files.items()
                                                 if (self.src / rel).exists()}
        sb.references = lambda g: dict(REF)
        return self

    def __exit__(self, *a):
        sb.find_maps, sb.references = self.saved


def _run(out, **kw):
    return sb.run(None, out, workers=1, log=lambda *a: None, **kw)


def _lum(path):
    return sb.brightness(Path(path).read_bytes())


def test_parse():
    assert sb.parse(r"textures\actors\character\female\femalehead.dds")[2:4] == ("female", "head")
    assert sb.parse(r"textures\actors\character\RSV\nordmale\malebody_1.dds")[1:4] == ("rsv\\nordmale", "male", "body")
    assert sb.parse(r"textures\OSkin\P\textures\actors\character\female\femalebody_etc_v2_1.dds")[0] == \
        "textures\\oskin\\p\\textures"
    assert sb.parse(r"textures\actors\character\maleold\maleheadvampire.dds")[3] == "head"
    for no in (r"textures\actors\character\female\femalehead_msn.dds",
               r"textures\actors\character\katria\femalebody_1.dds",               # one NPC's own skin
               r"textures\actors\character\character assets\tintmasks\femalehead_cheeks.dds",
               r"textures\actors\character\khajiitfemale\femalebody_1.dds",
               r"textures\actors\character\female\femaleheaddetail_age30.dds",
               r"textures\armor\female\femalebody_1.dds"):
        assert sb.parse(no) is None, no


def test_factors():
    maps = {rel: (o, None) for rel, (o, _l) in FILES.items()}
    lum = {rel: l for rel, (_o, l) in FILES.items()}
    f = sb.factors(maps, lum, REF)
    assert f[PACK + "female\\femalehead.dds"][0] == round(0.30 / 0.48, 3)
    assert f[PACK + "female\\femaleheadvampire.dds"] == f[PACK + "female\\femalehead.dds"]     # kept apart
    assert f[PACK + "female\\femalebody_1.dds"][0] == round(0.30 / 0.45, 3)
    assert f[PACK + "female\\femalehands_1.dds"] == f[PACK + "female\\femalebody_1.dds"]        # follows the body
    assert f["textures\\actors\\character\\female\\femalehead.dds"] == (None, "close")
    assert f["textures\\actors\\character\\female\\femaleheadvampire.dds"] == (None, "close")    # follows Good Skin
    assert f["textures\\actors\\character\\male\\malehead.dds"] == (None, "close")
    # the plain men's head is at the level, so their body is kept as the pack meant it to go with that head ...
    assert f["textures\\actors\\character\\male\\malebody_1.dds"] == (None, "head close")
    # ... and is brought to the level only when the pack has no head of its own
    alone = {r: v for r, v in maps.items() if r != "textures\\actors\\character\\male\\malehead.dds"}
    assert sb.factors(alone, lum, REF)["textures\\actors\\character\\male\\malebody_1.dds"][0] == round(0.32 / 0.26, 3)
    lum[PACK + "female\\femalebody_1.dds"] = 5.0
    assert sb.factors(maps, lum, REF)[PACK + "female\\femalebody_1.dds"] == (None, "out of range")


def test_scale_keeps_hue_and_alpha():
    for fmt in ("bc7", "rgb32"):
        d = ddsblocks.DDS(_dds(0.5, fmt=fmt, alpha=200))
        was = sb.brightness(bytes(d.data))
        before = [d.region(k, 0, 0, *d.blocks(k)).copy() for k in range(len(d.levels))]
        sb.scale(d, 0.6)
        for k in range(len(d.levels)):
            after = d.region(k, 0, 0, *d.blocks(k))
            ratio = after[..., :3].mean((0, 1)) / before[k][..., :3].mean((0, 1))
            assert np.allclose(ratio, 0.6, atol=0.03), (fmt, k, ratio)
            assert np.abs(after[..., 3] - before[k][..., 3]).max() <= 2 / 255
        assert abs(sb.brightness(bytes(d.data)) - 0.6 * was) < 0.01


def test_a_run_brings_packs_to_the_level():
    with tempfile.TemporaryDirectory() as d:
        src = _setup(d)
        out = Path(d) / "out"
        with _Patch(src):
            c = _run(out)
        written = {p.relative_to(out).as_posix().replace("/", "\\") for p in out.rglob("*.dds")}
        assert written == {PACK + "female\\femalehead.dds", PACK + "female\\femaleheadvampire.dds",
                           PACK + "female\\femalebody_1.dds", PACK + "female\\femalehands_1.dds",
                           "textures\\oskin\\copy\\textures\\actors\\character\\female\\femalehead.dds"}, written
        assert c["rebuilt"] == 4 and c["linked"] == 1, c         # the men's body goes with its head, kept as it is
        for rel, want in ((PACK + "female\\femalehead.dds", 0.30), (PACK + "female\\femalebody_1.dds", 0.30)):
            assert abs(_lum(out / rel) - want) < 0.01, (rel, _lum(out / rel))
        vamp = _lum(out / (PACK + "female\\femaleheadvampire.dds"))
        assert abs(vamp - 0.56 * 0.30 / 0.48) < 0.012, vamp                        # its own difference kept
        assert os.path.samefile(out / (PACK + "female\\femalehead.dds"),
                                out / "textures\\oskin\\copy\\textures\\actors\\character\\female\\femalehead.dds")


def test_a_second_run_redoes_only_what_changed():
    with tempfile.TemporaryDirectory() as d:
        src = _setup(d)
        out = Path(d) / "out"
        with _Patch(src):
            _run(out)
            c = _run(out)
            assert c["rebuilt"] == 0 and c["kept"] == 5 and c["removed"] == 0, c
            for f in src.rglob("*.dds"):
                os.utime(f, (7, 7))                              # same content, new date
            c = _run(out)
            assert c["rebuilt"] == 0 and c["kept"] == 5, c
            # the pack's body changes: its body and hands are redone, nothing else
            (src / (PACK + "female\\femalebody_1.dds")).write_bytes(_dds(0.50, seed=9))
            # the pack's vampire head is removed
            (src / (PACK + "female\\femaleheadvampire.dds")).unlink()
            c = _run(out)
            assert c["rebuilt"] == 2 and c["removed"] == 1, c
            assert not (out / (PACK + "female\\femaleheadvampire.dds")).exists()
            inc = {p.relative_to(out): p.read_bytes() for p in out.rglob("*.dds")}
            man = json.loads((out / sb.MANIFEST).read_text(encoding="utf-8"))
            c = _run(out, full=True)
            full = {p.relative_to(out): p.read_bytes() for p in out.rglob("*.dds")}
            assert inc == full
            man2 = json.loads((out / sb.MANIFEST).read_text(encoding="utf-8"))
            strip = lambda m: {k: {x: y for x, y in v.items() if x != "out"} for k, v in m["files"].items()}  # noqa
            assert strip(man) == strip(man2)


def test_a_map_that_cant_be_read_fails_alone_and_a_foreign_folder_is_refused():
    with tempfile.TemporaryDirectory() as d:
        src = _setup(d)
        files = dict(FILES)
        junk = PACK + "female\\femalebody_etc_v2_1.dds"
        files[junk] = ("Bright Pack", 0.4)
        (src / junk).mkdir(parents=True)                               # there, but can't be read as a file
        with _Patch(src, files):
            c = _run(Path(d) / "out")
            assert c["failed"] == 1 and c["rebuilt"] == 4, c
            other = Path(d) / "other"
            other.mkdir()
            (other / "mine.txt").write_text("x")
            try:
                _run(other)
                raise AssertionError("a folder that isn't the step's was used")
            except sb.RunStopped:
                pass


def test_patches_and_followers_take_their_packs_factor():
    C = "textures\\actors\\character\\"
    files = {
        C + "female\\femalehead.dds": ("Skin A", 0.45), C + "female\\femalebody_1.dds": ("Skin A", 0.45),
        C + "redguardfemale\\femalehead.dds": ("Race Patch", 0.25),          # one race, darker on purpose
        C + "female\\femalebody_etc_1.dds": ("Etc Mod", 0.31),               # another mod's etc map
        C + "female\\femalehands_1.dds": ("Skin A", 0.40),
        C + "male\\malebody_1.dds": ("Man Skin", 0.26), C + "male\\malehead.dds": ("Man Skin", 0.32),
        C + "sos\\smurf average\\malegenitals_1.dds": ("Genitals", 0.20),
        "textures\\lddnord\\lddnord.dds": ("LDD", 0.22),
    }
    maps = {rel: (o, None) for rel, (o, _l) in files.items()}
    lum = {rel: l for rel, (_o, l) in files.items()}
    f = sb.factors(maps, lum, REF)
    a = round(0.30 / 0.45, 3)
    assert f[C + "redguardfemale\\femalehead.dds"] == (a, ""), f[C + "redguardfemale\\femalehead.dds"]
    assert f[C + "female\\femalehands_1.dds"] == (a, "")
    assert f[C + "female\\femalebody_etc_1.dds"] == (None, "close")        # measured on its own, not Skin A's
    man = f[C + "male\\malebody_1.dds"]
    assert man == (None, "head close")                                   # its head is at the level
    assert f[C + "sos\\smurf average\\malegenitals_1.dds"] == man
    assert f["textures\\lddnord\\lddnord.dds"] == man


def test_scaling_up_keeps_the_hue_of_bright_texels():
    d = ddsblocks.DDS(_dds(0.5, fmt="rgb32"))
    px = d.region(0, 0, 0, *d.blocks(0))
    px[..., :3] = np.array([0.9, 0.6, 0.5])
    d.put_rows(0, 0, px)
    sb.scale(d, 1.4)
    got = d.region(0, 0, 0, *d.blocks(0))[0, 0, :3]
    assert abs(got[0] - 1.0) < 0.01 and abs(got[1] / got[0] - 0.6 / 0.9) < 0.01, got


def test_a_full_run_goes_on_past_a_locked_old_file():
    with tempfile.TemporaryDirectory() as d:
        src = _setup(d)
        out = Path(d) / "out"
        with _Patch(src):
            _run(out)
            gone = PACK + "female\\femaleheadvampire.dds"
            (src / gone).unlink()
            with open(out / gone, "rb"):                               # held open: can't be removed on Windows
                c = _run(out, full=True)
            assert c["rebuilt"] == 3 and c["linked"] == 1, c
            if c["failed"]:                                            # Windows: listed, and removed next time
                man = json.loads((out / sb.MANIFEST).read_text(encoding="utf-8"))
                assert man["files"][gone] == {"status": "stale"}
                c = _run(out)
                assert c["removed"] == 0 and c["failed"] == 0 and not (out / gone).exists(), c


def test_an_unreadable_format_is_left_as_it_is_not_failed():
    with tempfile.TemporaryDirectory() as d:
        src = _setup(d)
        files = dict(FILES)
        odd = PACK + "female\\femalebody_etc_1.dds"
        files[odd] = ("Bright Pack", 0.4)
        data = bytearray(_dds(0.4, fmt="rgb32"))
        struct.pack_into("<I", data, 88, 16)                          # 16-bit: a format this can't read
        (src / odd).write_bytes(bytes(data))
        with _Patch(src, files):
            c = _run(Path(d) / "out")
            assert c["failed"] == 0 and c["skipped"] == {"unreadable": 1}, c


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
