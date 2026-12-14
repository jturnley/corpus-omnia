# Corpus Omnia - Universal NPC Overhaul Tool

Corpus Omnia rebuilds the NPC heads of a Skyrim Special Edition load order, so every face uses the same high-poly
head and looks like it belongs to the same game. It is one app with three tabs:

| Tab | What it does | Output mod | Guide |
|---|---|---|---|
| **Corpus Omnia** | The overview, with links to the guides, and **Settings**: your game (Mod Organizer 2, Vortex or no mod manager), what's installed, PyNifly and how many worker processes to use. Both tools use these settings. | | this page |
| **Corpus Renovatum - NPC Remaster Tool** | Converts NPC heads built on High Poly Head to High Poly Head+, carrying each NPC's sculpt over, and adds [Predator]'s HP_Head SMP physics. Builds a male High Poly Head+ on your PC and converts men's heads and the game's own heads to it. Formerly the **HPH SMP Head Tool**. | `Corpus Renovatum Output` | [docs/corpus_renovatum.md](docs/corpus_renovatum.md) |
| **Corpus Integrum - NPC Style Unifier** | Gives NPCs that no face mod covers a realistic High Poly Head face that is still recognisably them, learned from the face mods you trust, so modded and vanilla NPCs share one style. Formerly **Face Synth**. | `Corpus Integrum Output` | [docs/corpus_integrum.md](docs/corpus_integrum.md) |

Both tools read everything through your load order and never change an existing file: each writes its own new mod.

## Installing

Install the download like any other mod:

- **MO2:** install the archive and enable it. Then add `Corpus Omnia\Corpus Omnia.exe` from that mod's folder to
  MO2's executables, or just open the exe from the mod's folder. The app reads your MO2 setup directly either way.
- **Vortex:** install and deploy it. The exe ends up in `Skyrim Special Edition\Data\Corpus Omnia\`.
- **Manually:** extract the `Corpus Omnia` folder anywhere. You can delete `Corpus_Omnia_YOU_CAN_DELETE_THIS_FILE.ini`;
  it's only there so mod managers accept the archive.

The mod contains only the app. It adds no files that the game loads. (The outputs it generates are separate mods,
which can include plugins.)

## Using it

1. Run `Corpus Omnia.exe`. If it's installed inside a portable MO2 instance or Skyrim's Data folder, your game is
   filled in for you.
2. **Corpus Omnia, Settings:** check your game and what's installed (see "Your game" below).
3. **Corpus Renovatum:** upgrade the heads of your load order to High Poly Head+. See its
   [guide](docs/corpus_renovatum.md).
4. **Corpus Integrum** (optional): give the NPCs that no face mod covers a face in the style of
   your face mods. It learns from Corpus Renovatum's heads, so run that first. See its
   [guide](docs/corpus_integrum.md).
5. Enable both output mods below the mods they read, and their plugins, then run PGPatcher again if you use it.

## Your game: Mod Organizer 2, Vortex or no mod manager

Settings offers three ways to read your game. Both tools read the same way, and neither changes your game, your mod
manager's folders or any existing file.

- **Mod Organizer 2:** its folder (the one with `ModOrganizer.ini`) and a profile. Each mod is read as MO2 orders it.
  The output mods go into MO2's mods folder; refresh MO2 and enable them.
- **Vortex:** the game's `Data` folder (**Find the game** looks for it in Steam, GOG and Epic). Vortex writes a list
  of what it deployed, `vortex.deployment.json`, into that folder; the tools read each mod from Vortex's staging
  folder through it, so mods are told apart and generated output can be left out just as with MO2. **Deploy in
  Vortex before running**, since what Vortex last deployed is what's read. Vortex keeps its mod order to itself, so
  when a left-out mod (generated output) covers a file that several other mods have, the copy that wins is worked
  out from what earlier deployments showed; when none showed it, the first by name is read and the tools say so. The output mods are written to `Documents\Corpus Omnia`: pack each into a .zip or .7z,
  install that in Vortex, let it win over the mods it replaces, and deploy. (The tools never write into Vortex's
  staging folder: Vortex wouldn't know about a mod added there.)
- **No mod manager:** the game's `Data` folder, read as it is. The output mods are written to
  `Documents\Corpus Omnia`; copy their contents into `Data`. The files they replace there (the original heads) are
  copied first into a folder beside the output, `<output> - Data files it replaces`. Before running again, delete
  what you copied (each output's file list names it) and copy that folder's contents back, so the tools read the
  original heads; until then they refuse to run. Corpus Integrum can't tell face mods apart
  without a mod manager: it learns only from face mods on the vanilla head given as folders (see its guide), and
  needs Corpus Renovatum's output folder chosen on its Setup page.

With Vortex and with no mod manager, the load order is the game's own `plugins.txt` in
`%LOCALAPPDATA%\Skyrim Special Edition` (`Skyrim Special Edition GOG` or `Skyrim Special Edition EPIC` for those
copies). Start the game's launcher once if it doesn't exist yet.

## Upgrading from the old names

- **HPH SMP Head Tool 2.x** wrote `HPHP_Tool_Output`. Rename that mod to `Corpus Renovatum Output` in MO2
  (right-click, Rename) to keep its place in the left pane. Corpus Renovatum still recognises the old folder and its
  marker files, and renames its own files the next time it runs. Your settings are read from the 2.x settings file
  the first time.
- **Face Synth** wrote `FaceSynth_Output`. Rename that mod to `Corpus Integrum Output` the same way.
- The override plugins keep their names (`HPHP Female Heads - <plugin>.esp`, `HPHP Male Heads - <plugin>.esp`), so
  load orders and saves don't change.

## Speed

Both tools spread their per-head work over worker processes: every logical processor but two by default, so the
system stays responsive. Set the number under **Settings, Worker processes** (`--workers N` on the command line;
`1` runs everything in one process). Results don't depend on the number of workers. The maths is NumPy's, which uses
AVX2 or AVX-512 where the processor has it and plain code where it doesn't. There is no GPU path: the work is mostly
reading and writing NIF files.

## Command line

The exe and `gui.py` take the same arguments; with none they open the window. The exe writes its output to
`%TEMP%\corpus_omnia.log`.

```powershell
python gui.py both --mo2 "D:\SkyrimSE-MO2"                      # Corpus Renovatum, women's heads
python gui.py men --mo2 "D:\SkyrimSE-MO2" --facegen --smp       # Corpus Renovatum, men's heads
python gui.py integrum survey --mo2 "D:\SkyrimSE-MO2" --count 20 # Corpus Integrum, one step
```

## Building the exe

```powershell
pip install -r requirements.txt pyinstaller
build_exe.bat
```

The result is `dist\Corpus Omnia.exe` and the mod-manager zip `dist\Corpus Omnia <version>.zip`, which includes the
guides and the licences. PyNifly is bundled.

## Tests

```powershell
Get-ChildItem tests\test_*.py | ForEach-Object { python -I $_.FullName }
```

## Licence

Corpus Omnia's code is licensed under the **GNU General Public License, version 3** ([LICENSE](LICENSE)). This covers
the code only: the files it generates are derived from the mods it reads, so keep them for your own game (each tool's
guide says more). PyNifly (`third_party\pynifly`) is GPLv3 too; its README there says where its source is.

## Translations

Everything the app shows goes through gettext, in four domains, each with a template in `locale\`:

| Domain | What it covers |
|---|---|
| `corpus_omnia` | The window: the Corpus Omnia tab, Settings and both tools' tabs |
| `corpus_renovatum` | Corpus Renovatum's women's heads and its messages |
| `hph_male_plus` | Corpus Renovatum's men's heads |
| `corpus_integrum` | Corpus Integrum's steps and messages |

`python -I pot_extract.py` rewrites all four templates. To contribute a translation, open a `.pot` in
[Poedit](https://poedit.net/), save your language as `locale\<language>\LC_MESSAGES\<domain>.po` (Poedit writes the
`.mo` beside it), and open a pull request with the `.po` files. Without a translation everything reads in English.
