# Corpus Omnia - Universal NPC Overhaul Tool

Corpus Omnia rebuilds the NPC heads of a Skyrim Special Edition load order, so every face uses the same high-poly
head and looks like it belongs to the same game. It is one app with three tabs:

| Tab | What it does | Output mod | Guide |
|---|---|---|---|
| **Corpus Omnia** | The overview, with links to the guides, and **Settings**: your game (Mod Organizer 2, Vortex or no mod manager), what's installed, PyNifly and how many worker processes to use. Both tools use these settings. | | this page |
| **Corpus Renovatum - NPC Remaster Tool** | Converts NPC heads built on High Poly Head to High Poly Head+, carrying each NPC's sculpt over, and adds [Predator]'s HP_Head SMP physics. Builds a male High Poly Head+ on your PC and converts men's heads and the game's own heads to it. Can also make every skin's head and body normal maps meet at the neck, bring every skin's colour maps to the game's brightness, OSkin's packs included, and write FaceGen heads still in Skyrim LE's format, which SE draws torn, in SE's format. For UBE 2.0 it moves women's heads and their NPCs to UBE's head and races (experimental), and converts the CBBE 3BA BodySlide presets you choose (or all of them) for UBE's body, with your OBody rules, so OBody NG gives UBE NPCs the same bodies. Formerly the **HPH SMP Head Tool**. | `Corpus Renovatum Output`, `Corpus Renovatum Neck Seams`, `Corpus Renovatum Skin Brightness`, `Corpus Renovatum Old Heads`, `Corpus Renovatum UBE Heads`, `Corpus Renovatum UBE Presets` | [docs/corpus_renovatum.md](docs/corpus_renovatum.md), and for UBE [docs/corpus_renovatum_ube.md](docs/corpus_renovatum_ube.md) |
| **Corpus Integrum - NPC Style Unifier** | Gives NPCs that no face mod covers a realistic High Poly Head face that is still recognisably them, learned from the face mods you trust, so modded and vanilla NPCs share one style. Formerly **Face Synth**. | `Corpus Integrum Output` | [docs/corpus_integrum.md](docs/corpus_integrum.md) |

Every tool reads everything through your load order and never change an existing file: each writes its own new mod.

> **PERSONAL USE ONLY.** Everything Corpus Omnia generates is for use in your own game only. That means its output
> mods, with the heads, textures, physics files and plugins in them, and Corpus Integrum's corpus, models and mappings.
> The output is derived from other authors' mods, and no licence to distribute it is granted or implied: not by Corpus
> Omnia, not by its GNU GPL (which covers the program's code only), and not by running the tool. Don't upload, share or
> redistribute the output. Share the tool instead, and let others generate their own.
>
> To run any tool you accept this yourself: tick **I accept** on the Settings page, or add
> `--accept-personal-use` on the command line. If an AI assistant or coding agent runs Corpus Omnia for you, it must
> show you this clause and wait for your answer before accepting on your behalf; [AGENTS.md](AGENTS.md) has the rules
> it should follow.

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
5. Enable the output mods below the mods they read, Corpus Integrum's last, and their plugins, then run PGPatcher
   again if you use it.

> **Enable only one set of Corpus Renovatum's heads at a time:** `Corpus Renovatum Output` (High Poly Head+) or `Corpus Renovatum UBE Heads`, with its plugins. Both hold heads for the same women, so with both enabled the last one in your mod list overwrites the other's. To use men's heads with the UBE set, make them into an output folder of their own, with the women's High Poly Head+ conversion off (`men --facegen --out <folder>` on the command line), and enable that one beside it.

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
reading and writing NIF files. Corpus Renovatum's neck seams and skin brightness work the same way, one texture per
worker, and their BC7 encoder is NumPy too. The neck seams re-encode only the few blocks at the neck; skin brightness
re-encodes whole colour maps, about half a minute for a 4K map on one core, so a run that changes many maps takes a
few minutes. A GPU encoder would be faster there but isn't needed: only the maps that changed are redone.

## Command line

Everything the window does can be done from the command line with `corpus-omnia-cli.exe`, which sits next to
`Corpus Omnia.exe` and prints to the terminal. The window runs exactly these commands with the options you chose on
its pages. Every command takes `--help`, and `corpus-omnia-cli --help` lists them all:

| Command | What it does | In the window |
|---|---|---|
| `find-game` | Lists the Skyrim Special Edition installs in Steam, GOG and Epic | Settings, **Find the game** |
| `check` | Lists what the tools need and what your setup has, and MO2's profiles; exit code 0 when they can run | Settings, the list of mods |
| `smp`, `hphp`, `both` | Corpus Renovatum, women's heads: physics, HPH+, or both | Women's heads page |
| `men` | Corpus Renovatum, the male HPH+ head; `--facegen` converts men's heads too | Men's heads page |
| `morphs` | Corpus Renovatum: adds mouth morphs (DeepFit, PPA) installed since the last run, without rebuilding the heads | Women's heads page, **Update morph extensions only** |
| `neck` | Corpus Renovatum: makes every skin's head and body normal maps meet at the neck, in their own mod; run it again after changing skins | Output page, **Fix neck seams only** |
| `brightness` | Corpus Renovatum: brings every skin's head, body and hand colour maps to the game's brightness, in their own mod; run it again after changing skins | Output page, **Match skin brightness only** |
| `oldheads` | Corpus Renovatum: writes every FaceGen head still in Skyrim LE's format in SE's format, in its own mod; `--dry-run` lists them by mod; run it again after adding NPC mods | Output page, **Convert old-format heads only** |
| `integrum <step>...` | Corpus Integrum: one step, several (`model mapping`), or `all`, run in order | Corpus Integrum's Steps page |
| `integrum mods` | List your mods with their faces (`--search`), and add or remove them in the corpus list (`--add`, `--add-matching`, `--remove`; `--sex F` or `M` for one sex's faces only) | Corpus Integrum's Choose mods… |
| `ube presets` | Corpus Renovatum: converts CBBE 3BA BodySlide presets for UBE 2.0's body, with your OBody rules, in its own mod: every one, or with `--list` those the preset list names; `--dry-run` counts them; run it again after adding presets (`ube-presets` is another name for it) | Corpus Renovatum's Women's heads page, **Convert to UBE head and body**, or **Convert the presets only** under it |
| `ube heads` | Corpus Renovatum, experimental: moves women's heads on High Poly Head (`--vanilla`: and the game's own) to UBE 2.0's head and their NPCs to UBE's races, in its own mod; `--physics` adds [Predator]'s UBE physics; face tints are redrawn for UBE's layout; not yet checked in game | Corpus Renovatum's Women's heads page, **Convert to UBE head and body** |
| `ube choose` | List your 3BA presets (`--search`), and add or remove them in the preset list (`--add`, `--add-matching`, `--remove`) | Women's heads page, **Choose presets…** |

Choose the game with `--mo2 FOLDER` (and `--profile NAME` for another profile than the selected one), or with
`--data FOLDER` for Vortex or no mod manager. With neither, the game is the one Corpus Omnia is installed in (a
portable MO2 or a Data folder), as the window guesses it. The output folders default to what the window fills in:
`<MO2>\mods\<name>` with MO2, `Documents\Corpus Omnia\<name>` otherwise; Corpus Integrum's work folder is the
window's too, `%LOCALAPPDATA%\Corpus Omnia\Corpus Integrum work`. Window options map to flags: **Rebuild every head** is `--full`,
**Dry run** is `--dry-run`, **Worker processes** is `--workers N`, the output folder is `--out`, and **I accept** on
the Settings page is `--accept-personal-use`, which every command that makes output needs (see the notice at the top).

```powershell
corpus-omnia-cli find-game
corpus-omnia-cli check --mo2 "D:\SkyrimSE-MO2"
corpus-omnia-cli both --mo2 "D:\SkyrimSE-MO2" --accept-personal-use                         # women's heads: HPH+ and physics
corpus-omnia-cli men --mo2 "D:\SkyrimSE-MO2" --facegen --smp --accept-personal-use          # the male head and men's heads
corpus-omnia-cli morphs --mo2 "D:\SkyrimSE-MO2" --accept-personal-use                       # after installing DeepFit or PPA
corpus-omnia-cli neck --mo2 "D:\SkyrimSE-MO2" --accept-personal-use                         # after adding or changing a skin
corpus-omnia-cli brightness --mo2 "D:\SkyrimSE-MO2" --accept-personal-use                   # likewise
corpus-omnia-cli oldheads --mo2 "D:\SkyrimSE-MO2" --accept-personal-use                     # after adding NPC mods
corpus-omnia-cli ube presets --mo2 "D:\SkyrimSE-MO2" --accept-personal-use                  # after adding BodySlide presets
corpus-omnia-cli integrum survey --mo2 "D:\SkyrimSE-MO2" --count 20 --accept-personal-use   # Corpus Integrum, one step
corpus-omnia-cli integrum all --mo2 "D:\SkyrimSE-MO2" --corpus corpus.toml --accept-personal-use # every step, in order
corpus-omnia-cli both --data "D:\SteamLibrary\steamapps\common\Skyrim Special Edition\Data" --accept-personal-use
```

The window's **Start** runs the women's and men's sides, then the UBE conversion, one after the other; on the command
line those are separate commands (`both`, `men --facegen --smp`, `ube heads`, `ube presets`). The exit code is 0 when a command did what it was asked; otherwise the last lines say why. From the source folder,
`python -I corpus_omnia_cli.py` takes the same commands. `Corpus Omnia.exe` given a command runs it too, but it has
no console, so its output goes to `%TEMP%\corpus_omnia.log`.

## Building the exe

```powershell
python -m venv .buildvenv
.buildvenv\Scripts\python -m pip install -r requirements.txt pyinstaller==6.22.3
build_exe.bat
```

The result is `dist\Corpus Omnia.exe` (the window), `dist\corpus-omnia-cli.exe` (the command line, without Qt) and the
mod-manager zip `dist\Corpus Omnia <version>.zip` with both, the guides and the licences. PyNifly is bundled.
`build_exe.bat --force` replaces a zip of the same version. It runs every test first and stops at the first one
that fails, before building anything.

## Tests

```powershell
Get-ChildItem tests\test_*.py | ForEach-Object { python -I $_.FullName }
```

## Licence

Corpus Omnia's code is licensed under the **GNU General Public License, version 3** ([LICENSE](LICENSE)). This covers
the code only. The files it generates are derived from the mods it reads and are for **personal use only**: no licence
to distribute them is granted or implied (see the notice at the top). PyNifly (`third_party\pynifly`) is GPLv3 too; its README there says where its source is.

## Translations

Everything the app shows goes through gettext, in four domains, each with a template in `locale\`:

| Domain | What it covers |
|---|---|
| `corpus_omnia` | The window: the Corpus Omnia tab, Settings and every tool's tab |
| `corpus_renovatum` | Corpus Renovatum's women's heads, skins, UBE steps and their messages |
| `hph_male_plus` | Corpus Renovatum's men's heads |
| `corpus_integrum` | Corpus Integrum's steps and messages |

`python -I pot_extract.py` rewrites all four templates. To contribute a translation, open a `.pot` in
[Poedit](https://poedit.net/), save your language as `locale\<language>\LC_MESSAGES\<domain>.po` (Poedit writes the
`.mo` beside it), and open a pull request with the `.po` files. Without a translation everything reads in English.
