"""Face skin textures a FaceGen head names but the load order doesn't have.

Some NPC mods' heads name their skin textures in race folders (textures\\actors\\character\\bretonfemale\\femalehead.dds)
that only one particular skin mod installs. Without it the game draws the face with no skin texture under the FaceGen
tint, so the face comes out pale and flat next to the body. A head the tools write keeps the textures its FaceGen head
named, except for these: each skin slot (diffuse, normal, subsurface, detail, specular) whose file nothing in the load
order provides takes the NPC's own head texture set instead (its record's FTST), or, when it has none, its race's
default face texture set for its sex (the RACE record's DFTF / DFTM; with none, the first of its face texture sets
for the sex, FTSF / FTSM). An NPC that takes its face from a template is
looked up through the template. A slot whose replacement is missing too keeps its old path, and the head is reported.
The FaceGen tint (slot 6) and the environment slots are never changed.

Only the winning records count, read straight from the plugins the game loads, so the result is the same as the game's
own idea of the NPC. The plugins are read only when some head actually names a missing texture."""
import os
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SLOTS = (0, 1, 2, 3, 7)       # diffuse, normal, subsurface, detail, specular; a texture set's TX0n is slot n
FEMALE = 0x1                  # ACBS flags
USE_TRAITS = 0x1              # ACBS template flags: the face comes from the template
COMPRESSED = 0x00040000
GROUPS = (b"NPC_", b"RACE", b"TXST")
TEMPLATE_DEPTH = 10           # template chains longer than this are treated as loops


def lookup_key(path):
    """The Data-relative, lower-case, backslashed path the game looks a texture up by: NIFs and texture sets may leave
    out the leading "textures\\" (the game adds it) or carry a "data\\" in front."""
    p = path.replace("/", "\\").strip().lstrip("\\").lower()
    if p.startswith("data\\"):
        p = p[5:]
    if not p.startswith("textures\\"):
        p = "textures\\" + p
    return p


def nif_path(path):
    """A texture set's path written the way FaceGen heads name theirs (with "textures\\" in front)."""
    p = path.replace("/", "\\").strip().lstrip("\\")
    return p if p.lower().startswith("textures\\") else "textures\\" + p


BASE_TEXTURE_ARCHIVES = "Skyrim - Textures*.bsa"     # the game loads these through Skyrim.ini, not by plugin name


def base_texture_files(g):
    """The files in the base game's texture archives, which GameFiles leaves out (it only knows the archives named
    after plugins): what the game finds when no mod provides a texture."""
    import gamefiles
    data = Path(g.game_data) if getattr(g, "game_data", None) else None
    if not data or not data.is_dir():
        return set()
    out = set()
    for p in sorted(data.glob(BASE_TEXTURE_ARCHIVES)):
        try:
            out.update(gamefiles.BSA(p).files)
        except (OSError, ValueError, struct.error):
            continue
    return out


class Installed:
    """Whether the game finds a texture, memoised: a loose file, one in an archive a plugin loads, or one in the base
    game's texture archives. `g` is a gamefiles.GameFiles; `base`, the base archives' files (read from the game's
    Data folder when not given)."""

    def __init__(self, g, base=None):
        self.g, self._base, self._known = g, base, {}

    def __call__(self, path):
        key = lookup_key(path)
        if key not in self._known:
            found = bool(self.g.find(key) or self.g.find_archived(key))
            if not found:
                if self._base is None:
                    self._base = base_texture_files(self.g)
                found = key in self._base
            self._known[key] = found
        return self._known[key]


def missing(textures, installed):
    """{slot: path} of the skin slots in `textures` ({slot: path}) whose file isn't installed."""
    return {s: t for s, t in (textures or {}).items() if s in SLOTS and t and not installed(t)}


# ---------------------------------------------------------------- records

def _subrecords(body):
    p, big = 0, None
    while p + 6 <= len(body):
        t = body[p:p + 4]
        size = struct.unpack_from("<H", body, p + 4)[0]
        if big is not None:
            size, big = big, None
        v = body[p + 6:p + 6 + size]
        p += 6 + size
        if t == b"XXXX" and len(v) == 4:
            big = struct.unpack("<I", v)[0]
            continue
        yield t, v


def _zstr(v):
    return v.split(b"\0", 1)[0].decode("cp1252", "replace")


def read_plugin(path, groups=GROUPS):
    """(masters, [(group type, raw FormID, record flags, body)]) of one plugin's records in `groups`."""
    out = []
    with open(path, "rb") as f:
        hdr = f.read(24)
        if len(hdr) < 24 or hdr[:4] != b"TES4":
            return [], out
        size = struct.unpack_from("<I", hdr, 4)[0]
        masters = [_zstr(v) for t, v in _subrecords(f.read(size)) if t == b"MAST"]
        pos = 24 + size
        f.seek(0, 2)
        end = f.tell()
        while pos + 24 <= end:
            f.seek(pos)
            typ, gsize, label = struct.unpack("<4sI4s", f.read(12))
            if typ != b"GRUP" or gsize < 24:
                break
            if label in groups:
                f.seek(pos + 24)
                data = f.read(gsize - 24)
                p = 0
                while p + 24 <= len(data):
                    rtyp, rsize, flags, fid = struct.unpack_from("<4sIII", data, p)
                    if rtyp == b"GRUP":
                        p += max(rsize, 24)
                        continue
                    if rtyp == label:
                        out.append((label, fid, flags, data[p + 24:p + 24 + rsize]))
                    p += 24 + rsize
            pos += gsize
    return masters, out


def _read_safe(path):
    try:
        return read_plugin(path)
    except (OSError, struct.error, ValueError):
        return [], []


def _ref(names, v):
    if len(v) < 4:
        return None
    fid = struct.unpack_from("<I", v, 0)[0]
    if not fid:
        return None
    idx = fid >> 24
    return ((names[idx] if idx < len(names) else names[-1]).lower(), fid & 0xFFFFFF)


def _body(flags, body):
    return zlib.decompress(body[4:]) if flags & COMPRESSED else body


class Records:
    """The winning NPC_, RACE and TXST records of a load order, decoded on demand. `plugins`: [(name, path)] in load
    order. Plugins are read on a pool of threads (file reading leaves the GIL); the winners are picked in load order
    afterwards, so the result doesn't depend on the thread count."""

    def __init__(self, plugins, workers=None):
        plugins = [(n, p) for n, p in plugins if p]
        with ThreadPoolExecutor(max_workers=workers or max(1, (os.cpu_count() or 2) - 2)) as pool:
            read = list(pool.map(lambda item: _read_safe(item[1]), plugins))
        canon = {n.lower(): n for n, _ in plugins}
        self.win = {g: {} for g in GROUPS}
        for (name, _), (masters, recs) in zip(plugins, read):
            names = [canon.get(m.lower(), m) for m in masters] + [name]
            for label, fid, flags, body in recs:
                idx = fid >> 24
                owner = names[idx] if idx < len(names) else name
                self.win[label][(owner.lower(), fid & 0xFFFFFF)] = (names, flags, body)
        self._sets = {}

    def _decoded(self, group, key):
        rec = self.win[group].get(key)
        if rec is None:
            return None, None
        names, flags, body = rec
        try:
            return names, _body(flags, body)
        except zlib.error:
            return None, None

    def npc(self, key):
        """{female, race, ftst, template, traits} of NPC `key`, or None."""
        names, body = self._decoded(b"NPC_", key)
        if body is None:
            return None
        d = {"female": False, "race": None, "ftst": None, "template": None, "traits": False}
        for t, v in _subrecords(body):
            if t == b"ACBS" and len(v) >= 20:
                d["female"] = bool(struct.unpack_from("<I", v, 0)[0] & FEMALE)
                d["traits"] = bool(struct.unpack_from("<H", v, 18)[0] & USE_TRAITS)
            elif t == b"RNAM":
                d["race"] = _ref(names, v)
            elif t == b"FTST":
                d["ftst"] = _ref(names, v)
            elif t == b"TPLT":
                d["template"] = _ref(names, v)
        return d

    def race_face(self, race, female):
        """The race's default face texture set for the sex, or, when it names none (vanilla Breton men, for one),
        the first of its face texture sets for the sex; None when it has neither."""
        names, body = self._decoded(b"RACE", race)
        if body is None:
            return None
        default, listed = (b"DFTF", b"FTSF") if female else (b"DFTM", b"FTSM")
        subs = list(_subrecords(body))
        return (next((_ref(names, v) for t, v in subs if t == default and _ref(names, v)), None)
                or next((_ref(names, v) for t, v in subs if t == listed and _ref(names, v)), None))

    def texture_set(self, key):
        """(editor ID, {slot: path}) of texture set `key`, or None."""
        if key not in self._sets:
            names, body = self._decoded(b"TXST", key)
            got = None
            if body is not None:
                edid, slots = "", {}
                for t, v in _subrecords(body):
                    if t == b"EDID":
                        edid = _zstr(v)
                    elif t[:3] == b"TX0" and t[3:4].isdigit():
                        path = _zstr(v)
                        if path:
                            slots[int(t[3:4])] = nif_path(path)
                got = (edid or f"{key[0]}:{key[1]:06X}", slots)
            self._sets[key] = got
        return self._sets[key]

    def face_sets(self, npc_key):
        """The texture sets to take a face's skin from, best first: [(editor ID, {slot: path})]: the NPC's own head
        texture set, then its race's default face set for its sex. An NPC that takes its face from a template NPC is
        read through it."""
        d, seen = self.npc(npc_key), {npc_key}
        while d and d["traits"] and d["template"] and d["template"] not in seen and len(seen) < TEMPLATE_DEPTH:
            seen.add(d["template"])
            t = self.npc(d["template"])
            if t is None:            # a leveled list or a missing NPC: the record's own fields are all there is
                break
            d = t
        if d is None:
            return []
        out = []
        for key in (d["ftst"], self.race_face(d["race"], d["female"]) if d["race"] else None):
            got = self.texture_set(key) if key else None
            if got and got not in out:
                out.append(got)
        return out


def plan(head_textures, npc_of, installed, records):
    """For each FaceGen key in `head_textures` ({key: {slot: path}} of the head shape's textures) that names a skin
    texture that isn't installed: {key: {"textures": {slot: new path}, "missing": {slot: old path}, "from": [editor
    IDs], "unfixed": {slot: old path}}}. `npc_of(key)` gives the NPC record's (plugin lower, object id); `installed`
    is an Installed; `records` a Records, or a function returning one (so the plugins are only read when needed)."""
    out = {}
    for key in sorted(head_textures):
        gone = missing(head_textures[key], installed)
        if not gone:
            continue
        if callable(records):
            records = records()
        npc = npc_of(key)
        sets = records.face_sets(npc) if npc else []
        new, used, unfixed = {}, [], {}
        for slot, old in sorted(gone.items()):
            pick = next(((edid, s[slot]) for edid, s in sets if s.get(slot) and installed(s[slot])), None)
            if pick:
                new[slot] = pick[1]
                if pick[0] not in used:
                    used.append(pick[0])
            else:
                unfixed[slot] = old
        out[key] = {"textures": new, "missing": gone, "from": used, "unfixed": unfixed}
    return out


def detail(fix):
    """The report's English note for a head `plan` changed (codes and paths, not for translation)."""
    parts = []
    if fix["textures"]:
        parts.append("skin textures not installed ({old}); now {new} from {sets}".format(
            old=", ".join(fix["missing"][s] for s in sorted(fix["textures"])),
            new=", ".join(fix["textures"][s] for s in sorted(fix["textures"])),
            sets=", ".join(fix["from"])))
    if fix["unfixed"]:
        parts.append("skin textures not installed, and no texture set of the NPC has them: "
                     + ", ".join(fix["unfixed"][s] for s in sorted(fix["unfixed"])))
    return "; ".join(parts)
