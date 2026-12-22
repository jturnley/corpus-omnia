"""Corpus Translatum's UBE NPC overrides (phase 3): the UBE twin of each race, and an NPC record rewritten with UBE's
race, face and mouth head parts and no skin of its own, every FormID numbered by the output plugin's masters.

    python -I tests/test_translatum_ubenpcs.py
"""
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import npcs  # noqa: E402
from headparts import _subrecords  # noqa: E402
from translatum import ubenpcs  # noqa: E402

SKYRIM, UBE = "Skyrim.esm", "UBE_AllRace.esp"
NORD, NORD_V, KHAJIIT = (SKYRIM.lower(), 0x13746), (SKYRIM.lower(), 0x88794), (SKYRIM.lower(), 0x13745)
UBE_NORD, UBE_NORD_V = (UBE.lower(), 0x5A184), (UBE.lower(), 0x5A185)
RACES = {NORD: ("NordRace", SKYRIM), NORD_V: ("NordRaceVampire", SKYRIM), KHAJIIT: ("KhajiitRace", SKYRIM),
         UBE_NORD: ("00UBE_NordRace", UBE), UBE_NORD_V: ("00UBE_NordRaceVampire", UBE)}
# head parts, by editor id lower, as headparts.load_head_parts gives them
RECS = {
    "femaleheadnord": {"key": (SKYRIM.lower(), 0x1000), "type": "face", "plugin": SKYRIM, "model": "f.nif"},
    "femalemouthhumanoiddefault": {"key": (SKYRIM.lower(), 0x1001), "type": "misc", "plugin": SKYRIM,
                                   "model": r"Actors\Character\Character Assets\MouthHumanF.nif"},
    "femaleeyeshumanblue": {"key": (SKYRIM.lower(), 0x1002), "type": "eyes", "plugin": SKYRIM, "model": "e.nif"},
    "hairfemalenord01": {"key": (SKYRIM.lower(), 0x1003), "type": "hair", "plugin": SKYRIM, "model": "h.nif"},
    "00ube_femalehead": {"key": (UBE.lower(), 0x144EA), "type": "face", "plugin": UBE, "model": "u.nif"},
    "00ube_femalemouth": {"key": (UBE.lower(), 0x19426), "type": "misc", "plugin": UBE,
                          "model": r"!UBE\Mouth\MouthHumanF_tangent.nif"},
}
for _edid, _r in RECS.items():
    _r["edid"] = _edid


def sub(t, data):
    return t + struct.pack("<H", len(data)) + data


def fid(n):
    return struct.pack("<I", n)


def npc_body():
    """An NPC record from "Mod.esp" (masters Skyrim.esm), on NordRace, with a face, a mouth, eyes and hair, and a
    skin armor of its own."""
    return b"".join([sub(b"EDID", b"Lydia2\0"), sub(b"ACBS", struct.pack("<I", 1) + b"\0" * 20),
                     sub(b"RNAM", fid(0x00013746)), sub(b"WNAM", fid(0x01000D62)), sub(b"DNAM", b"\0" * 52),
                     sub(b"PNAM", fid(0x00001000)), sub(b"PNAM", fid(0x00001001)), sub(b"PNAM", fid(0x00001002)),
                     sub(b"PNAM", fid(0x00001003)), sub(b"HCLF", fid(0)), sub(b"QNAM", b"\0" * 12)])


def winner(body):
    return {"plugin": "Mod.esp", "masters": [SKYRIM], "header": b"NPC_" + struct.pack("<IIIIHH", len(body), 0,
                                                                                         0x01000D63, 0, 44, 0),
            "body": body, "localized": False}


def test_each_race_has_its_ube_twin():
    twins = ubenpcs.ube_races(RACES)
    assert twins[NORD] == UBE_NORD and twins[NORD_V] == UBE_NORD_V
    assert twins[UBE_NORD] == UBE_NORD                     # already on UBE's race
    assert KHAJIIT not in twins


def test_the_override_sets_ubes_race_and_head_parts_and_drops_the_skin():
    by_key = {r["key"]: r for r in RECS.values()}
    p = {"winner": winner(npc_body()), "body": npc_body(), "race": (UBE_NORD, UBE),
         "face": RECS["00ube_femalehead"], "mouth": RECS["00ube_femalemouth"],
         "drop": lambda key: (by_key.get(key) or {}).get("type") == "face" or ubenpcs.is_mouth(by_key.get(key))}
    masters = [SKYRIM, "Mod.esp"]
    body = ubenpcs.override(p, masters)
    assert masters == [SKYRIM, "Mod.esp", UBE]                       # UBE's plugin added once, for race and parts
    subs = list(_subrecords(body))
    types = [t for t, _ in subs]
    assert b"WNAM" not in types
    assert [struct.unpack("<I", v)[0] for t, v in subs if t == b"RNAM"] == [0x0205A184]
    parts = [struct.unpack("<I", v)[0] for t, v in subs if t == b"PNAM"]
    assert parts == [0x020144EA, 0x02019426, 0x00001002, 0x00001003], [hex(x) for x in parts]
    assert types.index(b"PNAM") > types.index(b"DNAM") and types[-2:] == [b"HCLF", b"QNAM"]
    with tempfile.TemporaryDirectory() as d:                         # and it writes as a plugin that reads back
        path = Path(d) / "UBE NPCs - Mod.esp"
        npcs.write_plugin(path, masters, [(p["winner"]["header"], body)], author="Corpus Translatum")
        got_masters, recs = npcs._npc_records(path)
        assert got_masters == masters and recs[0][2] == body


def test_heads_whose_npc_cant_move_are_not_converted():
    import corpus_renovatum as reno
    saved = npcs.load_races, npcs.load_winners
    women = {(SKYRIM.lower(), 0xA1): NORD, (SKYRIM.lower(), 0xA2): KHAJIIT}

    def winners(plugins, wanted):
        out = {}
        for key in wanted:
            body = npc_body()
            if women.get(key) == KHAJIIT:
                body = body.replace(sub(b"RNAM", fid(0x00013746)), sub(b"RNAM", fid(0x00013745)))
            if key in women:
                out[key] = winner(body)
        return out
    npcs.load_races, npcs.load_winners = (lambda plugins, defaults=None: RACES), winners
    try:
        keys = [rf"meshes\actors\character\facegendata\facegeom\skyrim.esm\{n:08x}.nif" for n in (0xA1, 0xA2, 0xA3)]
        action, reason = {k: "hphp" for k in keys}, {}
        plans = ubenpcs.plan(type("G", (), {"plugins": []})(), {}, action, reason, keys, RECS, reno._facegen_npc)
        assert set(plans) == {keys[0]} and plans[keys[0]]["race_name"] == "00UBE_NordRace"
        assert action[keys[1]] is None and "no UBE race for KhajiitRace" in reason[keys[1]]
        assert action[keys[2]] is None and "no NPC record" in reason[keys[2]]
        bare = dict(RECS)
        del bare["00ube_femalemouth"]
        action = {k: "hphp" for k in keys}
        assert ubenpcs.plan(None, {}, action, reason, keys, bare, reno._facegen_npc) == {}
        assert all(v is None for v in action.values()) and "UBE_AllRace.esp" in reason[keys[0]]
    finally:
        npcs.load_races, npcs.load_winners = saved


def test_the_heads_step_runs_renovatum_with_ube_as_the_destination():
    import corpus_renovatum as reno
    from translatum import ubeheads
    seen, real = [], reno.main
    reno.main = lambda argv, **kw: seen.append((argv, kw))
    try:
        rc = ubeheads.main(["--mo2", "M", "--physics", "--vanilla", "--only", "AI", "--accept-personal-use"])
    finally:
        reno.main = real
    (argv, kw), = seen
    assert rc == 0 and argv[0] == "both" and argv[1:3] == ["--mo2", "M"]
    assert "--vanilla" in argv and argv[argv.index("--only") + 1] == "AI" and "--accept-personal-use" in argv
    assert kw["target"] == "ube" and kw["out_name"] == "Corpus Translatum UBE Heads"
    try:
        reno.parse_args(["hphp", "--mo2", "M", "--target", "ube"])       # no longer a Renovatum option
        raise AssertionError("--target was accepted")
    except SystemExit:
        pass


def test_parts_the_old_race_supplied_are_listed_outright():
    """A record without eyes takes its race's; UBE's race has others, so the head's own go into the override."""
    import corpus_renovatum as reno
    blue, hair = RECS["femaleeyeshumanblue"], RECS["hairfemalenord01"]
    body = npc_body().replace(sub(b"PNAM", fid(0x1002)), b"").replace(sub(b"PNAM", fid(0x1003)), b"")
    key = r"meshes\actors\character\facegendata\facegeom\skyrim.esm\000000a1.nif"

    def races(plugins, defaults=None):
        defaults[NORD] = [blue["key"], hair["key"], RECS["femaleheadnord"]["key"]]
        return RACES
    saved = npcs.load_races, npcs.load_winners
    npcs.load_races, npcs.load_winners = races, lambda plugins, wanted: {w: winner(body) for w in wanted}
    try:
        info = {key: {"shapes": ["FemaleHeadNord", "FemaleEyesHumanBlue"]}}         # the hair isn't in the head
        plans = ubenpcs.plan(type("G", (), {"plugins": []})(), info, {key: "hphp"}, {}, [key], RECS,
                             reno._facegen_npc)
        assert plans[key]["inherited"] == [blue] and plans[key]["lacking"] == []
        masters = [SKYRIM, "Mod.esp"]
        parts = [struct.unpack("<I", v)[0] for t, v in _subrecords(ubenpcs.override(plans[key], masters))
                 if t == b"PNAM"]
        assert parts == [0x020144EA, 0x02019426, 0x00001002], [hex(x) for x in parts]
        # a record listing hair the head doesn't have: they come from different mods
        body = npc_body()
        plans = ubenpcs.plan(type("G", (), {"plugins": []})(), info, {key: "hphp"}, {}, [key], RECS,
                             reno._facegen_npc)
        assert plans[key]["lacking"] == ["hairfemalenord01"] and plans[key]["inherited"] == []
    finally:
        npcs.load_races, npcs.load_winners = saved


def test_race_defaults_are_the_womens():
    race = b"".join([sub(b"EDID", b"NordRace\0"), sub(b"MNAM", b""), sub(b"HEAD", fid(0x1)), sub(b"FNAM", b""),
                     sub(b"HEAD", fid(0x1002)), sub(b"HEAD", fid(0x01000005))])
    assert npcs._female_defaults(race, [SKYRIM, "Mod.esp"]) == [("skyrim.esm", 0x1002), ("mod.esp", 5)]


def test_an_index_past_the_masters_means_the_plugin_itself():
    body = npc_body().replace(sub(b"PNAM", fid(0x1002)), sub(b"PNAM", fid(0x09000004)))
    assert ("mod.esp", 4) in npcs.decode(winner(body))[1]["head_parts"]
    out = npcs.rewrite(body, winner(body), lambda key: False, [])
    assert 0x01000004 in [struct.unpack("<I", v)[0] for t, v in _subrecords(out) if t == b"PNAM"]


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
