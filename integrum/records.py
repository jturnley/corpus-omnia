"""Race, sex, voice type, weight, skin and template use of every winning NPC record, read straight from the plugins the
game loads (the load order GameFiles gives: MO2's profile, Vortex's or the game's plugins.txt). Nothing else needs
to be installed or built first.

Each plugin's NPC_, RACE and VTYP groups are read on a pool of threads (file reading leaves the GIL); the winners are
then picked in load order, the last plugin holding a record winning, so the result doesn't depend on the thread
count. Only the winners' fields are decoded. A plugin or record that can't be read is left out with a warning naming
the plugin, rather than stopping the step.
"""
import os
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from .i18n import tr

FEMALE = 0x1         # ACBS flags
USE_TRAITS = 0x1     # ACBS template flags: the face (traits) comes from the template
COMPRESSED = 0x00040000
DELETED = 0x20
GROUPS = (b"NPC_", b"RACE", b"VTYP")


@dataclass
class Npc:
    form: str            # "Skyrim.esm:013BBD"
    edid: str
    female: bool
    race: str            # editor ID of the race record
    voice: str           # editor ID of the voice type, "" if none
    has_template: bool    # the face comes from a template NPC (TPLT set and the Use Traits flag)
    weight: float = None  # NAM7, 0-100: body weight, which also reshapes the head's neck and jaw
    skin: str = ""        # WNAM, the skin armor it wears ("Mod.esp:000800"), "" for its race's own (none set, or
                          # the race's skin set again)


def _subrecords(body):
    """(type, data) per subrecord; an XXXX subrecord gives the size of the one after it."""
    pos, big = 0, None
    while pos + 6 <= len(body):
        typ, size = struct.unpack_from("<4sH", body, pos)
        pos += 6
        if typ == b"XXXX":
            big = struct.unpack_from("<I", body, pos)[0]
            pos += size
            continue
        if big is not None:
            size, big = big, None
        yield typ, body[pos:pos + size]
        pos += size


def _zstr(b):
    return b.split(b"\0", 1)[0].decode("cp1252", errors="replace")


def read_plugin(path, groups=GROUPS):
    """(masters, [(group type, raw FormID, record flags, body)]) for the records of `groups` (by default NPC_, RACE
    and VTYP) of one plugin; bodies are still compressed. ([], []) for a file that isn't a plugin."""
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
                    if rtyp == b"GRUP":            # no subgroups in these top groups, but step over one safely
                        p += max(rsize, 24)
                        continue
                    if rtyp == label:
                        out.append((label, fid, flags, data[p + 24:p + 24 + rsize]))
                    p += 24 + rsize
            pos += gsize
    return masters, out


def default_workers():
    """Every logical CPU but two, at least one."""
    return max(1, (os.cpu_count() or 2) - 2)


def _read_safe(path, groups=GROUPS):
    try:
        return read_plugin(path, groups), None
    except (OSError, struct.error, ValueError) as e:
        return ([], []), e


def winners(plugins, workers=None, log=print, groups=GROUPS):
    """{group type: {(defining plugin lower case, object id): (plugin, names, flags, body)}}, the last plugin in
    `plugins` ([(name, path)], load order) holding each record winning. `names`: the plugin's masters, then the plugin
    itself, by which the record's FormIDs are numbered (spelled as the load order spells them). A plugin that can't be
    read is left out, with a warning through `log`."""
    plugins = [(n, p) for n, p in plugins if p]
    with ThreadPoolExecutor(max_workers=workers or default_workers()) as pool:
        read = list(pool.map(lambda item: _read_safe(item[1], groups), plugins))
    canon = {n.lower(): n for n, _ in plugins}
    win = {g: {} for g in groups}
    for (name, _), ((masters, recs), err) in zip(plugins, read):
        if err is not None:
            log(tr("{plugin} couldn't be read ({error}), so its records are left out.").format(
                plugin=name, error=err))
            continue
        names = [canon.get(m.lower(), m) for m in masters] + [name]
        for label, fid, flags, body in recs:
            idx = fid >> 24
            owner = names[idx] if idx < len(names) else name
            win[label][(owner.lower(), fid & 0xFFFFFF)] = (name, names, flags, body)
    return win


class Damaged(Exception):
    """A winning record that can't be decoded; args: the plugin holding it."""


def _decoded(rec):
    plugin, names, flags, body = rec
    try:
        if flags & COMPRESSED:
            body = zlib.decompress(body[4:])
        list(_subrecords(body))
    except (zlib.error, struct.error) as e:
        raise Damaged(plugin, e) from e
    return names, flags, body


def _warn_damaged(log, key, e):
    log(tr("A damaged record in {plugin} ({form}) is left out.").format(
        plugin=e.args[0], form=f"{key[0]}:{key[1]:06X}"))


def _ref(names, v):
    """The (plugin lower case, object id) a FormID field points at, None for a null one."""
    fid = struct.unpack_from("<I", v, 0)[0]
    if not fid:
        return None
    idx = fid >> 24
    return ((names[idx] if idx < len(names) else names[-1]).lower(), fid & 0xFFFFFF)


def _edids(recs, log):
    out = {}
    for key, rec in recs.items():
        try:
            names, flags, body = _decoded(rec)
        except Damaged as e:
            _warn_damaged(log, key, e)
            continue
        if not flags & DELETED:
            out[key] = next((_zstr(v) for t, v in _subrecords(body) if t == b"EDID"), "")
    return out


def _race_skins(recs):
    """{(plugin lower case, object id) of a race: its skin armor's (plugin lower case, object id)}."""
    out = {}
    for key, rec in recs.items():
        try:
            names, flags, body = _decoded(rec)
        except Damaged:
            continue                              # _edids has warned about it
        for t, v in _subrecords(body):
            if t == b"WNAM" and len(v) >= 4:
                out[key] = _ref(names, v)
    return out


HEAD_SLOTS = (30, 31, 41, 42, 43)    # head, hair, long hair, circlet, ears: a skin armor using one carries a head part


def skin_armor_slots(plugins, forms, workers=None, log=print):
    """{form: set of biped slots (30-61) its armor addons use} for the armors `forms` ("Mod.esp:000800") name, from
    the winning ARMO and ARMA records; a form that isn't found is left out."""
    win = winners(plugins, workers, log, groups=(b"ARMO", b"ARMA"))
    out = {}
    for form in forms:
        plugin, oid = form.rsplit(":", 1)
        rec = win[b"ARMO"].get((plugin.lower(), int(oid, 16)))
        if rec is None:
            continue
        try:
            names, flags, body = _decoded(rec)
        except Damaged:
            continue
        slots = set()
        for t, v in _subrecords(body):
            if t != b"MODL" or len(v) != 4:
                continue
            arma = win[b"ARMA"].get(_ref(names, v) or ("", 0))
            if arma is None:
                continue
            try:
                _, _, abody = _decoded(arma)
            except Damaged:
                continue
            for at, av in _subrecords(abody):
                if at in (b"BOD2", b"BODT") and len(av) >= 4:
                    bits = struct.unpack_from("<I", av, 0)[0]
                    slots |= {30 + i for i in range(32) if bits >> i & 1}
        out[form] = slots
    return out


def npcs_from(plugins, workers=None, log=print):
    """{(plugin lower case, object id): Npc} for every winning NPC_ record that isn't deleted. `plugins`:
    [(name, path)] in load order. Warnings about plugins or records that can't be read go to `log`."""
    win = winners(plugins, workers, log)
    races, voices = _edids(win[b"RACE"], log), _edids(win[b"VTYP"], log)
    race_skins = _race_skins(win[b"RACE"])
    canon = {n.lower(): n for n, _ in plugins}
    out = {}
    for key, rec in win[b"NPC_"].items():
        try:
            names, flags, body = _decoded(rec)
        except Damaged as e:
            _warn_damaged(log, key, e)
            continue
        if flags & DELETED:
            continue
        edid, female, tflags, weight, race, voice, template, skin = "", False, 0, None, None, None, False, None
        for t, v in _subrecords(body):
            if t == b"EDID":
                edid = _zstr(v)
            elif t == b"ACBS" and len(v) >= 20:
                female = bool(struct.unpack_from("<I", v, 0)[0] & FEMALE)
                tflags = struct.unpack_from("<H", v, 18)[0]
            elif t == b"NAM7" and len(v) >= 4:
                weight = struct.unpack_from("<f", v, 0)[0]
            elif t == b"RNAM" and len(v) >= 4:
                race = _ref(names, v)
            elif t == b"VTCK" and len(v) >= 4:
                voice = _ref(names, v)
            elif t == b"TPLT" and len(v) >= 4:
                template = True
            elif t == b"WNAM" and len(v) >= 4:
                skin = _ref(names, v)
        out[key] = Npc(f"{canon.get(key[0], key[0])}:{key[1]:06X}", edid, female, races.get(race, ""),
                       voices.get(voice, ""), template and bool(tflags & USE_TRAITS), weight,
                       f"{canon.get(skin[0], skin[0])}:{skin[1]:06X}" if skin and skin != race_skins.get(race) else "")
    return out


def load_npcs(g, workers=None, log=print):
    """{(plugin lower case, object id): Npc} for every winning NPC_ record in the load order of `g`, a
    gamefiles.GameFiles."""
    return npcs_from(g.plugins, workers, log)


def base_race(race):
    """The race a face belongs to: vampire variants share their living race's faces."""
    for suffix in ("RaceVampire", "VampireRace"):
        if race.endswith(suffix):
            return race[: -len(suffix)] + "Race"
    return race


def is_child(race):
    return "child" in race.lower()
