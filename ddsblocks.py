"""Reading and rewriting parts of a DDS texture, mip level by mip level, leaving every other byte as it was.

A texture is read once (DDS): its header, format and where each mip level starts. `region` decodes a rectangle of 4 x 4
blocks of one level to RGBA floats; `put` encodes a rectangle back and replaces only the blocks named, so a block the
caller didn't change keeps its exact bytes and the rest of the file is a byte-for-byte copy.

Formats that can be rewritten: BC7 (encoded here, mode 6, vectorised with NumPy), BC1 and BC3 (DXT1, DXT5; encoded
by Pillow), and uncompressed 24- and 32-bit colour. Others can be read with Pillow's decoder but not written:
`writable` says so, and the caller leaves such a file alone.

Nothing here is shown to the user.
"""
import io
import struct

import numpy as np

DDS_MAGIC = b"DDS "
DDPF_FOURCC = 0x4
DDPF_RGB = 0x40
DDPF_ALPHAPIXELS = 0x1
DXGI = {71: ("bc1", 8), 72: ("bc1", 8), 74: ("bc2", 16), 75: ("bc2", 16), 77: ("bc3", 16), 78: ("bc3", 16),
        80: ("bc4", 8), 81: ("bc4", 8), 83: ("bc5", 16), 84: ("bc5", 16), 98: ("bc7", 16), 99: ("bc7", 16)}
FOURCC = {b"DXT1": ("bc1", 8), b"DXT3": ("bc2", 16), b"DXT5": ("bc3", 16), b"ATI1": ("bc4", 8),
          b"BC4U": ("bc4", 8), b"ATI2": ("bc5", 16), b"BC5U": ("bc5", 16)}
PILLOW_BCN = {"bc1": 1, "bc2": 2, "bc3": 3, "bc4": 4, "bc5": 5, "bc7": 7}
WRITABLE = {"bc1", "bc3", "bc7", "rgb24", "rgb32"}


class DDSError(ValueError):
    pass


class DDS:
    """One DDS file in memory: `data` (bytearray), `width`, `height`, `levels`, `fmt` ("bc7", "bc1", "rgb24", ...),
    and for each level its (offset, width, height)."""

    def __init__(self, data):
        data = bytearray(data)
        if len(data) < 128 or data[:4] != DDS_MAGIC:
            raise DDSError("not a DDS file")
        self.data = data
        self.height, self.width = struct.unpack_from("<2I", data, 12)
        mips = struct.unpack_from("<I", data, 28)[0]
        caps2 = struct.unpack_from("<I", data, 112)[0]
        if caps2 & 0x200:
            raise DDSError("cube map")
        pf_flags, fourcc, bits = struct.unpack_from("<I4sI", data, 80)
        self.masks = struct.unpack_from("<4I", data, 92)
        start = 128
        self.block = None
        if pf_flags & DDPF_FOURCC and fourcc == b"DX10":
            dxgi, dim, _misc, size = struct.unpack_from("<4I", data, 128)
            start = 148
            if dim != 3 or size not in (0, 1):
                raise DDSError("not a single 2D texture")
            if dxgi in DXGI:
                self.fmt, self.block = DXGI[dxgi]
            elif dxgi in (28, 29):                      # R8G8B8A8
                self.fmt, self.bpp, self.masks = "rgb32", 4, (0xFF, 0xFF00, 0xFF0000, 0xFF000000)
            elif dxgi in (87, 91):                      # B8G8R8A8
                self.fmt, self.bpp, self.masks = "rgb32", 4, (0xFF0000, 0xFF00, 0xFF, 0xFF000000)
            else:
                raise DDSError(f"DXGI format {dxgi}")
        elif pf_flags & DDPF_FOURCC:
            if fourcc not in FOURCC:
                raise DDSError(f"format {fourcc!r}")
            self.fmt, self.block = FOURCC[fourcc]
        elif pf_flags & DDPF_RGB and bits in (24, 32):
            self.fmt, self.bpp = f"rgb{bits}", bits // 8
            if not (pf_flags & DDPF_ALPHAPIXELS):
                self.masks = self.masks[:3] + (0,)
        else:
            raise DDSError("pixel format")
        self.levels = []
        off, w, h = start, self.width, self.height
        for _ in range(max(1, mips)):
            n = self._size(w, h)
            if off + n > len(data):
                break
            self.levels.append((off, w, h))
            off += n
            if w == 1 and h == 1:
                break
            w, h = max(1, w // 2), max(1, h // 2)
        if not self.levels:
            raise DDSError("truncated")

    @property
    def writable(self):
        return self.fmt in WRITABLE

    def _size(self, w, h):
        if self.block:
            return ((w + 3) // 4) * ((h + 3) // 4) * self.block
        return w * h * self.bpp

    def blocks(self, level):
        """(block columns, block rows) of a level; for uncompressed formats, blocks are 4 x 4 pixel tiles too."""
        _, w, h = self.levels[level]
        return (w + 3) // 4, (h + 3) // 4

    # ------------------------------------------------------------------ reading
    def region(self, level, bx0, by0, bx1, by1):
        """RGBA float32 (0..1) of the blocks [bx0, bx1) x [by0, by1) of a level, shape ((by1-by0)*4, (bx1-bx0)*4, 4).
        Pixels past the level's edge (a level narrower than 4) repeat the last one."""
        off, w, h = self.levels[level]
        nx, ny = bx1 - bx0, by1 - by0
        if self.block:
            bw = self.blocks(level)[0]
            raw = b"".join(bytes(self.data[off + (r * bw + bx0) * self.block: off + (r * bw + bx1) * self.block])
                           for r in range(by0, by1))
            from PIL import Image
            mode = "RGBA"
            img = Image.frombytes(mode, (nx * 4, ny * 4), raw, "bcn", PILLOW_BCN[self.fmt])
            return np.asarray(img, dtype=np.float32) / 255.0
        x0, y0 = bx0 * 4, by0 * 4
        xs = np.minimum(np.arange(x0, x0 + nx * 4), w - 1)
        ys = np.minimum(np.arange(y0, y0 + ny * 4), h - 1)
        pix = np.frombuffer(self.data, dtype=np.uint8, count=w * h * self.bpp, offset=off).reshape(h, w, self.bpp)
        sub = pix[ys][:, xs].astype(np.uint32)
        word = np.zeros(sub.shape[:2], np.uint32)
        for k in range(self.bpp):
            word |= sub[..., k] << (8 * k)
        out = np.ones(sub.shape[:2] + (4,), np.float32)
        for c, m in enumerate(self.masks):
            if m:
                shift = (m & -m).bit_length() - 1
                out[..., c] = ((word & m) >> shift) / float(m >> shift)
        return out

    # ------------------------------------------------------------------ writing
    def put(self, level, by, bx, pix):
        """Encode the 4 x 4 blocks `pix` (n, 4, 4, 4) RGBA floats 0..1, and write each at block (by[i], bx[i]) of a
        level. Every other block keeps its bytes. Pixels of a block past the level's edge are dropped."""
        if not self.writable:
            raise DDSError(f"can't write {self.fmt}")
        if not len(by):
            return
        off, w, h = self.levels[level]
        q8 = np.clip(np.rint(np.asarray(pix) * 255), 0, 255).astype(np.uint8)
        if self.block:
            strip = q8.transpose(1, 0, 2, 3).reshape(4, len(by) * 4, 4)          # the blocks side by side
            enc = encode_blocks(strip, self.fmt)[0]                              # (n, bytes per block)
            bw = self.blocks(level)[0]
            for k, (r, c) in enumerate(zip(by, bx)):
                p = off + (int(r) * bw + int(c)) * self.block
                self.data[p:p + self.block] = enc[k].tobytes()
            return
        q = np.zeros(q8.shape[:3], np.uint32)
        for c, m in enumerate(self.masks):
            if m:
                shift = (m & -m).bit_length() - 1
                q |= (np.rint(q8[..., c] / 255.0 * (m >> shift)).astype(np.uint32) << shift)
        img = np.frombuffer(self.data, dtype=np.uint8, count=w * h * self.bpp, offset=off).reshape(h, w, self.bpp)
        img = img.copy()
        for k, (r, c) in enumerate(zip(by, bx)):
            y0, x0 = int(r) * 4, int(c) * 4
            y1, x1 = min(y0 + 4, h), min(x0 + 4, w)
            tile = q[k, :y1 - y0, :x1 - x0]
            for b in range(self.bpp):
                img[y0:y1, x0:x1, b] = (tile >> (8 * b)) & 0xFF
        self.data[off:off + w * h * self.bpp] = img.tobytes()

    def put_rows(self, level, by0, pix):
        """Encode whole rows of blocks: `pix` is RGBA floats 0..1 of shape (rows*4, block columns*4, 4), as region()
        gives them, written from block row by0. Pixels past the level's edge are dropped."""
        if not self.writable:
            raise DDSError(f"can't write {self.fmt}")
        off, w, h = self.levels[level]
        bw = self.blocks(level)[0]
        rows = pix.shape[0] // 4
        q8 = np.clip(np.rint(np.asarray(pix) * 255), 0, 255).astype(np.uint8)
        if self.block:
            enc = encode_blocks(np.ascontiguousarray(q8), self.fmt)
            p = off + by0 * bw * self.block
            self.data[p:p + rows * bw * self.block] = enc.tobytes()
            return
        y0, y1 = by0 * 4, min(by0 * 4 + rows * 4, h)
        q = np.zeros((y1 - y0, w), np.uint32)
        for c, m in enumerate(self.masks):
            if m:
                shift = (m & -m).bit_length() - 1
                q |= np.rint(q8[:y1 - y0, :w, c] / 255.0 * (m >> shift)).astype(np.uint32) << shift
        out = np.empty((y1 - y0, w, self.bpp), np.uint8)
        for b in range(self.bpp):
            out[..., b] = (q >> (8 * b)) & 0xFF
        self.data[off + y0 * w * self.bpp: off + y1 * w * self.bpp] = out.tobytes()


# ============================================================================ block encoders
def encode_blocks(rgba, fmt):
    """uint8 RGBA image (rows*4, cols*4, 4) -> uint8 blocks (rows, cols, bytes per block)."""
    H, W = rgba.shape[:2]
    rows, cols = H // 4, W // 4
    if fmt == "bc7":
        px = rgba.reshape(rows, 4, cols, 4, 4).transpose(0, 2, 1, 3, 4).reshape(rows * cols, 16, 4)
        return bc7(px).reshape(rows, cols, 16)
    from PIL import Image
    b = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(b, "DDS", pixel_format={"bc1": "DXT1", "bc3": "DXT5"}[fmt])
    raw = b.getvalue()
    n = 8 if fmt == "bc1" else 16
    start = len(raw) - rows * cols * n          # one level: the blocks are the file's tail
    return np.frombuffer(raw, np.uint8, rows * cols * n, start).reshape(rows, cols, n)


BC7_W4 = np.array([0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64], np.int32)
BC7_W3 = np.array([0, 9, 18, 27, 37, 46, 55, 64], np.int32)
# BC7's two-subset partitions (bit i set: pixel i is in subset 1) and the anchor pixel of subset 1, as the format
# defines them; tests/test_ddsblocks.py checks both against Pillow's decoder.
PARTITIONS2 = (
    0xcccc, 0x8888, 0xeeee, 0xecc8, 0xc880, 0xfeec, 0xfec8, 0xec80, 0xc800, 0xffec, 0xfe80, 0xe800, 0xffe8, 0xff00,
    0xfff0, 0xf000, 0xf710, 0x008e, 0x7100, 0x08ce, 0x008c, 0x7310, 0x3100, 0x8cce, 0x088c, 0x3110, 0x6666, 0x366c,
    0x17e8, 0x0ff0, 0x718e, 0x399c, 0xaaaa, 0xf0f0, 0x5a5a, 0x33cc, 0x3c3c, 0x55aa, 0x9696, 0xa55a, 0x73ce, 0x13c8,
    0x324c, 0x3bdc, 0x6996, 0xc33c, 0x9966, 0x0660, 0x0272, 0x04e4, 0x4e40, 0x2720, 0xc936, 0x936c, 0x39c6, 0x639c,
    0x9336, 0x9cc6, 0x817e, 0xe718, 0xccf0, 0x0fcc, 0x7744, 0xee22)
ANCHOR2 = (15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 2, 8, 2, 2, 8, 8, 15, 2, 8, 2, 2, 8, 8,
           2, 2, 15, 15, 6, 8, 2, 8, 15, 15, 2, 8, 2, 2, 2, 15, 15, 6, 6, 2, 6, 8, 15, 15, 2, 2, 15, 15, 15, 15, 15, 2,
           2, 15)
PART_MASKS = np.array([[(p >> i) & 1 for i in range(16)] for p in PARTITIONS2], np.int32)     # (64, 16)
MODE1_TRIES = 2          # partitions fitted per block, the ones whose two subsets are tightest
BATCH = 4096             # blocks encoded at a time


def bc7(px):
    """BC7 blocks of (n, 16, 4) uint8 pixels: mode 6 for every block, and for an opaque block (alpha 255 throughout)
    also mode 1, two subsets on its tightest partitions; each block keeps whichever is closer. Done in batches, to
    bound the memory the vectorised search takes."""
    if len(px) > BATCH:
        return np.concatenate([bc7(px[k:k + BATCH]) for k in range(0, len(px), BATCH)])
    out, err = bc7_mode6(px, with_error=True)
    opaque = np.flatnonzero((px[:, :, 3] == 255).all(1))
    if len(opaque):
        b1, e1 = bc7_mode1(px[opaque])
        better = e1 < err[opaque]
        out[opaque[better]] = b1[better]
    return out


def _bc7_palette(e0, e1, weights=BC7_W4):
    """(n, c) 8-bit endpoints -> (n, k, c) palette, as the decoder interpolates it."""
    w = weights[None, :, None]
    return ((64 - w) * e0[:, None, :] + w * e1[:, None, :] + 32) >> 6


def _bc7_quantize(e):
    """(n, 4) float endpoints -> (7-bit values (n, 4), p-bit (n,)) with the smaller error, and the 8-bit result."""
    best_q, best_p, best_err = None, None, None
    for p in (0, 1):
        q = np.clip(np.rint((e - p) / 2.0), 0, 127).astype(np.int32)
        err = (((q * 2 + p) - e) ** 2).sum(1)
        if best_err is None:
            best_q, best_p, best_err = q, np.zeros(len(e), np.int32), err
        else:
            take = err < best_err
            best_q[take], best_p[take], best_err[take] = q[take], 1, err[take]
    return best_q, best_p, best_q * 2 + best_p[:, None]


def _bc7_fit(px, e0, e1):
    q0, p0, v0 = _bc7_quantize(e0)
    q1, p1, v1 = _bc7_quantize(e1)
    pal = _bc7_palette(v0, v1)                                         # (n, 16, 4)
    d = ((px[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(-1)        # (n, 16 px, 16 entries)
    idx = d.argmin(-1)
    err = np.take_along_axis(d, idx[..., None], -1)[..., 0].sum(1)
    return q0, p0, q1, p1, idx, err


def bc7_mode6(px, with_error=False):
    """BC7 mode 6 (one subset, 7-bit RGBA endpoints with a p-bit each, 4-bit indices) of (n, 16, 4) uint8 pixels:
    endpoints from the principal axis, then refined once by least squares. Returns (n, 16) uint8, and with
    `with_error` each block's squared error too."""
    x = px.astype(np.float64)
    n = len(x)
    mean = x.mean(1)
    c = x - mean[:, None, :]
    cov = np.einsum("npi,npj->nij", c, c)
    axis = np.linalg.eigh(cov)[1][:, :, -1]                            # (n, 4) largest eigenvector
    t = np.einsum("npi,ni->np", c, axis)
    e0 = mean + t.min(1)[:, None] * axis
    e1 = mean + t.max(1)[:, None] * axis
    xi = x.astype(np.int32)
    best = _bc7_fit(xi, e0, e1)
    # refine: least-squares endpoints for the chosen indices
    w = BC7_W4[best[4]] / 64.0                                         # (n, 16)
    a, b = 1 - w, w
    aa, ab, bb = (a * a).sum(1), (a * b).sum(1), (b * b).sum(1)
    det = aa * bb - ab * ab
    ok = np.abs(det) > 1e-9
    ax = np.einsum("np,npc->nc", a, x)
    bx = np.einsum("np,npc->nc", b, x)
    safe = np.where(ok, det, 1.0)[:, None]
    r0 = np.clip((bb[:, None] * ax - ab[:, None] * bx) / safe, 0, 255)
    r1 = np.clip((aa[:, None] * bx - ab[:, None] * ax) / safe, 0, 255)
    r0[~ok], r1[~ok] = e0[~ok], e1[~ok]
    second = _bc7_fit(xi, r0, r1)
    take = second[5] < best[5]
    q0, p0, q1, p1, idx = (np.where(take[:, None] if v.ndim > 1 else take, s, f)
                           for v, s, f in zip(best[:5], second[:5], best[:5]))
    err = np.where(take, second[5], best[5])
    # the anchor (pixel 0) must have an index below 8: otherwise swap the endpoints and invert the indices
    flip = idx[:, 0] >= 8
    q0, q1 = np.where(flip[:, None], q1, q0), np.where(flip[:, None], q0, q1)
    p0, p1 = np.where(flip, p1, p0), np.where(flip, p0, p1)
    idx = np.where(flip[:, None], 15 - idx, idx)
    out = _bc7_pack6(q0, p0, q1, p1, idx)
    return (out, err) if with_error else out


def _mode1_quantize(e0, e1):
    """Both endpoints of a subset (n, 3 floats each) -> 6-bit values and the subset's shared p-bit, with the 8-bit
    colours the decoder makes of them: (q6 << 1 | p) is 7 bits, widened to 8 by repeating its top bit."""
    best = None
    for p in (0, 1):
        qs, vs, err = [], [], 0
        for e in (e0, e1):
            q = np.clip(np.rint((e / 2.0 - p) / 2.0), 0, 63).astype(np.int32)
            v7 = (q << 1) | p
            v = (v7 << 1) | (v7 >> 6)
            qs.append(q)
            vs.append(v)
            err = err + ((v - e) ** 2).sum(1)
        if best is None:
            best = [qs[0], qs[1], np.full(len(e0), p, np.int32), vs[0], vs[1], err]
        else:
            t = err < best[5]
            for k, new in enumerate((qs[0], qs[1], np.full(len(e0), p, np.int32), vs[0], vs[1], err)):
                best[k] = np.where(t[:, None] if best[k].ndim > 1 else t, new, best[k])
    return best[:5]


def _subset_axis_ends(x, w):
    """Principal-axis endpoints of the pixels of x (n, 16, 3) weighted by w (n, 16) of 0/1."""
    cnt = np.maximum(w.sum(1), 1)[:, None]
    mean = (x * w[..., None]).sum(1) / cnt
    c = (x - mean[:, None, :]) * w[..., None]
    axis = np.linalg.eigh(np.einsum("npi,npj->nij", c, c))[1][:, :, -1]
    t = np.einsum("npi,ni->np", x - mean[:, None, :], axis)
    tmin = np.where(w > 0, t, np.inf).min(1)
    tmax = np.where(w > 0, t, -np.inf).max(1)
    return mean + tmin[:, None] * axis, mean + tmax[:, None] * axis


def _mode1_fit(x, part):
    """Mode 1 on partition `part` (n,) of each block: (q per subset/endpoint, p-bits, indices, error)."""
    n = len(x)
    sub = PART_MASKS[part]                                             # (n, 16) subset of each pixel
    xi = x.astype(np.int32)
    q, pb, pal = [], [], []
    for s in (0, 1):
        w = (sub == s).astype(np.float64)
        e0, e1 = _subset_axis_ends(x, w)
        q0, q1, p, v0, v1 = _mode1_quantize(e0, e1)
        q += [q0, q1]
        pb.append(p)
        pal.append(_bc7_palette(v0, v1, BC7_W3))                       # (n, 8, 3)
    pal = np.stack(pal, 1)                                             # (n, 2, 8, 3)
    mine = pal[np.arange(n)[:, None], sub]                             # (n, 16, 8, 3) each pixel's subset palette
    d = ((xi[:, :, None, :] - mine) ** 2).sum(-1)
    idx = d.argmin(-1)
    err = np.take_along_axis(d, idx[..., None], -1)[..., 0].sum(1)
    return q, pb, idx, err


def bc7_mode1(px):
    """BC7 mode 1 (two subsets, 6-bit RGB endpoints with a p-bit per subset, 3-bit indices, alpha 255) of opaque
    (n, 16, 4) pixels, on whichever of the MODE1_TRIES tightest partitions encodes best. Returns ((n, 16) uint8,
    squared errors)."""
    x = px[:, :, :3].astype(np.float64)
    n = len(x)
    # how tight each partition's two subsets are: the pixels' spread about their subset means, for all 64 at once
    s1 = PART_MASKS.astype(np.float64)                                 # (64, 16)
    s0 = 1 - s1
    sq = (x ** 2).sum(-1)                                              # (n, 16)
    spread = np.zeros((n, 64))
    for m in (s0, s1):
        cnt = m.sum(1)                                                 # (64,)
        tot = np.einsum("pk,nkc->npc", m, x)                           # (n, 64, 3)
        spread += sq @ m.T - (tot ** 2).sum(-1) / cnt
    order = np.argsort(spread, axis=1)[:, :MODE1_TRIES]
    best = None
    for k in range(MODE1_TRIES):
        part = order[:, k]
        q, pb, idx, err = _mode1_fit(x, part)
        if best is None:
            best = [part, q, pb, idx, err]
            continue
        t = err < best[4]
        best[0] = np.where(t, part, best[0])
        best[1] = [np.where(t[:, None], a, b) for a, b in zip(q, best[1])]
        best[2] = [np.where(t, a, b) for a, b in zip(pb, best[2])]
        best[3] = np.where(t[:, None], idx, best[3])
        best[4] = np.where(t, err, best[4])
    part, q, pb, idx, err = best
    sub = PART_MASKS[part]
    anchor2 = np.asarray(ANCHOR2)[part]
    # each subset's anchor must have an index below 4: otherwise swap that subset's endpoints and invert its indices
    for s, anchor in ((0, np.zeros(n, np.int64)), (1, anchor2)):
        flip = idx[np.arange(n), anchor] >= 4
        a, b = q[2 * s], q[2 * s + 1]
        q[2 * s], q[2 * s + 1] = np.where(flip[:, None], b, a), np.where(flip[:, None], a, b)
        idx = np.where(flip[:, None] & (sub == s), 7 - idx, idx)
    return _bc7_pack1(part, q, pb, idx, anchor2), err


def _bits(n):
    bits = np.zeros((n, 128), np.uint8)
    pos = [0]

    def put(values, width):
        v = np.asarray(values, np.int64)
        for k in range(width):
            bits[:, pos[0] + k] = (v >> k) & 1
        pos[0] += width
    return bits, pos, put


def _bc7_pack1(part, q, pb, idx, anchor2):
    n = len(part)
    bits, pos, put = _bits(n)
    put(np.full(n, 0b10), 2)                                           # mode 1
    put(part, 6)
    for ch in range(3):
        for e in range(4):                                             # subset 0 e0, e1, subset 1 e0, e1
            put(q[e][:, ch], 6)
    put(pb[0], 1)
    put(pb[1], 1)
    assert pos[0] == 82
    # 3 bits per index, but the two anchors (pixel 0, and subset 1's, which depends on the partition) leave out
    # their top bit, which is always 0
    ib = ((idx[:, :, None] >> np.arange(3)) & 1).reshape(n, 48).astype(np.uint8)
    keep = np.ones((n, 48), bool)
    keep[:, 2] = False
    keep[np.arange(n), 3 * np.asarray(anchor2) + 2] = False
    bits[:, 82:] = ib[keep].reshape(n, 46)
    return np.packbits(bits, axis=1, bitorder="little")


def _bc7_pack6(q0, p0, q1, p1, idx):
    n = len(q0)
    bits, pos, put = _bits(n)
    put(np.full(n, 1 << 6), 7)                                       # mode 6
    for ch in range(4):
        put(q0[:, ch], 7)
        put(q1[:, ch], 7)
    put(p0, 1)
    put(p1, 1)
    put(idx[:, 0], 3)                                                  # the anchor's top bit is implied 0
    for k in range(1, 16):
        put(idx[:, k], 4)
    assert pos[0] == 128
    return np.packbits(bits, axis=1, bitorder="little")
