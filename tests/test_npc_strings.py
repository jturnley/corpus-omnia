"""npcs: override plugins copied from a localized plugin keep their NPCs' names.

    python -I tests/test_npc_strings.py
"""
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import npcs  # noqa: E402


def _sub(t, v):
    return t + struct.pack("<H", len(v)) + v


def _header(fid=0x00013BBD):
    return struct.pack("<4sIIIIHH", b"NPC_", 0, 0, fid, 0, 44, 0)


BODY = _sub(b"EDID", b"Esbern\0") + _sub(b"FULL", struct.pack("<I", 0x1234)) + _sub(b"SHRT", struct.pack("<I", 0x99))


class FakeGames:
    """The parts of gamefiles.GameFiles that localized_strings reads: archives in load order and loose files."""

    def __init__(self, tmp, loose=None, archived=None):
        self.bsas = ["a.bsa"] if archived else []
        self._archived = archived or {}
        self._loose = {}
        for key, data in (loose or {}).items():
            p = Path(tmp) / key.replace("\\", "_")
            p.write_bytes(data)
            self._loose[key] = p

    def find(self, rel):
        return None

    def bsa(self, path):
        return type("B", (), {"files": self._archived})()

    def read_archived(self, path, key):
        return self._archived[key]

    def walk(self, reldir):
        return dict(self._loose)


def test_string_tables_round_trip():
    entries = {0x1234: "Esbern".encode("cp1252"), 7: b"", 0x99: "Ésbern".encode("cp1252")}
    for ext in npcs.STRING_TABLES:
        assert npcs.read_string_table(npcs.write_string_table(entries, ext), ext) == entries, ext


def test_names_are_ids_only_in_localized_fields():
    assert npcs.lstring_ids(BODY) == {0x1234, 0x99}
    assert npcs.lstring_ids(_sub(b"FULL", b"Bobby\0")) == set()     # plain text, not an ID


def test_localized_source_gives_a_localized_plugin_with_its_names():
    table = npcs.write_string_table({0x1234: b"Esbern", 0x99: b"Old Man", 0x55: b"Someone Else"}, "strings")
    german = npcs.write_string_table({0x1234: b"Esbern (de)"}, "strings")
    with tempfile.TemporaryDirectory() as tmp:
        g = FakeGames(tmp, loose={"strings\\skyrim_english.strings": table},
                      archived={"strings\\skyrim_german.strings": german,
                                "strings\\skyrimextra_english.strings": b"not this one"})
        winner = {"plugin": "Skyrim.esm", "localized": True}
        strings = npcs.strings_for(g, winner, [BODY])
        assert strings == {"english": {0x1234: b"Esbern", 0x99: b"Old Man"}, "german": {0x1234: b"Esbern (de)"}}
        out = Path(tmp) / "HPHP Male Heads - Skyrim.esp"
        npcs.write_plugin(out, ["Skyrim.esm"], [(_header(), BODY)], strings=strings)
        flags = struct.unpack_from("<I", out.read_bytes(), 8)[0]
        assert flags & npcs.LOCALIZED and flags & npcs.ESL
        folder = Path(tmp) / "Strings"
        for lang, want in strings.items():
            for ext in npcs.STRING_TABLES:
                data = (folder / f"HPHP Male Heads - Skyrim_{lang}.{ext}").read_bytes()
                assert npcs.read_string_table(data, ext) == (want if ext == "strings" else {}), (lang, ext)


def test_plain_source_stays_plain_and_lone_tables_are_never_missing():
    with tempfile.TemporaryDirectory() as tmp:
        g = FakeGames(tmp)
        assert npcs.strings_for(g, {"plugin": "Mod.esp", "localized": False}, [BODY]) is None
        assert npcs.strings_for(g, {"plugin": "Mod.esp", "localized": True}, [BODY]) == {"english": {}}
        out = Path(tmp) / "plain.esp"
        npcs.write_plugin(out, ["Mod.esp"], [(_header(), BODY)])
        assert not struct.unpack_from("<I", out.read_bytes(), 8)[0] & npcs.LOCALIZED
        assert not (Path(tmp) / "Strings").exists()


def test_winners_know_whether_their_plugin_is_localized():
    with tempfile.TemporaryDirectory() as tmp:
        for name, flags in (("Loc.esm", npcs.LOCALIZED | 1), ("Plain.esp", 0)):
            p = Path(tmp) / name
            npcs.write_plugin(p, [], [(_header(0x000801), BODY)], strings={} if flags else None)
            raw = bytearray(p.read_bytes())
            struct.pack_into("<I", raw, 8, flags)
            p.write_bytes(bytes(raw))
        for name, want in (("Loc.esm", True), ("Plain.esp", False)):
            win = npcs.load_winners([(name, Path(tmp) / name)], {(name.lower(), 0x000801)})
            assert win[(name.lower(), 0x000801)]["localized"] is want, name


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
