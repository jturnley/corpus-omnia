"""Race, sex and voice type of every winning NPC record, read from SkQE's plugin database (read-only).

Keep SkQE fresh first: python -I <SkQE>\\update.py --check (rebuild when it says STALE). The database is --skqe,
else the SKQE_DB environment variable, else SkQE's default place below.
"""
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

SKQE_DB = Path(os.environ.get("SKQE_DB") or r"E:\Code\Tools\SkQE\db\skyrim.db")     # set by --skqe
FEMALE = 0x1
USE_TRAITS = 0x1     # ACBS template flags: the face (traits) comes from the template


@dataclass
class Npc:
    form: str            # "Skyrim.esm:013BBD"
    edid: str
    female: bool
    race: str            # editor ID of the race record
    voice: str           # editor ID of the voice type, "" if none
    has_template: bool    # the face comes from a template NPC (TPLT set and the Use Traits flag)
    weight: float = None  # NAM7, 0-100: body weight, which also reshapes the head's neck and jaw


def _key(form):
    plugin, oid = form.rsplit(":", 1)
    return plugin.lower(), int(oid, 16) & 0xFFFFFF


class NoDatabase(Exception):
    """SkQE's plugin database isn't at the path given."""


def load_npcs(db=None):
    """{(plugin lower case, object id): Npc} for every winning NPC_ record."""
    db = Path(db or SKQE_DB)
    if not db.is_file():
        raise NoDatabase(db)
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        edids = dict(con.execute("select form, edid from winning_forms where type in ('RACE', 'VTYP')"))
        refs = {}
        for form, path, ref in con.execute(
                "select form, path, ref from winning_refs where type = 'NPC_' and path in ('RNAM', 'VTCK', 'TPLT')"):
            refs.setdefault(form, {})[path] = ref
        out = {}
        for form, edid, flags, weight, tflags in con.execute(
                "select f.form, f.edid, n.acbs_flags, n.nam7, n.acbs_template_flags from winning_forms f "
                "join winning_npc_ n on n.form_key = f.form_key"):
            r = refs.get(form, {})
            out[_key(form)] = Npc(form, edid or "", bool((flags or 0) & FEMALE), edids.get(r.get("RNAM"), ""),
                                  edids.get(r.get("VTCK"), ""), "TPLT" in r and bool((tflags or 0) & USE_TRAITS),
                                  weight)
        return out
    finally:
        con.close()


def base_race(race):
    """The race a face belongs to: vampire variants share their living race's faces."""
    for suffix in ("RaceVampire", "VampireRace"):
        if race.endswith(suffix):
            return race[: -len(suffix)] + "Race"
    return race


def is_child(race):
    return "child" in race.lower()
