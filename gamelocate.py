"""Finding Skyrim Special Edition's Data folder without a mod manager's help (for Vortex and for a game with no mod
manager), and describing a Data folder for the Settings page. Read-only.

Stores, in the order they're looked in: Steam (Bethesda's registry key, then every Steam library in
libraryfolders.vdf), GOG (GOG Galaxy's registry keys) and Epic (the Epic launcher's install manifests). Store names
are English codes; the window translates them for display.
"""
import json
import os
import re
from pathlib import Path

import gamefiles

STEAM_FOLDER = r"steamapps\common\Skyrim Special Edition"


def _reg(path, value, hive=None):
    try:
        import winreg
    except ImportError:             # not Windows
        return None
    for h in ([hive] if hive else [winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER]):
        try:
            with winreg.OpenKey(h, path) as k:
                return winreg.QueryValueEx(k, value)[0]
        except OSError:
            continue
    return None


def _reg_subkeys(path):
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as k:
            i = 0
            while True:
                try:
                    yield winreg.EnumKey(k, i)
                except OSError:
                    return
                i += 1
    except (ImportError, OSError):
        return


def steam_libraries(vdf_text):
    """The library folders listed in Steam's libraryfolders.vdf: "path" keys (Steam since 2021) or numbered keys
    whose value is a folder (the older layout)."""
    found = re.findall(r'^[ \t]*"(?:path|\d+)"[ \t]+"([^"]+)"', vdf_text, re.M)
    return [Path(m.replace("\\\\", "\\")) for m in found if ":" in m or "\\" in m]


def _steam():
    out = []
    p = _reg(r"SOFTWARE\WOW6432Node\Bethesda Softworks\Skyrim Special Edition", "installed path")
    if p:
        out.append(Path(p))
    steam = _reg(r"Software\Valve\Steam", "SteamPath") or _reg(r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")
    if steam:
        vdf = Path(steam) / "steamapps" / "libraryfolders.vdf"
        libs = [Path(steam)]                # Steam's own folder is a library even when the file doesn't say so
        try:
            libs += steam_libraries(vdf.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
        out += [lib / STEAM_FOLDER for lib in libs]
    return out


def _gog():
    out = []
    for key in _reg_subkeys(r"SOFTWARE\WOW6432Node\GOG.com\Games"):
        base = rf"SOFTWARE\WOW6432Node\GOG.com\Games\{key}"
        name = _reg(base, "gameName") or ""
        if "skyrim" in name.lower():
            p = _reg(base, "path")
            if p:
                out.append(Path(p))
    return out


def _epic():
    out = []
    manifests = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"
    for item in sorted(manifests.glob("*.item")):
        try:
            m = json.loads(item.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if "skyrim" in str(m.get("DisplayName", "")).lower() and m.get("InstallLocation"):
            out.append(Path(m["InstallLocation"]))
    return out


def find_games():
    """[(store, Data folder)] for every Skyrim Special Edition install found, each folder once."""
    seen, out = set(), []
    for store, finder in (("steam", _steam), ("gog", _gog), ("epic", _epic)):
        for game in finder():
            data = game / "Data"
            try:
                key = str(data.resolve()).lower()
            except OSError:
                continue
            if key in seen or not (data / "Skyrim.esm").is_file():
                continue
            seen.add(key)
            out.append((store, data))
    return out


def describe(data):
    """What a Data folder is, for the Settings page: {"ok", "vortex", "staging", "mods", "files", "plugins_txt",
    "plugins_found"}. "ok" is False when the folder has no Skyrim.esm."""
    data = Path(data)
    r = {"ok": (data / "Skyrim.esm").is_file(), "vortex": False, "staging": None, "mods": 0, "files": 0}
    v = gamefiles.read_vortex_manifest(data)
    if v and v[1]:
        r.update(vortex=True, staging=str(v[0]), mods=len(set(v[1].values())), files=len(v[1]))
    folder = gamefiles.plugins_folder(data)
    r["plugins_txt"] = str(folder / "plugins.txt")
    r["plugins_found"] = (folder / "plugins.txt").is_file()
    return r


def guess_source(start=None):
    """Where Corpus Omnia is installed tells which game it's for: as a mod, the exe sits in <MO2>\\mods\\<mod>\\...
    (portable MO2) or in Skyrim's Data folder (Vortex, or installed by hand). Walks up from `start` (default: the
    exe, or this file run from source) and returns ("mo2", folder), ("vortex", folder), ("data", folder) or None."""
    import sys
    here = Path(start) if start else Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    for p in [here, *here.parents]:
        if (p / "ModOrganizer.ini").exists():
            return "mo2", p
        if p.name.lower() == "data" and (p / "Skyrim.esm").exists():
            return ("vortex" if (p / gamefiles.VORTEX_MANIFEST).exists() else "data"), p
    return None
