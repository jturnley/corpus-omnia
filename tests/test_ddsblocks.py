"""ddsblocks: BC7's tables and encoder against Pillow's decoder, and rewriting blocks leaves the others' bytes alone.

    python -I tests/test_ddsblocks.py
"""
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ddsblocks  # noqa: E402
from ddsblocks import DDS, PARTITIONS2, ANCHOR2  # noqa: E402


def _pack(fields):
    bits = []
    for v, w in fields:
        bits += [(v >> k) & 1 for k in range(w)]
    assert len(bits) == 128
    return np.packbits(np.array(bits, np.uint8), bitorder="little").tobytes()


def _mode1(part, ends, idx, anchor2):
    f = [(0b10, 2), (part, 6)]
    for ch in range(3):
        for e in range(4):
            f.append((ends[e][ch], 6))
    f += [(0, 1), (0, 1)]
    for i in range(16):
        f.append((idx[i], 2 if i in (0, anchor2) else 3))
    return _pack(f)


def _decode(blocks, w, h):
    return np.asarray(Image.frombytes("RGBA", (w, h), bytes(blocks), "bcn", 7))


def test_partition_and_anchor_tables_are_the_decoders():
    for p in range(64):
        black_white = _mode1(p, [[0] * 3, [0] * 3, [63] * 3, [63] * 3], [0] * 16, ANCHOR2[p])
        px = _decode(black_white, 4, 4).reshape(16, 4)
        assert [int(v > 128) for v in px[:, 0]] == [(PARTITIONS2[p] >> i) & 1 for i in range(16)]
        # with the right anchor, every index decodes as 3 of 7
        even = _mode1(p, [[0] * 3, [63] * 3, [0] * 3, [63] * 3], [3] * 16, ANCHOR2[p])
        v = _decode(even, 4, 4).reshape(16, 4)[:, 0]
        assert np.all(v == v[0])


def _smooth_normals(n=64, seed=1, alpha=255, noise=0.02):
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:n, 0:n] / n
    img = np.stack([0.5 + 0.3 * np.sin(6 * x + 1), 0.5 + 0.3 * np.cos(5 * y), 0.8 + 0.1 * np.sin(4 * (x + y))], -1)
    img = img + rng.normal(0, noise, img.shape)             # pore-like detail
    a = np.full((n, n, 1), alpha / 255.0)
    return np.clip(np.concatenate([img, a], -1) * 255, 0, 255).round().astype(np.uint8)


def test_bc7_encoder_decodes_close_to_its_input():
    for alpha in (255, 240):                     # opaque blocks may use mode 1 as well
        img = _smooth_normals(alpha=alpha)
        blocks = ddsblocks.encode_blocks(img, "bc7")
        back = _decode(blocks.reshape(-1), 64, 64).astype(float)
        err = np.abs(back - img)
        assert err[..., :3].mean() < 4.0 and err[..., :3].max() < 24        # the noise is 5 levels per channel
        assert err[..., 3].max() <= 2


def test_mode1_wins_where_a_block_has_two_colours():
    img = np.zeros((4, 4, 4), np.uint8)
    img[..., 3] = 255
    img[:, :2, :3] = (200, 30, 90)
    img[:, 2:, :3] = (20, 220, 140)
    back = _decode(ddsblocks.encode_blocks(img, "bc7").reshape(-1), 4, 4).astype(int)
    assert np.abs(back - img).max() <= 4


def _dds(w, h, levels, fmt):
    """A DDS file of `levels` (uint8 RGBA images, largest first) in BC7 or 32-bit BGRA."""
    head = bytearray(128)
    head[:4] = b"DDS "
    struct.pack_into("<7I", head, 4, 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000, h, w, 0, 0, len(levels))
    if fmt == "bc7":
        struct.pack_into("<2I4s", head, 76, 32, 0x4, b"DX10")
        head += struct.pack("<5I", 98, 3, 0, 1, 0)
        body = b"".join(ddsblocks.encode_blocks(lv, "bc7").tobytes() for lv in levels)
    else:
        struct.pack_into("<2I4s5I", head, 76, 32, 0x40 | 0x1, b"\0\0\0\0", 32, 0xFF0000, 0xFF00, 0xFF, 0xFF000000)
        body = b"".join(lv[..., [2, 1, 0, 3]].tobytes() for lv in levels)
    struct.pack_into("<I", head, 108, 0x1000 | 0x400000 | 0x8)
    return bytes(head) + body


def test_put_changes_only_the_blocks_named():
    for fmt in ("bc7", "rgb32"):
        lv0, lv1 = _smooth_normals(16, noise=0.005), _smooth_normals(8, seed=2, noise=0.005)
        d = DDS(_dds(16, 16, [lv0, lv1], fmt))
        assert d.fmt == fmt and [(w, h) for _, w, h in d.levels] == [(16, 16), (8, 8)]
        before = bytes(d.data)
        reg = d.region(0, 0, 0, 4, 4)
        assert np.abs(reg * 255 - lv0).max() < 24
        new = reg.copy()
        new[4:8, 8:12, :3] = 0.25                              # block (1, 2)
        d.put(0, np.array([1]), np.array([2]), new[4:8, 8:12][None])
        after = d.region(0, 0, 0, 4, 4)
        assert np.allclose(after[4:8, 8:12, :3], 0.25, atol=0.02)
        changed = [i for i in range(len(before)) if before[i] != d.data[i]]
        off = d.levels[0][0]
        if fmt == "bc7":
            first = off + (1 * 4 + 2) * 16
            assert changed and min(changed) >= first and max(changed) < first + 16
        else:
            rows = {(i - off) // (16 * 4) for i in changed}
            cols = {((i - off) % (16 * 4)) // 4 for i in changed}
            assert rows <= set(range(4, 8)) and cols <= set(range(8, 12))


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
