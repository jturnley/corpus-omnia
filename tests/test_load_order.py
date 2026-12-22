"""The load order read from plugins.txt and loadorder.txt (gamefiles.GameFiles._load_order).

    python -I tests/test_load_order.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gamefiles  # noqa: E402


def test_a_plugin_loadorder_txt_lacks_still_loads_last():
    """MO2 writes plugins.txt at once and loadorder.txt later, so a plugin just enabled can be in the first only."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "Data").mkdir()
        (d / "plugins.txt").write_text("*B.esp\n*A.esp\nOff.esp\n*New.esp\n", encoding="utf-8")
        (d / "loadorder.txt").write_text("Skyrim.esm\nA.esp\nOff.esp\nB.esp\n", encoding="utf-8")
        g = gamefiles.GameFiles.__new__(gamefiles.GameFiles)
        g.game_data, g.find_top = d / "Data", lambda name: d / name
        got = [n for n, _ in g._load_order(d / "plugins.txt", d / "loadorder.txt")]
        assert got == ["Skyrim.esm", "A.esp", "B.esp", "New.esp"], got


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
