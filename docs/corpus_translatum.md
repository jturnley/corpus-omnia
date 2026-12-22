# Corpus Translatum - UBE Conversion Tool

Part of **[Corpus Omnia - Universal NPC Overhaul Tool](../README.md)**, beside **[Corpus Renovatum - NPC Remaster Tool](corpus_renovatum.md)** and **[Corpus Integrum - NPC Style Unifier](corpus_integrum.md)**. It carries NPCs and bodies across from CBBE 3BA and High Poly Head to **UBE 2.0**. It is the **Corpus Translatum** tab of the Corpus Omnia app, and `corpus-omnia-cli translatum <step>` on the command line.

> **PERSONAL USE ONLY.** The presets, include files and tables Corpus Translatum generates are for use in your own game only. They are derived from other authors' mods, and no licence to distribute them is granted or implied. See "Personal use only" below.

| Step | What it does | Output mod |
|---|---|---|
| `presets` | Converts CBBE 3BA BodySlide presets for UBE 2.0's body, with your OBody rules: every one, or those you choose | `Corpus Translatum UBE Presets` |
| `choose` | Lists your 3BA presets and chooses them in the preset list; makes nothing else | (the preset list) |
| `heads` | Experimental, command line only: moves women's heads on High Poly Head to UBE 2.0's head, and their NPCs to UBE's races | `Corpus Translatum UBE Heads` |

The plan for the heads is in [corpus_renovatum_ube_scope.md](corpus_renovatum_ube_scope.md).

## Presets

The **Presets** page (`corpus-omnia-cli translatum presets`) converts every CBBE 3BA BodySlide preset in the load order, or only those you choose, for UBE 2.0's body, into its own mod, *Corpus Translatum UBE Presets*: each preset becomes "<name> (UBE)" for UBE's *UBE SE 2.0 Release Body* slider set, in BodySlide's UBE group, so BodySlide lists it and OBody NG hands it out to UBE NPCs as it does any UBE preset from the Nexus, with nothing in OBody changed. Enable the mod, then build UBE's body in BodySlide as usual (with zeroed sliders and morphs for OBody). Run it again after adding presets; every run rewrites the mod. `--dry-run` counts the presets it would convert.

### Choosing presets

In the window, turn on **Only the presets I choose** and click **Choose presets…**. It lists every CBBE 3BA preset in your load order, with its mod and file and a search box, like Corpus Integrum's Choose mods…: tick the ones you want and click **Save the preset list**. A preset's -Refit presets aren't listed on their own; they go with it, as OBody pairs them by name ("Bombshell (+2 refits)"). The additive "Female-Refit…" presets have no base, so they are rows of their own. A preset the list names that is no longer installed stays ticked, shown as not installed, until you untick it.

The list is a small text file, `%LOCALAPPDATA%\Corpus Omnia\Corpus Translatum\presets.toml` unless you choose another, with one `[[preset]]` and its `name` per preset. Each run rewrites the output mod, so a preset you untick is taken out of it on the next run. With the option off, every 3BA preset is converted, list or not.

On the command line, `translatum choose` shows the list and changes it, and `presets --list` converts only what it names (`--list` alone uses the window's list):

```powershell
corpus-omnia-cli translatum choose --mo2 "D:\SkyrimSE-MO2" --search bombshell                  # tick marks show what's chosen
corpus-omnia-cli translatum choose --mo2 "D:\SkyrimSE-MO2" --add "Bombshell" --add-matching "Curvy"
corpus-omnia-cli translatum choose --mo2 "D:\SkyrimSE-MO2" --remove "Bombshell"
corpus-omnia-cli translatum presets --mo2 "D:\SkyrimSE-MO2" --list --accept-personal-use      # only the list's presets
corpus-omnia-cli translatum presets --mo2 "D:\SkyrimSE-MO2" --accept-personal-use             # every 3BA preset
```

`--add-matching` takes every preset whose name or mod contains the text. `choose` makes nothing but the list, so it needs no `--accept-personal-use`.

### How presets are converted

- **How.** The two bodies' sliders are matched by shape, not by name. Each UBE vertex follows the closest point on 3BA's body; each 3BA slider's offsets, carried over that way, are matched by UBE's sliders in least squares, held lightly toward 0. That gives a table (`corpus_translatum_ube_presets.json` in the output), built again on every run from the 3BA and UBE installed; a preset is UBE's defaults plus the table times how far its 3BA values move from 3BA's defaults, clipped to -100..200.
- **Defaults.** A slider a preset doesn't list keeps the slider set's default, as BodySlide builds every mesh (zeroed ones too: 3BA's AnkleSize, WristSize and NeckSeam stay at 100 for small, UBE's NipplesShowUp and SkinnyMorph at theirs) and as OBody NG subtracts those defaults before morphing. The converted preset lists every UBE slider that isn't at its default.
- **OBody.** OBody NG tells a UBE preset by its slider names (a UBE slider's name holds `n|p` or `p|n`), and gives UBE NPCs (their body under `meshes\!UBE`) only UBE presets and everyone else only the others. Every converted preset lists such a slider, so it is never put on a 3BA body.
  - **-Refit presets** keep the names OBody pairs them by: "<name>-Refit Push" becomes "<name> (UBE)-Refit Push", next to "<name> (UBE)"; the additive "Female-Refit…" become "UBE Female-Refit…", converted as offsets. Without them OBody's ORefit leaves UBE bodies as they are.
  - **Your OBody rules** carry over in an include file, `SKSE\Plugins\OBody\obody_includes\zz_corpus_translatum_ube_presets.json` in the mod, which OBody reads like any mod's: each rule in your OBody config and include files that names a converted preset (by NPC, form ID, faction, class, plugin, race and outfit) names its UBE version too, a race rule also for UBE's twin race (`00UBE_NordRace` for `NordRace`), and the UBE versions of presets kept out of random distribution are kept out too. OBody skips the preset made for the other body, so each NPC gets the one for theirs. The include file loads after yours (by its name), and is read again after each run; changes made in OBody's menu afterwards are yours to repeat for the UBE presets.
- **What carries over.** Size and proportions: breasts, shoulders, waist, hips, butt, thighs, legs. Over 700 presets, the bodies lie a median of 0.15 units from the 3BA ones, 95% within about 0.5.
- **What doesn't.** 3BA's posture sliders (HipForward, KneeHeight, CrotchBack, ButtShape2): UBE has nothing that tilts the pelvis or changes the legs' proportions, so on UBE the butt sits further back than on a preset that tilts the hips. Genital and nipple sliders: UBE has its own. UBE's muscles are shaped differently, so fit and skinny presets keep about half to three-quarters of their muscle relief, in UBE's style, and skinny ones come out a little curvier.
- **Report.** `corpus_translatum_ube_presets.csv` lists each converted preset, its file and mod, the 3BA sliders left out, slider names 3BA doesn't have (often a feet or hands set's), and any UBE slider clipped at -100 or 200.
- **Not carried.** OBody's nipple and genital randomizing (CBBE only in OBody) and its built-in ORefit values (made for CBBE and UNP) don't apply to UBE bodies, converted presets or not.

`corpus-omnia-cli ube-presets` is another name for this step.

## Heads (experimental)

`corpus-omnia-cli translatum heads` moves women's heads built on High Poly Head to **UBE 2.0's head**, and their NPCs to **UBE's races**, into its own mod, *Corpus Translatum UBE Heads*. It isn't in the window yet, and it **hasn't been checked in game yet**: try it on a few NPCs (`--only`) before trusting it with a playthrough.

```powershell
corpus-omnia-cli translatum heads --mo2 "D:\SkyrimSE-MO2" --only "AI Overhaul" --dry-run --accept-personal-use   # what would move
corpus-omnia-cli translatum heads --mo2 "D:\SkyrimSE-MO2" --physics --vanilla --accept-personal-use
```

- **Needs** UBE 2.0 (`UBE_AllRace.esp` and its head and mouth meshes) and UBE's body built in BodySlide; with `--physics`, [Predator]'s UBE files.
- **The heads** are converted by Corpus Renovatum's code, as it converts to HPH+: each NPC's face is carried onto UBE's head, which keeps UBE's UVs, skin textures, skinning and neck edge, and UBE's mouth replaces the NPC's. `--vanilla` takes NPCs on the game's own female head too; `--physics` gives every UBE head [Predator]'s UBE physics. `--only`, `--dry-run`, `--full`, `--deepfit`, `--exclude` and `--workers` work as in Corpus Renovatum.
- **The NPCs** move to UBE's race for theirs: NordRace to 00UBE_NordRace, NordRaceVampire to 00UBE_NordRaceVampire, and so on for Bretons, Imperials, Redguards, the three elves and Orcs. An override plugin per plugin that owns their records, "UBE NPCs - <plugin>.esp", sets the race, replaces the face and mouth head parts with UBE's, and takes out the NPC's own skin, so she wears her UBE race's skin and body. Eyes, brows, lashes, hair, scars, name, skin tone, height and weight stay hers; eyes, brows or hair her record leaves to her old race are listed outright, since UBE's races have others. If her head and her winning record come from different mods, her face may be dark in game (with or without UBE): the run counts these and the report names them.
- **Face tints.** Each converted NPC's FaceGen tint (makeup, brows, war paint, dirt, skin tone) is painted on the game's head layout, which High Poly Head shares; UBE's head has its own. The step redraws each one for UBE's layout: every pixel of UBE's layout takes the NPC's tint at the point of HPH's surface nearest to it. The tint is read from the highest-priority copy in your load order (Corpus Integrum's, when its output is enabled) and written where the game looks for it, so this mod must win over the mods that give these NPCs their tints. An NPC with no tint in the load order gets none, as before; the report says which.
- **Who moves:** every adult woman on an HPH (or, with `--vanilla`, vanilla) head whose race has a UBE twin. Khajiit, Argonians, elders, custom races, children, NPCs whose looks come from a template and NPCs already on UBE stay as they are; the report gives each one's reason.
- **Clothes** then come from the UBE variants of your armour mods; an armour without one is drawn as the game decides. Race Compatibility SKSE keeps race-checked dialogue and quests working for UBE's races; a mod that checks for one race form directly may treat these NPCs differently.
- **Load order.** Enable the mod below Corpus Renovatum's output, and its "UBE NPCs - …" plugins after every other plugin, Corpus Renovatum's "HPHP Female Heads - …" included. Corpus Renovatum never reads this mod's heads, and this step never reads Renovatum's: both start from the original heads, so either can run with the other's output enabled. PGPatcher's output must be off while it runs, as for Corpus Renovatum.

## Personal use only: don't redistribute the output

The generated presets carry the shapes of other authors' presets and are fitted on 3BA's and UBE's bodies; the include file copies your OBody rules. They are **for personal use only**, in your own game. No licence to distribute them is granted or implied, by Corpus Omnia, by its GPL or by running the tool. Share the tool, and let people generate their own output from their own downloads of these mods. Every step runs only with `--accept-personal-use`, which confirms that you accept this.
