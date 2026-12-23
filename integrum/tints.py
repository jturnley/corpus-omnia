"""Face tints in the corpus's style: each generated NPC's FaceGen tint takes one corpus author's tint as its pattern,
on the NPC's own skin tone.

A FaceGen tint (textures\\actors\\character\\facegendata\\facetint\\<plugin>\\<form id>.dds) is the NPC's skin tone
as a flat background, with the face's colour on top: brows, lash lines, eye shadow, lips, blush, freckles, dirt. The
background has to stay the NPC's own: the body takes its colour from the NPC record's skin tone (QNAM), which the tint
was made to match, and SkyPatcher can't change it, so another background would show as a seam at the neck.

The overhaul authors' tints are crisp (a lash line a few pixels wide, single freckles), and averaging them would
smear exactly that, so a new tint isn't predicted the way a face is. Each generated NPC takes one real corpus tint of
its race and sex (its donor), chosen at random seeded by its FormID, so the same NPC gets the same one on every run.
Tints come in two kinds: plain (makeup, freckles,
blush, age spots, dirt) and painted (war paint, tattoos, skull paint, white or black patches), told apart by bold marks
away from the eyes and lips. An NPC takes a donor of its own tint's kind, so a bard doesn't get a Forsworn's war paint,
and a bandit whose vanilla tint is painted gets an overhaul author's paint instead. The test leans the safe way on
both sides: a corpus tint with any bold mark counts as painted (donor_kind), so the plain donors are clean, while an
NPC's own tint counts as painted only with clearly visible paint (own_kind); and a plain NPC never borrows a painted
donor, keeping its own tint when its race and sex (and their related races) have no plain ones. Both tints are read as a pattern over their background (the median colour of a frame around the image edge, which no
face feature reaches): the new tint is the donor's pattern (its tint divided by its background) times the NPC's own
background. A race and sex with fewer than MIN_DONORS tints borrows its related races' (corpus.toml [related]).

The NPC's own tint is the copy that wins in the load order, leaving out the folder bake writes to, else the base
game's. Vampires keep theirs (pale, with their own look), and so does an NPC with no tint at all.
"""
import io
import struct
from pathlib import Path

import numpy as np

TINT_VERSION = 3          # 2: the eye sockets are shaded dark (socket_mask); 3: paint read from the NPC record
# An NPC's own tint is painted with more than OWN_SHARE of it, away from the eyes and lips, at OWN_SIZE (where single
# freckles average out), further than OWN_STRONG from the background in some channel (as a share of it).
OWN_SIZE, OWN_STRONG, OWN_SHARE = 64, 0.35, 0.003
# A corpus tint is painted with more than DONOR_SHARE of it, at DONOR_SIZE, of bold marks: brightness further than
# DONOR_LIGHT from the background's, or red further than DONOR_RED from the background's red (blush and lip colour
# keep red; black, white, grey, blue and green paint don't).
DONOR_SIZE, DONOR_LIGHT, DONOR_RED, DONOR_SHARE = 128, 0.25, 0.3, 0.0015
# An NPC whose record has tint layers is painted when one of its race's paint masks (war paint, tattoos, markings) is
# laid on at PAINT_LAYER or more; own_kind's look at the image is only for NPCs whose record has no tint layers. The
# image can't tell paint from a pale face's blush, which read as paint for about 1,400 of 7,500 NPCs.
PAINT_LAYER = 0.2
PAINT_SETTINGS = [OWN_SIZE, OWN_STRONG, OWN_SHARE, DONOR_SIZE, DONOR_LIGHT, DONOR_RED, DONOR_SHARE]
PLAIN, PAINTED = "plain", "painted"
TINT_DIR = "textures\\actors\\character\\facegendata\\facetint"
MIN_DONORS = 3            # a race and sex needs this many corpus tints, or it borrows its related races'
MAX_SIZE = 1024           # the new tint is the donor's size, no larger than this...
MIN_SIZE = 512            # ... and no smaller than this (the size of the game's own)
FRAME = 0.06              # the background is the median colour of this share of the width along every edge
SALT = "corpus_integrum_tint/1"
# The eye sockets. Vanilla-shaped lids (which the baked heads keep) leave a gap around the eyeball where the skin inside
# the socket shows; a vanilla tint is dark there, so it reads as shadow. Corpus authors' heads close tighter around the
# eye and their tints are skin-coloured there, so a donor's pattern turned that gap pale: a bright ring around each
# eye in game. The socket's skin is shaded as the shadow it is instead: the NPC's own skin tone, darkened (vanilla tints
# aren't all dark there, so their own wouldn't do). Bake's eye_sockets finds the socket on each head.
SOCKET_SHADE = 0.3        # the socket's colour: this share of the NPC's own background
SOCKET_GROW = 0.004       # the socket's mark in the tint grows by this share of its side, to reach the lid's edge...
SOCKET_FEATHER = 0.004    # ... and fades out over about this (a Gaussian's sigma), so there's no seam
SOCKET_SETTINGS = [SOCKET_GROW, SOCKET_FEATHER, SOCKET_SHADE]


def tint_rel(form):
    """The tint's path in Data for form "Plugin.esp:01A2B3"."""
    plugin, oid = form.split(":")
    return f"{TINT_DIR}\\{plugin.lower()}\\{int(oid, 16) & 0xFFFFFF:08x}.dds"


def read_image(data):
    """RGB float array (h, w, 3) of DDS (or any image) bytes or a path."""
    from PIL import Image
    src = io.BytesIO(data) if isinstance(data, (bytes, bytearray)) else str(data)
    with Image.open(src) as im:
        return np.asarray(im.convert("RGB"), dtype=np.float64)


def resize(img, size):
    from PIL import Image
    if img.shape[0] == size and img.shape[1] == size:
        return img
    channels = [np.asarray(Image.fromarray(img[..., c].astype(np.float32), mode="F").resize((size, size),
                                                                                             Image.LANCZOS))
                for c in range(3)]
    return np.stack(channels, axis=-1).astype(np.float64)


def background(img, frame=FRAME):
    """The tint's flat skin tone: the median colour of a frame `frame` of the width wide along every edge."""
    h, w = img.shape[:2]
    k = max(1, int(round(min(h, w) * frame)))
    edge = np.concatenate([img[:k].reshape(-1, 3), img[-k:].reshape(-1, 3),
                           img[k:-k, :k].reshape(-1, 3), img[k:-k, -k:].reshape(-1, 3)])
    return np.median(edge, axis=0)


def _features(n):
    """Mask (n, n) of where every tint has strong marks of its own: the eyes (lash lines, brows) and the lips."""
    yy, xx = np.mgrid[0:n, 0:n] / n
    m = (abs(xx - 0.5) < 0.12) & (abs(yy - 0.60) < 0.06)
    for cx in (0.33, 0.67):
        m |= (abs(xx - cx) < 0.12) & (abs(yy - 0.33) < 0.08)
    return m


_LUMA = np.array([0.299, 0.587, 0.114])


def own_kind(img):
    """PAINTED when the NPC's own tint has clearly visible paint, else PLAIN."""
    small = resize(np.asarray(img, dtype=np.float64), OWN_SIZE)
    d = np.abs(small / np.maximum(background(small), 1.0) - 1).max(axis=-1)
    return PAINTED if float((d[~_features(OWN_SIZE)] > OWN_STRONG).mean()) > OWN_SHARE else PLAIN


def donor_kind(img):
    """PAINTED when a corpus tint has any bold mark away from the eyes and lips, else PLAIN."""
    small = resize(np.asarray(img, dtype=np.float64), DONOR_SIZE)
    bg = np.maximum(background(small), 1.0)
    light = (small @ _LUMA) / max(float(bg @ _LUMA), 1.0)
    bold = (np.abs(light - 1) > DONOR_LIGHT) | (np.abs(small[..., 0] / bg[0] - 1) > DONOR_RED)
    return PAINTED if float(bold[~_features(DONOR_SIZE)].mean()) > DONOR_SHARE else PLAIN


def make_tint(own, donor, size, socket=None):
    """The new tint (size, size, 3) uint8: the donor's pattern over its background, on `own`'s background; where
    `socket` (socket_mask, (size, size) from 0 to 1) is set, `own`'s background darkened to SOCKET_SHADE."""
    donor = resize(np.asarray(donor, dtype=np.float64), size)
    own = np.asarray(own, dtype=np.float64)
    bd, bo = background(donor), background(own)
    img = donor / np.maximum(bd, 1.0) * bo
    if socket is not None:
        return shade_sockets(img, bo, socket)
    return np.clip(np.rint(img), 0, 255).astype(np.uint8)


def shade_sockets(img, skin, socket):
    """`img` as uint8 with the skin tone `skin` darkened to SOCKET_SHADE where `socket` (socket_mask) is set."""
    m = np.asarray(socket, dtype=np.float64)[..., None]
    img = np.asarray(img, dtype=np.float64) * (1 - m) + skin * SOCKET_SHADE * m
    return np.clip(np.rint(img), 0, 255).astype(np.uint8)


def socket_mask(uvs, tris, weights, size):
    """(size, size) from 0 to 1: the head's eye-socket skin (`weights` per vertex, 1 in the socket) marked in its
    tint by the head's UVs (`uvs`, (n, 2), v down the image as the game reads it), grown by SOCKET_GROW and faded
    over SOCKET_FEATHER of the side."""
    from scipy import ndimage
    from .render import rasterize
    uvs = np.asarray(uvs, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int64)
    w = np.asarray(weights, dtype=np.float64)
    keep = tris[(w[tris] > 0).any(axis=1)]
    if not len(keep):
        return np.zeros((size, size))
    m, _ = rasterize(uvs[:, 0] * size - 0.5, uvs[:, 1] * size - 0.5, np.zeros(len(uvs)), w, keep, size)
    grow = max(1, int(round(SOCKET_GROW * size)))
    m = ndimage.grey_dilation(m, footprint=_disc(grow))
    return np.clip(ndimage.gaussian_filter(m, SOCKET_FEATHER * size), 0, 1)


def _disc(r):
    y, x = np.mgrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= r * r


def tint_size(donor_shape):
    """The new tint's side: the largest power of two not above the donor's longer side (no upscaling), from MIN_SIZE
    to MAX_SIZE (a DXT1
    texture needs sides that are multiples of 4, and the FaceGen layout is square, so a donor of another shape is
    stretched to the square its UVs fill anyway)."""
    side = max(int(donor_shape[0]), int(donor_shape[1]), 1)
    return int(min(MAX_SIZE, max(MIN_SIZE, 2 ** int(np.floor(np.log2(side))))))


def dds_bytes(img):
    """DXT1 DDS bytes of `img` (h, w, 3) uint8 with a full mip chain down to 4 x 4 (sides powers of two)."""
    from PIL import Image
    levels, cur = [], Image.fromarray(img)
    while True:
        b = io.BytesIO()
        cur.save(b, "DDS", pixel_format="DXT1")
        levels.append(b.getvalue())
        if min(cur.size) <= 4:
            break
        cur = cur.resize((max(4, cur.size[0] // 2), max(4, cur.size[1] // 2)), Image.LANCZOS)
    head = bytearray(levels[0][:128])
    flags = struct.unpack_from("<I", head, 8)[0] | 0x20000 | 0x80000          # MIPMAPCOUNT, LINEARSIZE
    struct.pack_into("<I", head, 8, flags)
    struct.pack_into("<I", head, 20, len(levels[0]) - 128)                     # linear size of the top level
    struct.pack_into("<I", head, 28, len(levels))
    caps = struct.unpack_from("<I", head, 108)[0] | 0x1000 | 0x8 | 0x400000    # TEXTURE, COMPLEX, MIPMAP
    struct.pack_into("<I", head, 108, caps)
    return bytes(head) + b"".join(level[128:] for level in levels)


def record_kind(level):
    """The kind an NPC's record gives (paint_levels' strength), or None when it has no tint layers to tell by."""
    return None if level is None else (PAINTED if level >= PAINT_LAYER else PLAIN)


def write_tint(form, own_path, pools, dst, socket=None, kind=None, redraw=None):
    """Write the new tint for NPC `form` to `dst`, from a donor of its own tint's kind (`pools`: {kind: [(form,
    path)]}, as donor_pools gives one race and sex), its eye sockets shaded dark (`socket`: (uvs, tris,
    weights) of the baked head, from bake's eye_sockets; None leaves them the donor's). `kind`: its kind as its record
    gives it (record_kind); None reads it from its own tint's image (own_kind). `redraw`: for a head with a layout of
    its own (UBE's), turns the finished tint into that layout, before its sockets are shaded by its own UVs. Returns (size, donor path,
    kind), or (None, None, kind) when there is no donor of that kind: the NPC keeps its own tint."""
    own = read_image(Path(own_path))
    k = kind or own_kind(own)
    if not pools.get(k):
        return None, None, k
    _, donor_path = pick(pools[k], form)
    donor = read_image(Path(donor_path))
    size = tint_size(donor.shape)
    mask = socket_mask(*socket, size) if socket is not None else None
    if redraw is None:
        img = make_tint(own, donor, size, mask)
    else:
        img = redraw(make_tint(own, donor, size))
        if mask is not None:
            img = shade_sockets(img, background(np.asarray(own, dtype=np.float64)), mask)
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    try:
        tmp.write_bytes(dds_bytes(img))
        tmp.replace(dst)
    finally:
        tmp.unlink(missing_ok=True)
    return size, str(donor_path), k


# ---------------------------------------------------------------------------------------------------- the donors

def corpus_tints(work, mods_dir, packs=None):
    """The corpus heads' own tints (work/corpus/<race>_<sex>_<layout>.npz: "ids", "mods", "paths"), as
    ({"<race>_<sex>": [(form, path)]}, installed forms, {form: path} of pack heads' tints).

    A head of an installed mod (a folder under `mods_dir`) has its tint loose in that folder or in a BSA there; its
    NPC keeps the tint it has in game, which is that mod's, so its form is in the installed set. A head of a pack
    (`packs`: {name: folder}; recast, folder and COtR packs, not installed) has its tint in the pack's Data tree,
    found from the head file's path (the folder holding its meshes folder) or the pack's folder; that NPC's new tint is
    its own pack tint on its in-game skin tone. Lists are sorted by form, so the choice doesn't depend on file
    order."""
    from .shared import hph
    gamefiles = hph("gamefiles")
    packs = packs or {}
    out, installed, pack_own = {}, set(), {}
    for f in sorted((Path(work) / "corpus").glob("*.npz")):
        try:
            race, sex, _ = f.stem.rsplit("_", 2)
        except ValueError:
            continue
        with np.load(f, allow_pickle=True) as d:
            if "ids" not in d.files or "mods" not in d.files:
                continue
            paths = list(map(str, d["paths"])) if "paths" in d.files else [""] * len(d["ids"])
            rows = list(zip(map(str, d["ids"]), map(str, d["mods"]), paths))
        for form, mod, head in rows:
            rel = tint_rel(form)
            folder = Path(mods_dir) / mod if mods_dir and mod not in packs else None
            if folder is not None and folder.is_dir():
                installed.add(form)
                p = folder / rel.replace("\\", "/")
                if not p.is_file():
                    p = _from_mod_bsa(folder, gamefiles.norm(rel), work)
            else:
                p = _pack_tint(head, packs.get(mod), rel)
                if p is not None:
                    pack_own[form] = str(p)
            if p is not None:
                out.setdefault(f"{race}_{sex}", {})[form] = str(p)
    return {g: sorted(v.items()) for g, v in out.items()}, installed, pack_own


def _pack_tint(head, pack_folder, rel):
    """A pack head's tint: under the Data tree its head file sits in, else under the pack's folder; or None."""
    roots = []
    parts = Path(head).parts if head else ()
    low = [x.lower() for x in parts]
    if "meshes" in low:
        roots.append(Path(*parts[:len(low) - 1 - low[::-1].index("meshes")]))
    if pack_folder:
        roots.append(Path(pack_folder))
    for root in roots:
        p = root / rel.replace("\\", "/")
        if p.is_file():
            return p
    return None


def _from_mod_bsa(folder, key, work):
    """A tint inside one of the mod folder's BSAs, copied to work/tints/donors; None when none has it."""
    from .shared import hph
    gamefiles = hph("gamefiles")
    for b in sorted(Path(folder).glob("*.bsa")):
        try:
            arc = gamefiles.BSA(b)
        except Exception:  # noqa: BLE001 (an archive it can't read has no donor)
            continue
        if key in arc.files:
            p = Path(work) / "tints" / "donors" / Path(folder).name / key
            p.parent.mkdir(parents=True, exist_ok=True)
            data = arc.read(key)
            if not p.is_file() or p.read_bytes() != data:
                p.write_bytes(data)
            return p
    return None


def donor_pools(tints, related, kinds=None):
    """{"<race>_<sex>": {PLAIN: [(form, path)], PAINTED: [...]}}: for each kind, the race and sex's own tints of that
    kind; with fewer than MIN_DONORS, those of every race in its corpus.toml [related] set of that sex; with fewer
    still, the larger of the two that isn't empty. Painted NPCs may then fall back on any tint, plain ones never on a
    painted one (their list may be empty). `kinds`: {path: kind} (default: every tint plain). A race and sex with no
    tints of its own or its set's has no pools."""
    from .corpus import related_races
    kinds = kinds or {}
    races = {g.rsplit("_", 1)[0] for g in tints}
    for races_ in (related or {}).values():
        races.update(races_)
    pools = {}
    for race in sorted(races):
        _, rel = related_races(related or {}, race)
        for sex in "FM":
            own = tints.get(f"{race}_{sex}", [])
            near = sorted({x for r in sorted(set(rel) | {race}) for x in tints.get(f"{r}_{sex}", [])})
            if not near:
                continue
            got = {}
            for k in (PLAIN, PAINTED):
                mine = [x for x in own if kinds.get(x[1], PLAIN) == k]
                theirs = [x for x in near if kinds.get(x[1], PLAIN) == k]
                steps = [mine, theirs] + ([own, near] if k == PAINTED else [])
                got[k] = next((c for c in steps if len(c) >= MIN_DONORS), None) or \
                    max(steps, key=len)                           # fewer than MIN_DONORS: the most there is
            pools[f"{race}_{sex}"] = got
    return pools


def pick(pool, form):
    """The donor (form, path) for NPC `form` from `pool`, seeded by its plugin and object id."""
    from .seed import npc_rng
    plugin, oid = form.split(":")
    return pool[int(npc_rng(plugin, int(oid, 16), SALT).integers(len(pool)))]


def own_tint(g, form, skip=(), base_bsas=None):
    """Path of the tint the game would use for `form`, leaving out the mod folders in `skip`: a loose file or a
    loaded BSA's (copied to a temporary file), else the base game's archives (`base_bsas`, which GameFiles doesn't
    load); None when there is none."""
    rel = tint_rel(form)
    got = g.copies(rel, skip=skip, archives=True)
    if got:
        return str(got[0][1])
    if base_bsas:
        from .shared import hph
        key = hph("gamefiles").norm(rel)
        for arc in reversed(base_bsas):
            if key in arc.files:
                p = Path(_scratch()) / key
                p.parent.mkdir(parents=True, exist_ok=True)
                if not p.is_file():
                    p.write_bytes(arc.read(key))
                return str(p)
    return None


_SCRATCH = None


def _scratch():
    global _SCRATCH
    if _SCRATCH is None:
        import atexit
        import shutil
        import tempfile
        _SCRATCH = tempfile.mkdtemp(prefix="corpus_integrum_tints_")
        atexit.register(shutil.rmtree, _SCRATCH, True)
    return _SCRATCH


def base_archives(g):
    """The base game's texture archives (Skyrim - Textures*.bsa), which GameFiles leaves out."""
    from .shared import hph
    gamefiles = hph("gamefiles")
    data = Path(g.game_data) if getattr(g, "game_data", None) else None
    return [gamefiles.BSA(p) for p in sorted(data.glob("Skyrim - Textures*.bsa"))] if data and data.is_dir() else []
