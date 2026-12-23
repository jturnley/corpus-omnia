# Corpus Renovatum: UBE heads and bodies

Part of **[Corpus Renovatum - NPC Remaster Tool](corpus_renovatum.md)**, in **[Corpus Omnia - Universal NPC Overhaul Tool](../README.md)**. The UBE conversion carries NPCs and bodies across from CBBE 3BA and High Poly Head to **UBE 2.0**. In the app it is **Convert to UBE head and body** on Corpus Renovatum's **Women's heads** page, and on the command line `corpus-omnia-cli ube <step>`.

> **PERSONAL USE ONLY.** The heads, plugins, presets, include files and tables these steps generate are for use in your own game only. They are derived from other authors' mods, and no licence to distribute them is granted or implied. See "Personal use only" below.

| Step | What it does | Output mod |
|---|---|---|
| `presets` | Converts CBBE 3BA BodySlide presets for UBE 2.0's body, with your OBody rules: every one, or those you choose | `Corpus Renovatum UBE Presets` |
| `choose` | Lists your 3BA presets and chooses them in the preset list; makes nothing else | (the preset list) |
| `heads` | Experimental: moves women's heads on High Poly Head to UBE 2.0's head, and their NPCs to UBE's races | `Corpus Renovatum UBE Heads` |

The plan for the heads is in [corpus_renovatum_ube_scope.md](corpus_renovatum_ube_scope.md).

## In the window

Turn on **Convert to UBE head and body** on Corpus Renovatum's **Women's heads** page; its options show under it while it's on. **Start** then runs the heads step into the **UBE output mod** and the presets step into *Corpus Renovatum UBE Presets* next to it. **Convert the presets only** runs just the presets, and doesn't need PGPatcher's output off. **Include NPCs on the game's own female head** and **Add SMP physics** below apply to UBE heads too; with only the UBE conversion on, physics goes to the UBE heads alone.

It can run together with **Convert to High Poly Head+**, to make both sets and switch between them.

> **Enable only one set of Corpus Renovatum's heads at a time:** `Corpus Renovatum Output` (High Poly Head+) or `Corpus Renovatum UBE Heads`, with its plugins. Both hold heads for the same women, so with both enabled the last one in your mod list overwrites the other's. To use men's heads with the UBE set, make them into an output folder of their own, with the women's High Poly Head+ conversion off (`men --facegen --out <folder>` on the command line), and enable that one beside it.

After switching sets, run Corpus Integrum's survey, generate, bake and check steps again if you use it: its faces are made for the head each NPC wears.

## Presets

The presets step (`corpus-omnia-cli ube presets`) converts every CBBE 3BA BodySlide preset in the load order, or only those you choose, for UBE 2.0's body, into its own mod, *Corpus Renovatum UBE Presets*: each preset becomes "<name> (UBE)" for UBE's *UBE SE 2.0 Release Body* slider set, in BodySlide's UBE group, so BodySlide lists it and OBody NG hands it out to UBE NPCs as it does any UBE preset from the Nexus, with nothing in OBody changed. Enable the mod, then build UBE's body in BodySlide as usual (with zeroed sliders and morphs for OBody). Run it again after adding presets; every run rewrites the mod. `--dry-run` counts the presets it would convert.

### Choosing presets

In the window, turn on **Only the presets I choose** and click **Choose presets…**. It lists every CBBE 3BA preset in your load order, with its mod and file and a search box, like Corpus Integrum's Choose mods…: tick the ones you want and click **Save the preset list**. A preset's -Refit presets aren't listed on their own; they go with it, as OBody pairs them by name ("Bombshell (+2 refits)"). The additive "Female-Refit…" presets have no base, so they are rows of their own. A preset the list names that is no longer installed stays ticked, shown as not installed, until you untick it.

The list is a small text file, `%LOCALAPPDATA%\Corpus Omnia\Corpus Renovatum\ube_presets.toml` unless you choose another, with one `[[preset]]` and its `name` per preset. Each run rewrites the output mod, so a preset you untick is taken out of it on the next run. With the option off, every 3BA preset is converted, list or not.

On the command line, `ube choose` shows the list and changes it, and `presets --list` converts only what it names (`--list` alone uses the window's list):

```powershell
corpus-omnia-cli ube choose --mo2 "D:\SkyrimSE-MO2" --search bombshell                  # tick marks show what's chosen
corpus-omnia-cli ube choose --mo2 "D:\SkyrimSE-MO2" --add "Bombshell" --add-matching "Curvy"
corpus-omnia-cli ube choose --mo2 "D:\SkyrimSE-MO2" --remove "Bombshell"
corpus-omnia-cli ube presets --mo2 "D:\SkyrimSE-MO2" --list --accept-personal-use      # only the list's presets
corpus-omnia-cli ube presets --mo2 "D:\SkyrimSE-MO2" --accept-personal-use             # every 3BA preset
```

`--add-matching` takes every preset whose name or mod contains the text. `choose` makes nothing but the list, so it needs no `--accept-personal-use`.

### How presets are converted

- **How.** The two bodies' sliders are matched by shape, not by name. Each UBE vertex follows the closest point on 3BA's body; each 3BA slider's offsets, carried over that way, are matched by UBE's sliders in least squares, held lightly toward 0. That gives a table (`corpus_renovatum_ube_presets.json` in the output), built again on every run from the 3BA and UBE installed; a preset is UBE's defaults plus the table times how far its 3BA values move from 3BA's defaults, clipped to -100..200.
- **Defaults.** A slider a preset doesn't list keeps the slider set's default, as BodySlide builds every mesh (zeroed ones too: 3BA's AnkleSize, WristSize and NeckSeam stay at 100 for small, UBE's NipplesShowUp and SkinnyMorph at theirs) and as OBody NG subtracts those defaults before morphing. The converted preset lists every UBE slider that isn't at its default.
- **OBody.** OBody NG tells a UBE preset by its slider names (a UBE slider's name holds `n|p` or `p|n`), and gives UBE NPCs (their body under `meshes\!UBE`) only UBE presets and everyone else only the others. Every converted preset lists such a slider, so it is never put on a 3BA body.
  - **-Refit presets** keep the names OBody pairs them by: "<name>-Refit Push" becomes "<name> (UBE)-Refit Push", next to "<name> (UBE)"; the additive "Female-Refit…" become "UBE Female-Refit…", converted as offsets. Without them OBody's ORefit leaves UBE bodies as they are.
  - **Your OBody rules** carry over in an include file, `SKSE\Plugins\OBody\obody_includes\zz_corpus_renovatum_ube_presets.json` in the mod, which OBody reads like any mod's: each rule in your OBody config and include files that names a converted preset (by NPC, form ID, faction, class, plugin, race and outfit) names its UBE version too, a race rule also for UBE's twin race (`00UBE_NordRace` for `NordRace`), and the UBE versions of presets kept out of random distribution are kept out too. OBody skips the preset made for the other body, so each NPC gets the one for theirs. The include file loads after yours (by its name), and is read again after each run; changes made in OBody's menu afterwards are yours to repeat for the UBE presets.
- **What carries over.** Size and proportions: breasts, shoulders, waist, hips, butt, thighs, legs. Over 700 presets, the bodies lie a median of 0.15 units from the 3BA ones, 95% within about 0.5.
- **What doesn't.** 3BA's posture sliders (HipForward, KneeHeight, CrotchBack, ButtShape2): UBE has nothing that tilts the pelvis or changes the legs' proportions, so on UBE the butt sits further back than on a preset that tilts the hips. Genital and nipple sliders: UBE has its own. UBE's muscles are shaped differently, so fit and skinny presets keep about half to three-quarters of their muscle relief, in UBE's style, and skinny ones come out a little curvier.
- **Report.** `corpus_renovatum_ube_presets.csv` lists each converted preset, its file and mod, the 3BA sliders left out, slider names 3BA doesn't have (often a feet or hands set's), and any UBE slider clipped at -100 or 200.
- **Not carried.** OBody's nipple and genital randomizing (CBBE only in OBody) and its built-in ORefit values (made for CBBE and UNP) don't apply to UBE bodies, converted presets or not.

`corpus-omnia-cli ube-presets` is another name for this step.

## Heads (experimental)

`corpus-omnia-cli ube heads` moves women's heads built on High Poly Head to **UBE 2.0's head**, and their NPCs to **UBE's races**, into its own mod, *Corpus Renovatum UBE Heads*. It **hasn't been checked in game yet**: try it on a few NPCs (`--only`) before trusting it with a playthrough.

```powershell
corpus-omnia-cli ube heads --mo2 "D:\SkyrimSE-MO2" --only "AI Overhaul" --dry-run --accept-personal-use   # what would move
corpus-omnia-cli ube heads --mo2 "D:\SkyrimSE-MO2" --physics --vanilla --accept-personal-use
```

- **Needs** High Poly Head and High Poly Head+ installed and enabled, as every women's run does, UBE 2.0 (`UBE_AllRace.esp` and its head and mouth meshes) and UBE's body built in BodySlide; with `--physics`, [Predator]'s UBE files, whose copy of UBE's head must win over UBE 2.0's own.
- **The heads** are converted as Corpus Renovatum converts to HPH+: each NPC's face is carried onto UBE's head, which keeps UBE's UVs, skin textures, skinning and neck edge (pointed ears come out a little rounder at the tip), and UBE's mouth replaces the NPC's. `--vanilla` takes NPCs on the game's own female head too; `--physics` gives every UBE head [Predator]'s UBE physics. `--only`, `--dry-run`, `--full`, `--deepfit`, `--exclude` and `--workers` work as for the other women's runs.
- **The NPCs** move to UBE's race for theirs: NordRace to 00UBE_NordRace, NordRaceVampire to 00UBE_NordRaceVampire, and so on for Bretons, Imperials, Redguards, the three elves and Orcs. An override plugin per plugin that owns their records, "UBE NPCs - <plugin>.esp", sets the race, replaces the face and mouth head parts with UBE's, and takes out the NPC's own skin, so she wears her UBE race's skin and body. Eyes, brows, lashes, hair, scars, name, skin tone, height and weight stay hers; eyes, brows or hair her record leaves to her old race are listed outright, since UBE's races have others. If her head and her winning record come from different mods, her face may be dark in game (with or without UBE): the run counts these and the report names them.
- **Face tints.** Each converted NPC's FaceGen tint (makeup, brows, war paint, dirt, skin tone) is painted on the game's head layout, which High Poly Head shares; UBE's head has its own. The step redraws each one for UBE's layout: every pixel of UBE's layout takes the NPC's tint at the point of HPH's surface nearest to it. The tint is read from the highest-priority copy in your load order, leaving out Corpus Integrum's output, and written where the game looks for it, so this mod must win over the mods that give these NPCs their tints. Corpus Integrum makes its own tints on UBE's layout, and its output goes below this mod. An NPC with no tint in the load order gets none, as before; the report says which.
- **Who moves:** every adult woman on an HPH (or, with `--vanilla`, vanilla) head whose race has a UBE twin. Khajiit, Argonians, elders, custom races, children, NPCs whose looks come from a template and NPCs already on UBE stay as they are; the report gives each one's reason.
- **Clothes** then come from the UBE variants of your armour mods; an armour without one is drawn as the game decides. Race Compatibility SKSE keeps race-checked dialogue and quests working for UBE's races; a mod that checks for one race form directly may treat these NPCs differently.
- **Load order.** Enable the mod below the mods whose heads it replaces, in place of the High Poly Head+ set (see the note above), and its "UBE NPCs - …" plugins after every other plugin. The HPH+ and physics runs never read this mod's heads, and this step never reads theirs: all start from the original heads, so either can run with the other's output enabled. Nor do they read Corpus Integrum's faces, so its output can stay enabled too; run it again afterwards. PGPatcher's output must be off while it runs, as for them.

## Personal use only: don't redistribute the output

The generated presets carry the shapes of other authors' presets and are fitted on 3BA's and UBE's bodies; the include file copies your OBody rules. They are **for personal use only**, in your own game. No licence to distribute them is granted or implied, by Corpus Omnia, by its GPL or by running the tool. Share the tool, and let people generate their own output from their own downloads of these mods. Every step runs only with `--accept-personal-use`, which confirms that you accept this.
