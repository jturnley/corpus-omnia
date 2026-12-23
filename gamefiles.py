"""What the game sees: loose files, the active plugins in load order, and the BSAs those plugins load. Three
sources, the `manager` attribute:

    "mo2"       a Mod Organizer 2 instance and profile: its mods in modlist.txt's order, over the game's Data folder
    "vortex"    a Data folder Vortex deploys into (it holds vortex.deployment.json): Vortex's staging folder plays the
                part of MO2's mods folder. The manifest names the mod each deployed file comes from, and the mods'
                order is worked out from which copy won each conflict, so mods can be told apart and left out just as
                with MO2. Only what Vortex has deployed counts, so deploy before reading.
    "data"      a plain Data folder with no mod manager: one root, no mods.

The load order of the last two is the game's own plugins.txt in %LOCALAPPDATA% (the Steam, GOG or Epic copy's folder).
"""
import json
import os
import re
import struct
from pathlib import Path

BASE_MASTERS = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"]


def norm(rel):
    """Canonical key for a Data-relative path: lower case, backslashes, no leading slash."""
    return rel.replace("/", "\\").strip("\\").lower()


BASE_ARCHIVES = ["Skyrim - Meshes0.bsa", "Skyrim - Meshes1.bsa"]
VORTEX_MANIFEST = "vortex.deployment.json"
GAME_DATA = "<game>"          # the game's own Data folder, as a root's name
OVERWRITE = "<overwrite>"     # MO2's overwrite folder
PLAIN_DATA = "<data>"         # a plain Data folder with no mod manager
FIXED_ROOTS = {GAME_DATA, PLAIN_DATA, OVERWRITE}     # always read: exclude_mods can't leave them out


def plugins_folder(data):
    """%LOCALAPPDATA%'s folder holding the game's plugins.txt for the copy whose Data folder this is: the GOG and Epic
    copies keep their own, named after the store."""
    base = Path(os.environ.get("LOCALAPPDATA", ""))
    game = Path(data).parent
    names = ["Skyrim Special Edition"]
    if any(game.glob("goggame-*.info")) or (game / "Galaxy64.dll").exists():
        names.insert(0, "Skyrim Special Edition GOG")
    elif (game / "EOSSDK-Win64-Shipping.dll").exists():
        names.insert(0, "Skyrim Special Edition EPIC")
    return next((base / n for n in names if (base / n / "plugins.txt").exists()), base / names[0])


def read_vortex_manifest(data):
    """(staging folder, {normalised rel path: source mod}, {normalised rel path: rel path as written}) from a Data
    folder's Vortex deployment manifest, or None."""
    p = Path(data) / VORTEX_MANIFEST
    try:
        m = json.loads(p.read_text(encoding="utf-8"))
        entries = [f for f in m.get("files", []) if f.get("relPath") and f.get("source")]
    except (OSError, ValueError, AttributeError):
        return None
    files = {norm(f["relPath"]): f["source"] for f in entries}
    names = {norm(f["relPath"]): f["relPath"].replace("/", "\\").strip("\\") for f in entries}
    return Path(m.get("stagingPath") or ""), files, names




VORTEX_PLACEHOLDER = ".vortex_placeholder"     # what a "move" deployment leaves in the staging folder


def _edges_file():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Corpus Omnia" / "vortex_order.json"


# The order Vortex deployments have shown, per staging folder: {staging key: {(winner, loser)}}. One per process,
# shared by every VortexDeployment in it, and written back once at exit.
_EDGES = {}
_EDGES_NEW = {}             # {staging key: {(winner, loser)}} learned by this process, applied over the file at exit
_SAVE_HOOKED = []


def _read_edges_file():
    try:
        c = json.loads(_edges_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(c, dict):
        return {}
    return {k: {(e[0], e[1]) for e in v if isinstance(e, list) and len(e) == 2
                and all(isinstance(x, str) for x in e)}
            for k, v in c.items() if isinstance(k, str) and isinstance(v, list)}


def _edges_for(key):
    if key not in _EDGES:
        _EDGES[key] = _read_edges_file().get(key, set())
    return _EDGES[key]


def _apply(edges, new):
    for w, l in new:
        edges.discard((l, w))       # the newest deployment decides
        edges.add((w, l))


def save_vortex_order():
    """Write what this process learned over what's on disk (another process may have saved since), atomically."""
    if not any(_EDGES_NEW.values()):
        return
    c = _read_edges_file()
    for key, new in _EDGES_NEW.items():
        _apply(c.setdefault(key, set()), new)
    f = _edges_file()
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({k: sorted(list(e) for e in v) for k, v in c.items()}), encoding="utf-8")
        os.replace(tmp, f)
        _EDGES_NEW.clear()
    except OSError:
        pass


class VortexDeployment:
    """Which copy of each file the game uses under Vortex, read from the Data folder's vortex.deployment.json.

    A deployed file is read from its mod's folder in the staging folder (or, when that copy is gone or only a
    placeholder, a "move" deployment or a mod deleted after deploying, from the Data folder). A file whose winner is
    left out falls through to the next mod that has it. Vortex keeps its mod order as rules in its own state, not
    on disk, so "next" is worked out from deployments: where two mods have the same file, the one whose copy was
    deployed wins. What deployments showed is remembered in %LOCALAPPDATA%\\Corpus Omnia, so an order seen while
    the left-out mod was disabled still counts. The staging folder also holds disabled mods, which can't be told
    from enabled ones that won nothing; mods that won some file are preferred, and a pick no deployment decides
    (between candidates, or a candidate that won nothing) is listed in `ambiguous`.

    Ordinary lookups touch only the file asked for. The first fall-through indexes every staged mod's files once
    (in threads), so what is picked never depends on which files were asked for first."""

    def __init__(self, data, staging, deployed, exclude_mods=(), names=None, exclude_exact=()):
        self.data, self.staging, self.deployed = Path(data), Path(staging), deployed
        self.names = names or {}           # each file's path as Vortex wrote it, so paths keep their case
        excl = [e.lower() for e in exclude_mods]
        exact = {e.lower() for e in exclude_exact}
        self.left_out = lambda m: m.lower() in exact or any(m.lower().startswith(e) for e in excl)
        self.winners = sorted(set(deployed.values()), key=str.lower)       # every mod that won a file: enabled
        self._winner_set = {m.lower() for m in self.winners}
        self.ambiguous = []
        self._resolved = {}
        self._holders = None               # {rel: [staged mods holding it]}, deployed files only; built on demand
        self.key = os.path.normcase(os.path.normpath(str(self.staging)))
        self._edges = _edges_for(self.key)
        if not _SAVE_HOOKED:
            import atexit
            atexit.register(save_vortex_order)
            _SAVE_HOOKED.append(True)

    # ---------------------------------------------------------------- the staged mods' files, and their order
    def _index(self):
        if self._holders is not None:
            return self._holders
        try:
            staged = sorted((e.name for e in os.scandir(self.staging) if e.is_dir()), key=str.lower)
        except OSError:
            staged = []
        deployed, cut = self.deployed, len(VORTEX_PLACEHOLDER)

        def files_of(mod):
            root = self.staging / mod
            out = []
            for dirpath, _, files in os.walk(root):
                rd = os.path.relpath(dirpath, root)
                rd = "" if rd == "." else norm(rd) + "\\"
                for f in files:
                    f = f.lower()
                    rel = rd + (f[:-cut] if f.endswith(VORTEX_PLACEHOLDER) else f)
                    if rel in deployed:
                        out.append(rel)
            return mod, out

        from concurrent.futures import ThreadPoolExecutor
        holders = {}
        with ThreadPoolExecutor(max_workers=max(1, min(16, (os.cpu_count() or 4) - 2))) as ex:
            for mod, rels in ex.map(files_of, staged):      # in name order whatever the thread count
                for rel in rels:
                    holders.setdefault(rel, []).append(mod)
        learned = set()
        for rel, mods in holders.items():
            w = deployed[rel].lower()
            win = next((m for m in mods if m.lower() == w), None)
            if win and len(mods) > 1:
                learned.update((win, m) for m in mods if m != win)
        new = {e for e in learned if e not in self._edges}
        _apply(self._edges, new)
        _apply(_EDGES_NEW.setdefault(self.key, set()), new)
        self._holders = holders
        return holders

    def _rank(self, mods):
        """`mods` highest priority first as far as deployments show (mods that won some file before those that won
        nothing, then by name), and whether that order was certain."""
        rest, ranked, certain = list(mods), [], True
        while rest:
            top = [m for m in rest if not any((o, m) in self._edges for o in rest if o != m)]
            top = sorted(top or rest, key=lambda m: (m.lower() not in self._winner_set, m.lower()))
            if not ranked and (len(top) > 1 or top[0].lower() not in self._winner_set):
                certain = False
            ranked.append(top[0])
            rest.remove(top[0])
        return ranked, certain

    # ---------------------------------------------------------------- files
    def _copy_of(self, mod, rel):
        p = self.staging / mod / self.names.get(rel, rel)
        return p if p.is_file() else None

    def resolve(self, rel):
        """(mod, path) the game uses for a deployed `rel`, honouring exclusions, or None."""
        rel = norm(rel)
        if rel in self._resolved:
            return self._resolved[rel]
        w = self.deployed[rel]
        got = None
        if not self.left_out(w):
            d = self.data / self.names.get(rel, rel)
            p = self._copy_of(w, rel) or (d if d.is_file() else None)
            got = (w, p) if p else None
        else:
            cands = [m for m in self._index().get(rel, [])
                     if m.lower() != w.lower() and not self.left_out(m) and self._copy_of(m, rel)]
            if cands:
                ranked, certain = self._rank(cands)
                if not certain:
                    self.ambiguous.append(rel)
                got = (ranked[0], self._copy_of(ranked[0], rel))
        self._resolved[rel] = got
        return got

    def copies(self, rel):
        """(mod, path) of every copy of a deployed `rel` that isn't left out, highest priority first: the copy the
        game uses, then the staged ones under it (disabled mods' copies may be among those)."""
        rel = norm(rel)
        first = self.resolve(rel)
        out = [first] if first else []
        w = self.deployed[rel].lower()
        others = [m for m in self._index().get(rel, [])
                  if m.lower() != w and not self.left_out(m) and (not first or m != first[0])]
        for m in self._rank(others)[0]:
            p = self._copy_of(m, rel)
            if p:
                out.append((m, p))
        return out

    def origin(self, path):
        path = Path(path)
        for base in (self.staging, self.data):
            try:
                rel = path.relative_to(base)
            except ValueError:
                continue
            if base == self.staging:
                return rel.parts[0] if rel.parts else "?"
            return self.deployed.get(norm(str(rel)), GAME_DATA)
        return "?"

class GameFiles:
    def __init__(self, *, mo2=None, profile=None, data=None, exclude_mods=(), base_archives=False, roots=None,
                 plugin_names=(), exclude_exact=()):
        """`exclude_mods`: mods left out, each with every mod whose name starts with it; `exclude_exact`: only the mods
        named. `roots` (with `plugin_names`) is a fixed set of folders, highest priority first, and the plugins they hold
        in load order: the resource pack builds from stock installs this way, with no MO2 or game folder."""
        self.base_archives = base_archives
        self._bsa_cache = {}
        self._extracted = None     # the temporary folder of extract_archived
        self.vortex = None          # VortexDeployment, with manager "vortex"
        self.plugins_txt = None
        if roots:
            self.manager = "roots"
            self.mods_dir = None
            self.roots = [(name, Path(p)) for name, p in roots]
            self.enabled_roots = self.roots
            self.game_data = self.roots[-1][1]
            self.plugins = [(n, self.find_top(n)) for n in plugin_names if self.find_top(n)]
        elif mo2:
            self._init_mo2(Path(mo2), profile, exclude_mods, exclude_exact)
        elif data:
            self._init_data(Path(data), exclude_mods, exclude_exact)
        else:
            raise ValueError("give --mo2, --data or roots")
        self.bsas = self._find_bsas()

    # ------------------------------------------------------------------ setup
    def _init_mo2(self, mo2, profile, exclude_mods, exclude_exact=()):
        ini = (mo2 / "ModOrganizer.ini").read_text(encoding="utf-8", errors="replace")

        def setting(key):
            m = re.search(rf"^{key}=(?:@ByteArray\()?(.*?)\)?\s*$", ini, re.M)
            return m.group(1).replace("\\\\", "\\") if m else None

        self.manager = "mo2"
        self.game_data = Path(setting("gamePath")) / "Data"
        profile = profile or setting("selected_profile") or "Default"
        base = Path(setting("base_directory") or mo2)
        mods_dir = Path((setting("mod_directory") or str(base / "mods")).replace("%BASE_DIR%", str(base)))
        overwrite = Path((setting("overwrite_directory") or str(base / "overwrite")).replace("%BASE_DIR%", str(base)))
        prof = Path((setting("profiles_directory") or str(base / "profiles")).replace("%BASE_DIR%", str(base))) / profile
        self.mods_dir = mods_dir
        self.profile, self.profiles_dir = profile, prof.parent
        excl = [e.lower() for e in exclude_mods]
        exact = {e.lower() for e in exclude_exact}
        mods = []
        self.enabled_roots = [("<overwrite>", overwrite)]      # every enabled mod, exclusions or not
        for line in (prof / "modlist.txt").read_text(encoding="utf-8").splitlines():
            if line.startswith("+"):
                name = line[1:]
                self.enabled_roots.append((name, mods_dir / name))
                if name.lower() not in exact and not any(name.lower().startswith(e) for e in excl):
                    mods.append(name)
        # modlist.txt lists the highest priority first; overwrite beats every mod, the game folder loses to all.
        self.roots = [("<overwrite>", overwrite)] + [(m, mods_dir / m) for m in mods] + [(GAME_DATA, self.game_data)]
        self.plugins_txt = prof / "plugins.txt"
        self.plugins = self._load_order(prof / "plugins.txt", prof / "loadorder.txt")

    def _init_data(self, data, exclude_mods=(), exclude_exact=()):
        if not (data / "Skyrim.esm").is_file():
            raise FileNotFoundError(data / "Skyrim.esm")
        self.game_data = data
        vortex = read_vortex_manifest(data)
        if vortex and vortex[1]:
            self.manager = "vortex"
            self.vortex = VortexDeployment(data, vortex[0], vortex[1], exclude_mods, vortex[2],
                                           exclude_exact)
            self.mods_dir = vortex[0]
            # Mods that won a file, then the Data folder. Lookups go through self.vortex; these are for listing.
            self.enabled_roots = [(m, vortex[0] / m) for m in self.vortex.winners]
            self.roots = [(m, r) for m, r in self.enabled_roots if not self.vortex.left_out(m)] + [(GAME_DATA, data)]
        else:
            self.manager = "data"
            self.mods_dir = None
            self.roots = [(PLAIN_DATA, data)]
            self.enabled_roots = self.roots
        folder = plugins_folder(data)
        self.plugins_txt = folder / "plugins.txt"
        self.plugins = self._load_order(folder / "plugins.txt", folder / "loadorder.txt")

    def _load_order(self, plugins_txt, loadorder_txt):
        state = {}
        listed = []
        try:
            text = plugins_txt.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:           # the game hasn't written one yet: only the implicit plugins load
            text = ""
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            name = line.lstrip("*")
            state[name.lower()] = line.startswith("*")
            listed.append(name)
        ccc = self.game_data.parent / "Skyrim.ccc"
        implicit = BASE_MASTERS + (ccc.read_text().split() if ccc.exists() else [])
        if loadorder_txt.exists():
            order = [l.strip() for l in loadorder_txt.read_text(encoding="utf-8", errors="replace").splitlines()
                     if l.strip() and not l.startswith("#")]
            order += listed         # MO2 may save loadorder.txt later than plugins.txt: a plugin just enabled is last
        else:
            order = implicit + listed
        seen = set()
        order = [p for p in order if not (p.lower() in seen or seen.add(p.lower()))]     # once each, first place
        # A plugin not mentioned in plugins.txt at all is one the game loads implicitly.
        active = [p for p in order if state.get(p.lower(), p.lower() in {i.lower() for i in implicit})]
        return [(p, self.find_top(p)) for p in active if self.find_top(p)]

    # ------------------------------------------------------------------ loose files
    def find_top(self, name):
        """Winning file directly in Data (plugins, BSAs), via a per-root listing."""
        if not hasattr(self, "_top"):
            self._top = {}
            if self.vortex:
                self._top = self._vortex_walk("")
            else:
                for _, root in reversed(self.roots):
                    try:
                        for e in os.scandir(root):
                            if e.is_file():
                                self._top[e.name.lower()] = Path(e.path)
                    except OSError:
                        pass
        return self._top.get(name.lower())

    def find(self, rel):
        """Absolute path of the winning loose file, or None."""
        if "\\" not in rel and "/" not in rel:
            return self.find_top(rel)
        if self.vortex:
            key = norm(rel)
            if key in self.vortex.deployed:
                got = self.vortex.resolve(key)
                return got[1] if got else None
            p = self.game_data / rel
            return p if p.is_file() else None
        for _, root in self.roots:
            p = root / rel
            if p.is_file():
                return p
        return None

    def copies(self, rel, skip=(), archives=False):
        """[(origin, path)] of every copy of `rel` the load order has, highest priority first: the winner, then the
        copies it overrides. Mods named in `skip` are passed over too. With `archives`, the copy in a loaded BSA
        comes last, as the game ranks it under every loose file (its origin is the BSA's file name, its path a
        temporary copy): High Poly Head, for one, ships MaleHead.nif only in its BSA."""
        skip = set(skip)
        if self.vortex:                         # a file no mod deployed can only be Data's own
            if norm(rel) in self.vortex.deployed:
                out = [(m, p) for m, p in self.vortex.copies(rel) if m not in skip]
            else:
                p = self.game_data / rel
                out = [(GAME_DATA, p)] if GAME_DATA not in skip and p.is_file() else []
        else:
            out = [(name, root / rel) for name, root in self.roots if name not in skip and (root / rel).is_file()]
        if archives:
            got = self.extract_archived(rel)
            if got and got[0] not in skip:
                out.append(got)
        return out

    def has(self, rel):
        """Whether the game finds `rel`: loose, or in a BSA it loads."""
        return bool(self.find(rel) or self.find_archived(rel))

    def extract_archived(self, rel):
        """(BSA file name, path of a temporary copy) of `rel` from the latest-loaded BSA holding it, or None. The
        copies are removed when the program ends."""
        bsa = self.find_archived(rel)
        if not bsa:
            return None
        if self._extracted is None:
            import atexit
            import shutil
            import tempfile
            self._extracted = Path(tempfile.mkdtemp(prefix="corpus_omnia_bsa_"))
            atexit.register(shutil.rmtree, self._extracted, True)
        key = norm(rel)
        p = self._extracted / Path(bsa).name / key
        if not p.is_file():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(self.read_archived(bsa, key))
        return Path(bsa).name, p

    @property
    def ambiguous(self):
        """Vortex: files a left-out mod deployed that several other mods have, with no deployment showing which of
        them wins (the first by name was read)."""
        return list(self.vortex.ambiguous) if self.vortex else []

    def _vortex_walk(self, reldir):
        """{key: path} under `reldir` with Vortex: deployed files as resolved, then what's in Data that no mod
        deployed (the base game, files placed by hand). `reldir` "" means Data's top level only."""
        v = self.vortex
        prefix = norm(reldir) + "\\" if reldir else ""
        out = {}
        for rel in v.deployed:
            if rel.startswith(prefix) and (reldir or "\\" not in rel) and not rel.endswith(VORTEX_PLACEHOLDER):
                got = v.resolve(rel)
                if got:
                    out[rel] = got[1]
        base = self.game_data / reldir if reldir else self.game_data
        if reldir:
            walked = ((dp, fs) for dp, _, fs in os.walk(base))
        else:
            try:
                walked = [(str(base), [e.name for e in os.scandir(base) if e.is_file()])]
            except OSError:
                walked = []
        for dirpath, files in walked:
            for f in files:
                key = norm(os.path.relpath(os.path.join(dirpath, f), self.game_data))
                if key not in v.deployed and key != norm(VORTEX_MANIFEST):
                    out.setdefault(key, Path(dirpath) / f)
        return out

    def marked_mods(self, markers, staged=False):
        """generated_outputs, and under Vortex every mod with a marker of its own in the staging folder: outputs of
        one kind share a marker path, and the deployment names only the mod that won it. `staged`: disabled mods
        too, which a file left out of the winner can fall through to (VortexDeployment.resolve)."""
        found = self.generated_outputs(markers)
        if self.vortex:
            marks = {m.lower() for m in markers}
            marks |= {m + VORTEX_PLACEHOLDER for m in marks}         # what a "move" deployment leaves behind
            try:
                roots = [(e.name, e.path) for e in os.scandir(self.mods_dir) if e.is_dir()] if staged \
                    else self.enabled_roots
            except OSError:
                roots = self.enabled_roots
            for name, root in roots:
                try:
                    if name not in found and any(e.name.lower() in marks for e in os.scandir(root) if e.is_file()):
                        found.append(name)
                except OSError:
                    pass
        return found

    def generated_outputs(self, markers):
        """Enabled mods (or the Data folder) holding any of these marker files at their root."""
        marks = {m.lower() for m in markers}
        if self.vortex:                         # the mods whose marker Vortex deployed, and a marker put in by hand
            found = sorted({self.vortex.deployed[m] for m in marks if m in self.vortex.deployed}, key=str.lower)
            try:
                if any(e.name.lower() in marks and e.name.lower() not in self.vortex.deployed
                       for e in os.scandir(self.game_data) if e.is_file()):
                    found.append(GAME_DATA)
            except OSError:
                pass
            return found
        found = []
        for name, root in self.enabled_roots:
            try:
                if any(e.name.lower() in marks for e in os.scandir(root) if e.is_file()):
                    found.append(name)
            except OSError:
                pass
        return found

    def origin(self, path):
        """The name of the root (mod) a path is in; with Vortex, the mod a file in Data was deployed from."""
        if self.vortex:
            return self.vortex.origin(path)
        for name, root in self.roots:
            try:
                Path(path).relative_to(root)
                return name
            except ValueError:
                continue
        return "?"

    def walk(self, reldir):
        """{normalised rel path: absolute path} of winning loose files under reldir."""
        if self.vortex:
            return self._vortex_walk(reldir)
        out = {}
        for name, root in self.roots:
            base = root / reldir
            if not base.is_dir():
                continue
            for dirpath, _, files in os.walk(base):
                for f in files:
                    abs_ = Path(dirpath) / f
                    out.setdefault(norm(str(abs_.relative_to(root))), abs_)
        return out

    # ------------------------------------------------------------------ archives
    def _find_bsas(self):
        """BSAs the game loads through plugins, in load order (later wins). With base_archives,
        the base game's own mesh archives come first (vanilla NPC heads and head meshes)."""
        out = []
        if self.base_archives:
            for name in BASE_ARCHIVES:
                p = self.find(name)
                if p:
                    out.append(p)
        for name, _ in self.plugins:
            stem = os.path.splitext(name)[0]
            for suffix in (".bsa", " - Textures.bsa"):
                p = self.find(stem + suffix)
                if p:
                    out.append(p)
        return out

    def bsa(self, path):
        if path not in self._bsa_cache:
            self._bsa_cache[path] = BSA(path)
        return self._bsa_cache[path]

    def walk_archives(self, reldir):
        """{normalised rel path: (bsa path, entry)} for files under reldir in loaded BSAs."""
        prefix = norm(reldir) + "\\"
        out = {}
        for p in self.bsas:
            for key, entry in self.bsa(p).files.items():
                if key.startswith(prefix):
                    out[key] = (p, entry)   # later archive wins
        return out

    def read_archived(self, bsa_path, key):
        return self.bsa(bsa_path).read(key)

    def find_archived(self, rel):
        """The latest-loaded BSA holding `rel`, or None (loose files not considered)."""
        key = norm(rel)
        for b in reversed(self.bsas):
            if key in self.bsa(b).files:
                return b
        return None

    def read_any(self, rel):
        """Bytes of the copy of `rel` the game uses: the winning loose file, else the latest-loaded BSA's; or None."""
        p = self.find(rel)
        if p:
            return p.read_bytes()
        b = self.find_archived(rel)
        return self.read_archived(b, norm(rel)) if b else None

    def read_text(self, rel):
        """read_any decoded as UTF-8 (bad bytes replaced), or "" when the game has no copy."""
        raw = self.read_any(rel)
        return raw.decode("utf-8", errors="replace") if raw is not None else ""


class BSA:
    """Minimal reader for Skyrim SE (v105) and LE (v104) BSA archives."""

    def __init__(self, path):
        self.path = Path(path)
        self.files = {}
        with open(path, "rb") as f:
            head = f.read(36)
            magic, ver, off, self.flags, nfolders, nfiles, _, _, _ = struct.unpack("<4sIIIIIIIH", head[:34])
            if magic != b"BSA\0" or ver not in (104, 105):
                return
            f.seek(off)
            rec = 24 if ver == 105 else 16
            counts = [struct.unpack_from("<I", f.read(rec), 8)[0] for _ in range(nfolders)]
            folders = []
            for c in counts:
                name = ""
                if self.flags & 1:
                    ln = f.read(1)[0]
                    name = f.read(ln).rstrip(b"\0").decode("cp1252", errors="replace")
                entries = [struct.unpack("<QII", f.read(16)) for _ in range(c)]
                folders.append((name, entries))
            names = f.read(sum(counts) * 256).split(b"\0") if self.flags & 2 else []
        i = 0
        for folder, entries in folders:
            for _, size, offset in entries:
                fname = names[i].decode("cp1252", errors="replace") if names else f"{i}"
                i += 1
                self.files[norm(folder + "\\" + fname)] = (offset, size)

    def read(self, key):
        offset, size = self.files[key]
        compressed = bool(self.flags & 4) != bool(size & 0x40000000)
        size &= 0x3FFFFFFF
        with open(self.path, "rb") as f:
            f.seek(offset)
            if self.flags & 0x100:            # data is prefixed with its own file name
                ln = f.read(1)[0]
                f.seek(ln, 1)
                size -= 1 + ln
            data = f.read(size)
        if not compressed:
            return data
        import lz4.frame                      # a requirement of the tool, bundled in the exe
        return lz4.frame.decompress(data[4:])
