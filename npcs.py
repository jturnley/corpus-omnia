"""NPC records: find the winning record behind a FaceGen head, and write override plugins
that give converted NPCs High Poly Head+'s head part (or, for Corpus Translatum's UBE heads, UBE's head parts and
race: see translatum/ubenpcs.py).

A vanilla head part (FemaleHeadNord and friends) points at the vanilla head mesh and TRIs,
shared by every NPC on that head and by the player, so it can't be switched by replacing
files. Instead each converted NPC gets HPH+'s own head part (FemaleHead_HPHP) in place of
its Face head part, through a small override plugin.

The overrides copy the winning record byte for byte and change only its head part list
(PNAM). FormIDs inside a record are numbered by the master list of the plugin it came
from, so each output plugin carries that plugin's masters in the same order, then the
plugin itself, then HPHP.esp: every copied FormID keeps meaning what it meant. That is
why there is one output plugin per plugin that owns a winning record.

Names are copied the same way. In a localized plugin (TES4 flag 0x80: Skyrim.esm, the DLCs, Creation Club
plugins) an NPC's FULL and SHRT hold a 4-byte ID into the plugin's string tables
(Strings\\<plugin>_<language>.STRINGS), not the text. An override plugin that isn't localized itself would show
those 4 bytes as the name. So an output plugin whose source is localized is localized too, and gets string tables of
its own with the source's entries for those IDs, in every language the source ships (see localized_strings)."""
import os
import struct
import zlib

from headparts import _subrecords, _zstr, COMPRESSED, DELETED

FEMALE = 0x01          # ACBS flags
USE_TRAITS = 0x0001    # ACBS template flags: looks come from the template
ESL = 0x200            # TES4 flag: light plugin
LOCALIZED = 0x80       # TES4 flag: text fields hold string table IDs
STRING_TABLES = ("strings", "dlstrings", "ilstrings")
LSTRING_FIELDS = {b"FULL", b"SHRT"}    # an NPC_'s localized fields, both in the .STRINGS table


def _header(f):
    """(masters, offset past the TES4 record, TES4 flags), or (None, 0, 0) for a file that isn't a plugin."""
    hdr = f.read(24)
    if hdr[:4] != b"TES4":
        return None, 0, 0
    size, flags = struct.unpack_from("<II", hdr, 4)
    body = f.read(size)
    return [_zstr(v) for t, v in _subrecords(body) if t == b"MAST"], 24 + size, flags


def _masters(f):
    masters, pos, _ = _header(f)
    return masters, pos


def _npc_records(path, sig=b"NPC_", flags_out=None):
    """(masters, [(raw formid, header, body)]) for every record of type `sig` in the plugin. `flags_out`, a list,
    gets the plugin's TES4 flags."""
    out = []
    with open(path, "rb") as f:
        masters, pos, flags = _header(f)
        if flags_out is not None:
            flags_out.append(flags)
        if masters is None:
            return [], out
        f.seek(0, 2)
        end = f.tell()
        while pos + 24 <= end:
            f.seek(pos)
            typ, gsize, label = struct.unpack("<4sI4s", f.read(12))
            if typ != b"GRUP":
                break
            if label == sig:
                f.seek(pos + 24)
                data = f.read(gsize - 24)
                p = 0
                while p + 24 <= len(data):
                    rtyp, size, flags, fid = struct.unpack_from("<4sIII", data, p)
                    if rtyp == sig:
                        out.append((fid, data[p:p + 24], data[p + 24:p + 24 + size]))
                    p += 24 + size
            pos += gsize
    return masters, out


def load_winners(plugins, wanted):
    """plugins: [(name, path)] in load order; wanted: {(defining plugin lower, object id)}.
    Returns {key: winner} where winner = {plugin, masters, header, body, localized}."""
    win = {}
    for name, path in plugins:
        flags = []
        masters, recs = _npc_records(path, flags_out=flags)
        for fid, hdr, body in recs:
            idx = fid >> 24
            owner = masters[idx] if idx < len(masters) else name
            key = (owner.lower(), fid & 0xFFFFFF)
            if key in wanted:
                win[key] = {"plugin": name, "masters": masters, "header": hdr, "body": body,
                            "localized": bool(flags and flags[0] & LOCALIZED)}
    return win


CHILD = 0x04           # RACE DATA flags


def load_child_races(plugins):
    """{(defining plugin lower, object id)} of races flagged Child, as the winning records say."""
    flags = {}
    for name, path in plugins:
        masters, recs = _npc_records(path, b"RACE")
        for fid, hdr, body in recs:
            idx = fid >> 24
            owner = masters[idx] if idx < len(masters) else name
            if struct.unpack_from("<I", hdr, 8)[0] & COMPRESSED:
                body = zlib.decompress(body[4:])
            for t, v in _subrecords(body):
                if t == b"DATA" and len(v) >= 36:
                    flags[(owner.lower(), fid & 0xFFFFFF)] = struct.unpack_from("<I", v, 32)[0]
                    break
    return {k for k, f in flags.items() if f & CHILD}


def decode(w):
    """The winner's body, uncompressed, and a summary of the fields we use."""
    flags = struct.unpack_from("<I", w["header"], 8)[0]
    body = zlib.decompress(w["body"][4:]) if flags & COMPRESSED else w["body"]
    info = {"deleted": bool(flags & DELETED), "female": False, "traits": False, "head_parts": []}
    names = w["masters"] + [w["plugin"]]
    for t, v in _subrecords(body):
        if t == b"ACBS" and len(v) >= 20:
            info["female"] = bool(struct.unpack_from("<I", v, 0)[0] & FEMALE)
            tf = struct.unpack_from("<H", v, 18)[0]
            info["traits_flag"] = bool(tf & USE_TRAITS)
        elif t == b"RNAM" and len(v) == 4:
            fid = struct.unpack("<I", v)[0]
            info["race"] = (names[min(fid >> 24, len(names) - 1)].lower(), fid & 0xFFFFFF)
        elif t == b"TPLT":
            info["template"] = True
        elif t == b"PNAM" and len(v) == 4:
            fid = struct.unpack("<I", v)[0]
            owner = names[min(fid >> 24, len(names) - 1)]       # past the masters: the plugin itself
            info["head_parts"].append((owner.lower(), fid & 0xFFFFFF))
    info["traits"] = info.get("traits_flag", False) and info.get("template", False)
    return body, info


# NPC_ subrecords that follow the head part list, in Creation Kit order
_AFTER_PNAM = {b"HCLF", b"ZNAM", b"GNAM", b"NAM5", b"NAM6", b"NAM7", b"NAM8", b"CSDT", b"CSDI", b"CSDC",
               b"CSCR", b"DOFT", b"SOFT", b"DPLT", b"CRIF", b"FTST", b"QNAM", b"NAM9", b"NAMA", b"TINI",
               b"TINC", b"TINV", b"TIAS"}


def _iter_raw(body):
    """(type, raw bytes including header) per subrecord, keeping an XXXX size prefix
    attached to the subrecord it sizes."""
    pos = 0
    while pos + 6 <= len(body):
        typ, size = struct.unpack_from("<4sH", body, pos)
        if typ == b"XXXX":
            big = struct.unpack_from("<I", body, pos + 6)[0]
            nxt = pos + 6 + size
            end = nxt + 6 + big
            yield body[nxt:nxt + 4], body[pos:end]
            pos = end
            continue
        yield typ, body[pos:pos + 6 + size]
        pos += 6 + size


def _female_defaults(body, names):
    """The head parts a RACE record gives women who list none of that type: [(defining plugin lower, object id)]."""
    sex, out = None, []
    for t, v in _subrecords(body):
        if t in (b"MNAM", b"FNAM") and not v:       # empty: which sex the data after it is for
            sex = t
        elif t == b"HEAD" and sex == b"FNAM" and len(v) == 4:
            fid = struct.unpack("<I", v)[0]
            out.append((names[min(fid >> 24, len(names) - 1)].lower(), fid & 0xFFFFFF))
    return out


def load_races(plugins, defaults=None):
    """{(defining plugin lower, object id): (editor id, defining plugin's name)} of every race, as the winning
    records name them. `defaults`, a dict, gets each race's default female head parts (_female_defaults)."""
    out = {}
    for name, path in plugins:
        masters, recs = _npc_records(path, b"RACE")
        for fid, hdr, body in recs:
            idx = fid >> 24
            owner = masters[idx] if idx < len(masters) else name
            if struct.unpack_from("<I", hdr, 8)[0] & COMPRESSED:
                body = zlib.decompress(body[4:])
            edid = next((_zstr(v) for t, v in _subrecords(body) if t == b"EDID"), None)
            key = (owner.lower(), fid & 0xFFFFFF)
            if edid or key not in out:
                out[key] = (edid or (out.get(key) or ("", ""))[0], owner)
            if defaults is not None:
                defaults[key] = _female_defaults(body, masters + [name])
    return out


def swap_face(body, w, is_face, new_part):
    """Body with every Face head part removed from PNAM and `new_part` (a FormID in the
    output plugin's numbering) added where the head part list sits."""
    return rewrite(body, w, is_face, [new_part])


def rewrite(body, w, drop_part, new_parts, race=None, drop=()):
    """Body with every head part `drop_part` says yes to (given its (defining plugin lower, object id)) removed from
    PNAM and `new_parts` (FormIDs in the output plugin's numbering) added where the head part list sits; with `race`
    (a FormID in the same numbering) as its race (RNAM); and without the subrecords whose types are in `drop`."""
    names = w["masters"] + [w["plugin"]]
    out, placed = [], False
    new = b"".join(b"PNAM" + struct.pack("<HI", 4, p) for p in new_parts)
    last_dnam = None
    for typ, raw in _iter_raw(body):
        if typ in drop:
            continue
        if typ == b"RNAM" and race is not None and len(raw) == 10:
            out.append(b"RNAM" + struct.pack("<HI", 4, race))
            continue
        if typ == b"PNAM" and len(raw) == 10:
            fid = struct.unpack_from("<I", raw, 6)[0]
            # An index past the masters means the plugin itself, whatever its number; the output has more masters,
            # so the part gets that plugin's own index there.
            idx = min(fid >> 24, len(names) - 1)
            if drop_part((names[idx].lower(), fid & 0xFFFFFF)):
                continue
            if not placed:
                out.append(new)
                placed = True
            out.append(raw[:6] + struct.pack("<I", (idx << 24) | (fid & 0xFFFFFF)))
            continue
        if not placed and typ in _AFTER_PNAM:
            out.append(new)
            placed = True
        out.append(raw)
        if typ == b"DNAM":
            last_dnam = len(out)
    if not placed:
        out.insert(last_dnam if last_dnam is not None else len(out), new)
    return b"".join(out)


def _sub(typ, data):
    return typ + struct.pack("<H", len(data)) + data


# ---------------------------------------------------------------- string tables (localized plugins)

def read_string_table(data, ext):
    """{id: raw bytes, without the terminating NUL} of a .STRINGS / .DLSTRINGS / .ILSTRINGS file. In .STRINGS an
    entry is NUL-terminated; in the other two it has a 4-byte length first."""
    count, size = struct.unpack_from("<II", data, 0)
    base = 8 + 8 * count
    out = {}
    for i in range(count):
        sid, off = struct.unpack_from("<II", data, 8 + 8 * i)
        p = base + off
        if ext == "strings":
            end = data.find(b"\0", p)
            out[sid] = data[p:end if end >= 0 else len(data)]
        else:
            n = struct.unpack_from("<I", data, p)[0]
            out[sid] = data[p + 4:p + 4 + n].split(b"\0", 1)[0]
    return out


def write_string_table(entries, ext):
    """The bytes of a string table file holding `entries` ({id: raw bytes}), sorted by ID."""
    directory, blob = [], bytearray()
    for sid in sorted(entries):
        directory.append(struct.pack("<II", sid, len(blob)))
        text = entries[sid] + b"\0"
        blob += text if ext == "strings" else struct.pack("<I", len(text)) + text
    return struct.pack("<II", len(entries), len(blob)) + b"".join(directory) + bytes(blob)


def lstring_ids(body):
    """The string table IDs an NPC_ body's localized fields (FULL, SHRT) hold; 0 means no text."""
    return {struct.unpack_from("<I", v)[0] for t, v in _subrecords(body) if t in LSTRING_FIELDS and len(v) == 4} - {0}


def localized_strings(g, plugin, bodies):
    """{language: {id: raw bytes}}: the source plugin's .STRINGS entries for the IDs in `bodies`, for every language
    the load order has tables of (loose files win over archives; the base game's are in Skyrim - Interface.bsa).
    An ID a language's table lacks is left out, as the game would show it blank. {} when the plugin has no tables."""
    want = set().union(*(lstring_ids(b) for b in bodies)) if bodies else set()
    stem = os.path.splitext(plugin)[0].lower() + "_"
    found = {}                                                 # language -> bytes, the copy the game uses
    archives = list(getattr(g, "bsas", []))
    extra = g.find("Skyrim - Interface.bsa") if hasattr(g, "find") else None
    if extra and extra not in archives:
        archives.insert(0, extra)
    for p in archives:                                         # later archives win
        for key in g.bsa(p).files:
            name = key.rsplit("\\", 1)[-1]
            if key.startswith("strings\\") and name.startswith(stem) and name.endswith(".strings"):
                found[name[len(stem):-len(".strings")]] = (p, key)
    for key, path in g.walk("strings").items():                # loose files win
        name = key.rsplit("\\", 1)[-1]
        if name.startswith(stem) and name.endswith(".strings"):
            found[name[len(stem):-len(".strings")]] = path
    out = {}
    for lang, src in sorted(found.items()):
        data = g.read_archived(*src) if isinstance(src, tuple) else src.read_bytes()
        table = read_string_table(data, "strings")
        out[lang] = {sid: table[sid] for sid in want if sid in table}
    return out


def strings_for(g, winner, bodies):
    """The `strings` argument of write_plugin for override records copied from `winner`'s plugin: None when that
    plugin isn't localized, else its entries for the records' names (an empty English set when it ships no tables,
    so the game finds the files it looks for and shows the names blank, as it does for the source)."""
    if not winner.get("localized"):
        return None
    return localized_strings(g, winner["plugin"], bodies) or {"english": {}}


def write_plugin(path, masters, records, author="Corpus Renovatum", strings=None):
    """An ESL-flagged plugin of NPC_ overrides. records: [(header, body)], body uncompressed. With `strings`
    ({language: {id: raw bytes}}, see localized_strings) the plugin is localized, and its string tables are written
    to Strings\\ beside it (an empty .DLSTRINGS and .ILSTRINGS too: the game reads all three)."""
    hedr = struct.pack("<fII", 1.71, len(records) + 1, 0x800)
    tes4 = _sub(b"HEDR", hedr) + _sub(b"CNAM", author.encode("cp1252") + b"\0")
    for m in masters:
        tes4 += _sub(b"MAST", m.encode("cp1252") + b"\0") + _sub(b"DATA", b"\0" * 8)
    head = struct.pack("<4sIIIIHH", b"TES4", len(tes4), ESL | (LOCALIZED if strings is not None else 0),
                       0, 0, 44, 0) + tes4
    recs = b""
    for hdr, body in records:
        typ, _, flags, fid, vc, ver, unk = struct.unpack("<4sIIIIHH", hdr)
        recs += struct.pack("<4sIIIIHH", typ, len(body), flags & ~COMPRESSED, fid, vc, ver, unk) + body
    grup = struct.pack("<4sI4sIII", b"GRUP", 24 + len(recs), b"NPC_", 0, 0, 0) + recs
    with open(path, "wb") as f:
        f.write(head + grup)
    if strings is not None:
        folder = os.path.join(os.path.dirname(os.fspath(path)), "Strings")
        os.makedirs(folder, exist_ok=True)
        stem = os.path.splitext(os.path.basename(os.fspath(path)))[0]
        for lang, entries in strings.items():
            for ext in STRING_TABLES:
                with open(os.path.join(folder, f"{stem}_{lang}.{ext}"), "wb") as f:
                    f.write(write_string_table(entries if ext == "strings" else {}, ext))
