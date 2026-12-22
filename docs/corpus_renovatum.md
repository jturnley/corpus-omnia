# Corpus Renovatum - NPC Remaster Tool

Part of **[Corpus Omnia - Universal NPC Overhaul Tool](../README.md)**, beside **[Corpus Integrum - NPC Style Unifier](corpus_integrum.md)**: the **Corpus Renovatum** tab of the Corpus Omnia app. Versions 2.x and earlier were the separate **HPH SMP Head Tool**; see "Upgrading from 2.x" below.

> **PERSONAL USE ONLY.** The heads, physics files and plugins Corpus Renovatum generates are for use in your own game only. They are derived from other authors' mods, and no licence to distribute them is granted or implied. See "Personal use only" below.

Batch-upgrades the NPC heads in your load order that use **High Poly Head (HPH)**, for women and men.

**Women's heads**

| Mode | What it does |
|---|---|
| **SMP physics only** (`smp`) | Adds [Predator]'s HP_Head SMP physics (lips, cheeks, nose, throat) to HPH heads, and to HPH+ heads in `both` mode. |
| **High Poly Head+ only** (`hphp`) | Converts HPH heads to High Poly Head+ and carries each NPC's sculpt over. No physics. |
| **HPH+ with SMP physics** (`both`) | Converts to HPH+ and adds the SMP physics. |

**Men's heads**

There's no male High Poly Head+, so the tool builds one on your PC: it fits HPH+ onto High Poly Head's male head, and carries over HPH+'s expressions and HPH male's character-creation and race morphs. RaceMenu then offers it for male characters (`HPHP Male.esp`). It can also convert male NPC heads to it, vanilla male heads included, with or without SMP physics. See "Men's heads" below.

The tool reads everything through your load order (an MO2 profile or a plain Data folder). It never changes an existing file; everything it makes goes into one new mod, `Corpus Renovatum Output`, with a report of every head.

## Requirements

This tool contains **no files from the mods it builds on**. It reads them from your own install and stops with a link to the download page if one is missing. Please download them from the authors' pages linked here, and endorse them. The Setup page of the window shows which ones it found.

### Required

| Mod | Where to get it |
|---|---|
| **High Poly Head+** | https://www.nexusmods.com/skyrimspecialedition/mods/165964 |
| **High Poly Head SE 1.4** | https://drive.google.com/drive/folders/1V_jcYzwTiKnSv8Dbv-7Z0hh9SWbkn6Bi |
| RaceMenu | https://www.nexusmods.com/skyrimspecialedition/mods/19080 |

### For physics (optional, detected)

| Mod | Where to get it |
|---|---|
| **[Predator] High Poly Head SMP - Lips and Throat** | **LoversLab only (NSFW: adult content site):** https://www.loverslab.com/files/file/37160-high-poly-head-smp-lips-and-throat/. Its author permits no other download source, so don't re-upload it or anything made from it. |
| Faster HDT-SMP | https://www.nexusmods.com/skyrimspecialedition/mods/57339 |
| SMP Fixes (required by the SMP head) | **LoversLab (NSFW: adult content site):** https://www.loverslab.com/files/file/47329-smp-fixes/. **Or** GT Softbody, which includes the same files: https://www.nexusmods.com/skyrimspecialedition/mods/152103 |

Without [Predator]'s head, the physics options are off and everything else works: women's heads convert to HPH+ with High Poly Head's own female head as the reference, and men's heads convert without physics.

**DeepFit** (https://github.com/nicklo8382-sys/DeepFit) is detected too; see "DeepFit".

### Needed for HPH+ expressions

- Expressive Facegen Morphs SE: https://www.nexusmods.com/skyrimspecialedition/mods/35785
- Expressive Facial Animation - Female (and - Male, for men): https://www.nexusmods.com/skyrimspecialedition/mods/19181

### Tool requirements

- Nothing else for the exe. **PyNifly**, which reads and writes the meshes, comes with it (GPLv3, unmodified, in `third_party\pynifly`; see its README there). **PyNifly folder** under Advanced picks another copy.
- If you run from source instead of the exe: Python 3.11+ and `pip install -r requirements.txt` (numpy, scipy, lz4, PySide6-Essentials).

## Installing

Corpus Renovatum comes with Corpus Omnia: see [its guide](../README.md#installing).

## Using the app

1. Run `Corpus Omnia.exe`. If it's installed inside a portable MO2 instance or Skyrim's Data folder, the game setup is filled in for you.
2. **Corpus Omnia, Settings:** choose Mod Organizer 2 (its folder and profile), Vortex or no mod manager (the game's Data folder; **Find the game** looks for it). The page lists what's installed. With Vortex, deploy first. See "Your game" in the [suite guide](../README.md).
3. **Corpus Renovatum, Output:** it says if generated output has to be disabled first. Leave the output mod at its default: `<MO2>\mods\Corpus Renovatum Output` with MO2, `Documents\Corpus Omnia\Corpus Renovatum Output` with Vortex or no mod manager (install it in Vortex as an archive, or copy its contents into Data). Women's and men's heads both go into it.
4. **Women's heads** and **Men's heads:** choose what to do. Options that need a mod you don't have are greyed out, with the reason.
5. **Run:** check the summary and click **Start**. Try **Dry run** first to see what would change. The log shows each step as it starts and counts the heads as they're checked and converted, so you can see it's working. On a large load order a full run can take half an hour (see "How long a run takes").
6. In your mod manager, enable the output mod and place it **below** (so it wins over) every mod whose heads it replaces. Enable its plugins (`HPHP Male.esp`, and any `HPHP Female Heads - *.esp` and `HPHP Male Heads - *.esp`), and keep them last.

### PGPatcher users

Like PGPatcher does with DynDOLOD and TexGen output, this tool won't run while PGPatcher's output mod or its own earlier output is enabled, so heads are always built from the original meshes. It recognises PGPatcher's output by the files PGPatcher writes into it, and its own by the marker files it writes (or the name `Corpus Renovatum Output`, its 2.x name `HPHP_Tool_Output`, the names of the two output mods before 2.0.0, `HPH_SMP_Head_Output` and `HPH_Male_Plus_Output`, or your chosen output folder's name), whatever the mods are called. The order is:

1. Disable PGPatcher's output mod (e.g. `pg_output`) and this tool's output mod.
2. Run this tool.
3. Enable the output mod and PGPatcher's output mod again.
4. Run PGPatcher as usual so it patches the new heads.

Whenever you change NPC or head mods, do all four steps again.

Each run replaces what it made last time in the output folder: a women's run replaces the women's files and a men's run the men's, so running only one keeps the other's files. Each side lists its files in the folder (`corpus_renovatum_files.txt`, `hph_male_plus_files.txt`). Where both write the same file, a plugin's RaceMenu `morphs.ini` or a MuFacialExpressionExtended ini, each keeps its own lines in it. The tool refuses to write into a non-empty folder it didn't create.

**Upgrading from 2.x:** the HPH SMP Head Tool 2.x wrote to `HPHP_Tool_Output`. Rename that mod to `Corpus Renovatum Output` in MO2 (right-click, Rename), so it keeps its place in the left pane, or let the next run write a new `Corpus Renovatum Output` and remove the old one. The tool still recognises a 2.x output and renames its own files in it on the next run. Its settings are read from the 2.x file the first time. The override plugins keep their names (`HPHP Female Heads - <plugin>.esp`, `HPHP Male Heads - <plugin>.esp`), so your load order and saves don't change.

**Upgrading from 1.x:** 1.x wrote women's heads to `HPH_SMP_Head_Output` (and the separate HPH Male Plus tool wrote `HPH_Male_Plus_Output`). Disable or remove those, then run the tool for women and men to fill `Corpus Renovatum Output`.

From the command line, with `corpus-omnia-cli.exe` (next to `Corpus Omnia.exe`; see
[Corpus Omnia's guide](../README.md#command-line)):

```powershell
corpus-omnia-cli check --mo2 "D:\SkyrimSE-MO2"                              # what's installed, as Settings shows it
corpus-omnia-cli both --mo2 "D:\SkyrimSE-MO2" --accept-personal-use                               # women's heads
corpus-omnia-cli men --mo2 "D:\SkyrimSE-MO2" --facegen --vanilla --smp --accept-personal-use      # the male head and men's heads
corpus-omnia-cli morphs --mo2 "D:\SkyrimSE-MO2" --accept-personal-use                             # new mouth morphs (DeepFit, PPA) only
```

`corpus-omnia-cli both --help` and `corpus-omnia-cli men --help` list every option. From the source folder,
`python -I corpus_omnia_cli.py` takes the same commands, and `python gui.py` opens the window.

Building the exe is described in [Corpus Omnia's guide](../README.md#building-the-exe).

## What gets skipped, and why

Every FaceGen head is listed in `corpus_renovatum_report.csv` with its action and a reason:

- **no HPH/HPH+ head**: vanilla or other head meshes. Left alone (see "Vanilla heads" to convert vanilla female heads).
- **child head / child NPC**: children's heads are never changed, in any mode or layout. A head counts as a child's when its NPC's race is flagged Child, or when any of its shapes is a head part named for children. Head parts children share with others are never switched to HPH+, so the adults sharing them get SMP only (`both`) or are skipped (`hphp`).
- **no active NPC record behind this FaceGen file**: nothing in the game uses the file, and its age can't be checked. Left alone; it doesn't stop shared head parts from converting.
- **layout N head: ...**: a COtR-style head this side doesn't give SMP: a man's head (the men's side does, with physics on), or a head too far from its layout's base (see "COtR heads").
- **layout N head: its shape is too unlike HPH's for [Predator]'s physics**: the head is on a layout of its own that doesn't line up with HPH closely enough for its weights, such as the Erin race's anime head (2,387 vertices, which lies about 0.47 units off HPH, median). Left alone.
- **vanilla head: ...**: with `--vanilla`, a vanilla head that couldn't be converted, and why.
- **already has another SMP config: ... (why)**: the head already uses a physics setup the tool can't keep alongside HP_Head SMP: a config missing from the load order, one that simulates a head shape or one of HP_Head SMP's bones, or one using what a merged file can't keep exactly (a shape shared as `private`, `<shape>`, patterns). **already has more than one other SMP config**: likewise. Left alone. A head whose hair has its own physics is otherwise converted; see "Hair with its own physics".
- **head skinned to other bones**: the head uses custom bones. Left alone, in every mode, because neither the SMP weights nor the HPH+ rebuild would keep them.
- In `hphp` mode, a head that already has HP_Head SMP is converted with its physics kept rather than losing it.
- **SMP only: head part shared with ...**: see below.

**Hair with its own physics.** Some hair mods give NPCs' FaceGen heads their own SMP config (Vanilla Hair Remake SMP's NPC files, for example, point each head at its hairstyle's `...\hair\smp\nord01.xml`). HDT-SMP reads only one config per FaceGen head, so such a head can't simply get HP_Head SMP as well. The tool writes one file per hairstyle instead, `SKSE\Plugins\hdtSkinnedMeshConfigs\HP_Head SMP\Hair\<hairstyle> <id>.xml`: this run's `HP_Head.xml` with the hair's own bones and constraints after it, and points those heads at it. The hair's settings are renamed so that neither part changes the other's (HDT-SMP's unnamed defaults carry over from one element to the next, which would otherwise mix them), and both read exactly as they do on their own. The report says `physics merged with its hair's SMP config ...` for those heads. Without physics (`hphp`), these heads are converted and keep their hair's config as it is.

**Shared head parts.** An NPC's head part model and TRI files are shared by every NPC using that head part, including the player at character creation. The tool therefore switches a head part to HPH+ only if *every* FaceGen head using it (and every head part sharing its files) converts cleanly. Otherwise those heads fall back to SMP-only (`both`) or are skipped (`hphp`).

**Extra morphs on switched head parts.** [Predator]'s SMP head uses MuFacialExpressionExtended to attach PPA's mouth morphs (`PPA_HPH.tri`) to the HPH head's expression TRI. Those morphs are built for HPH's vertices, so when a head part switches to HPH+, the tool carries them over to HPH+ (as `PPA_HPH_HPHP.tri`) and writes a copy of the `.ini` that points at it. Any other MuFacialExpressionExtended file that extends a switched head part is handled the same way.

**Face skin textures that aren't installed.** Some NPC mods' heads name their skin textures in race folders (NITHI's, for example, name `textures\actors\character\bretonfemale\femalehead.dds`) that only a particular skin mod installs. Without one, the game draws the face with no skin texture under its tint, and the face comes out pale and flat next to the body. Every head a side writes (converted or given physics) keeps the textures its FaceGen head named, except a skin slot (diffuse, normal, subsurface, detail, specular) whose file nothing in your load order provides: that slot takes the NPC's own head texture set from its winning record, or, when it has none, its race's default face texture set for its sex (or the first of the race's face texture sets for that sex, when it names no default), read through the template for an NPC that takes its face from one. A slot whose replacement isn't installed either keeps its old path. The FaceGen tint is never changed. The run says how many heads this happened to, and the report's detail names the old and new paths and the texture set used. Installing the skin mod the NPC mod expects puts the heads back on their own paths on the next run.

**Player character.** If your character uses a head part that gets switched to HPH+, RaceMenu builds your head from HPH+ from then on. An existing RaceMenu sculpt made on HPH may not carry over cleanly.

## How long a run takes

Both sides read every FaceGen head in your load order, then rebuild each head they convert: the sculpt is carried over vertex by vertex and the head is checked after writing. That last step takes most of the time, about a tenth of a second to a few tenths per head across all worker processes (**Worker processes** under Advanced; more is faster if you have the cores).

**Only what changed is redone.** After the first run, each side keeps the heads it made last time whose FaceGen file hasn't changed (same mod or archive, same size and date) and that would be built the same way (same head part, same options). It reads and converts only new or changed heads, so a run after adding a few NPC mods takes a fraction of the time. Everything is redone when the tool is updated, when you change a side's options, or when High Poly Head, High Poly Head+ or [Predator]'s head changes. Head part files, `morphs.ini`, the SMP config and the NPC plugins are always rebuilt, as they're quick. Turn on **Rebuild every head** on the Run page (`--full` on the command line) to redo every head anyway. If a run stops partway, the next one redoes everything. Each side keeps its notes in the output (`corpus_renovatum_cache.json`, `hph_male_plus_cache.json`).

The men's side usually takes longer than the women's, but not because a man's head is slower: building the male HPH+ head takes only seconds. Most load orders simply have more male NPCs. On a load order with about 12,000 FaceGen files, the women's side converted about 3,600 heads in 10 minutes and the men's side about 6,400 in 15 minutes, nearly twice as many, mostly from **Include NPCs on the game's own male head**: there are many more vanilla men (guards, bandits, soldiers) than vanilla women.

## Neck seams

Every skin draws its own normals at the edge of the neck, and a head's and a body's rarely agree exactly: within one skin by a few degrees, between two skins by ten degrees or more. In game that shows as a line around the neck, most of all on a nude body. Skin mods and OSkin can put any skin's head next to any other skin's body (OSkin chooses a pack for each NPC as the game runs, and its mixes take the head and the body from different packs), so matching one head to one body can't fix it.

**Neck seams** on the Output page (`corpus-omnia-cli neck`) brings every skin's head and body normal maps to the same target at the neck: the surface normal of the neck itself, from your head and body meshes. Then any head meets any body. On a test load order, ZHIZHEN's head on BnP's body went from 12° apart at the neck (31° at the worst point) to under 1°, and ZHIZHEN's own head and body from 4° to under 1° (a few degrees on the smaller mip levels, which the game uses further away).

- **What changes.** Only a band about 4 units wide at the neck. A map's normals there are turned toward the target, a little less the further from the neck, so its pores and creases are kept; the last half unit is blended into the target itself, together with the texture's padding past the edge, which the GPU blends in when it filters. Every mip level gets the same treatment, and only the 4 x 4 blocks that change are encoded again (BC7, BC1, BC3 and uncompressed maps can be; a map in another format is left as it is, and the run says so). The rest of each file stays byte for byte as it was.
- **Which maps.** Every head and body normal map (`*head*_msn.dds`, `*body*_msn.dds`) that wins in your load order, loose or in an archive: the plain `textures\actors\character` folders and their race folders, OSkin's packs (`textures\OSkin\<pack>\...`), and the folders packs point at, such as the BnP RSV packs' `textures\actors\character\RSV\...`. Beast races and children are left out. Women's maps follow the female head (High Poly Head+'s) and body meshes that win in your load order, men's the male ones; a sex whose meshes are missing is left alone.
- **Where they go.** Into their own mod, `Corpus Renovatum Neck Seams`, next to the output mod, under the same paths as the maps they replace. Enable it below every skin mod in MO2's left pane, so its maps win. The step only ever writes into an empty folder or its own mod: pointed (`--out`) at a folder that already holds other files, it stops and changes nothing. A map that is a copy of another (OSkin packs and RSV folders often hold copies) shares one file with it, but the mod can still take several gigabytes: each changed map is a whole copy of the original.
- **Run it again after adding or changing a skin.** Tick **Fix neck seams after the heads** to have **Start** do it after the heads, or use **Fix neck seams only**. Only the maps that changed are redone: each map's source (its mod or archive, size, date and content), the meshes and the settings are noted in `corpus_renovatum_neck_seams.json` in the mod; a map whose date changed but not its content is kept. A map whose skin was removed is removed, and one whose skin changed is done again. A new version of the tool redoes them all, and so does **Rebuild every head** (`--full`). If a run stops partway, the next one redoes everything. A map that can't be read is reported and left out, and the rest are done; an old map that can't be removed because a program has it open is removed by the next run (then the command ends with exit code 3, which the window doesn't count as an error). The run says how many maps it rewrote, kept and removed. **Dry run** doesn't apply: the step can't be previewed, so a dry run leaves it out, and **Fix neck seams only** waits until Dry run is unticked.
- **Speed.** Maps are worked on in parallel, one per worker process (**Worker processes**, `--workers N`). Most of the time goes to reading and writing the files.

## Skin brightness

The game draws skin by blending each character's skin tone into the skin's colour map, the same way for a body (its skin tone) and a FaceGen head (its face tint). That only looks right on a colour map painted about as dark as the game's own, and most skins are: BnP, CBBE and Reverie are within a few percent. Some are painted much lighter: ZHIZHEN's are nearly twice as light, so its skin comes out pale whatever the skin tone, and a ZHIZHEN body next to a BnP head (OSkin mixes heads and bodies of different packs, and so can a skin mod that replaces only some files) doesn't match.

**Skin brightness** on the Output page (`corpus-omnia-cli brightness`) brings every skin's head and body colour maps to one brightness for each sex, the game's own head's, so any head matches any body. On a test load order, Margret's ZHIZHEN body was predicted to come out at (161, 137, 127) in game against her BnP head's (116, 91, 82); after the step it is (104, 87, 80), next to BnP's body at (106, 77, 71).

- **What changes.** Each skin pack gets one factor for each sex and part (head, body), set from its plain map in the `female` or `male` folder (from the median of its maps when it has none, like RSV's race folders). Every map of that sex and part in the pack is scaled by it, so what differs between its maps on purpose (a race's, a vampire's, a snow elf's own skin) is kept; a mod that adds only a few variants (one race's skin, a vampire head) takes the factor of the pack it patches. A pack whose own head is already at the level keeps its body (and so its hands and genitals) as it is, since it paints its body to go with that head: BnP's male body measures about 10% darker than the game's head, but matches BnP's own head in game. Hands and the small `_etc` maps take their own pack's body factor (a mod that ships only an `_etc` map is measured on its own), and genital maps (SOS and The New Gentleman's `malegenitals`, LDD's racial ones for The New Gentleman) take the factor of the male body they're painted for: their own pack's, else the one that wins in the plain folders. Only brightness changes: each skin keeps its own hue (a texel that would go past white is brightened only as far as its colour allows), and the alpha channel is kept. A pack within 5% of the level is left as it is, and so is a pack whose factor would be below 0.4 or above 2.5 (a measurement gone wrong). The run lists every pack it changed and by how much.
- **How it measures.** As the 85th percentile of a map's brightness, on a small mip level. Unlike the average, it is barely moved by body hair, nipples and markings, which take very different shares of different maps: BnP's head, body and hands, which match in game, measure within 3% of each other.
- **Which maps.** The head, body and hand colour maps (`femalehead.dds`, `femalebody_1.dds`, `femalehands_1.dds` and their vampire, fantasy, snow elf and `_etc` variants, and the men's), and the genital maps above, that win in your load order, in the generic skin folders: `female`, `male`, the race folders, RSV's `textures\actors\character\RSV\<race>`, and OSkin's packs. One NPC's own skin folder (a follower's) is left alone, since it is made for that NPC's face, and so are beast races and children.
- **Where they go.** Into their own mod, `Corpus Renovatum Skin Brightness`, next to the output mod, under the same paths. Enable it below every skin mod. As with the neck seams, the step writes only into an empty folder or its own mod, and copies of one map share one file.
- **Run it again after adding or changing a skin.** Tick **Match skin brightness after the heads**, or use **Match skin brightness only**. Only what changed is redone: each map's source (its mod or archive, size, date and content) and factor are noted in `corpus_renovatum_skin_brightness.json`; a pack whose plain map changes redoes that pack's maps. **Rebuild every head** (`--full`) redoes them all. Each changed map is encoded again whole, about half a minute for a 4K map on one core, spread over the worker processes. A map in a format that can't be read is left as it is, and the run says so; one that can't be read or written this time, or that changed during the run, is listed and tried again next run, and an old map that a program has open is removed by the next run; the rest are done either way. Then the command ends with exit code 3, and the window doesn't count it as an error. **Dry run** leaves it out.

## Old-format heads

Some NPC mods still ship FaceGen heads saved by the Skyrim LE Creation Kit: NIF stream 83, with `NiTriShape` shapes, where SE's own are stream 100 with `BSDynamicTriShape`. SE loads them without complaint but misreads their skinning, so in game the face is torn: the eyes break into shards, and one eye shows through the cheek. PGPatcher (and ParallaxGen) save such a head again with new texture paths but in its old format, so their copy is torn too. Mods named "SE" aren't safe: on a test load order four of Mihail's "SE-AE version" creature packs had 40 such heads, among 163 from 12 mods (Beeing Female NG, Vominheim, Jehanna and Hammet's Dungeon Pack among them).

**UBE presets** (`corpus-omnia-cli ube-presets`, command line only) converts every CBBE 3BA BodySlide preset in the load order for UBE 2.0's body, into its own mod, *Corpus Renovatum UBE Presets*: each preset becomes "<name> (UBE)" for UBE's *UBE SE 2.0 Release Body* slider set, in BodySlide's UBE group, so BodySlide lists it and OBody NG hands it out to UBE NPCs as it does any UBE preset from the Nexus, with nothing in OBody changed. Enable the mod, then build UBE's body in BodySlide as usual (with zeroed sliders and morphs for OBody).

- **How.** The two bodies' sliders are matched by shape, not by name. Each UBE vertex follows the closest point on 3BA's body; each 3BA slider's offsets, carried over that way, are matched by UBE's sliders in least squares, held lightly toward 0. That gives a table (`corpus_renovatum_ube_presets.json` in the output), built again on every run from the 3BA and UBE installed; a preset is UBE's defaults plus the table times how far its 3BA values move from 3BA's defaults, clipped to -100..200.
- **Defaults.** A slider a preset doesn't list keeps the slider set's default, as BodySlide builds every mesh (zeroed ones too: 3BA's AnkleSize, WristSize and NeckSeam stay at 100 for small, UBE's NipplesShowUp and SkinnyMorph at theirs) and as OBody NG subtracts those defaults before morphing. The converted preset lists every UBE slider that isn't at its default.
- **OBody.** OBody NG tells a UBE preset by its slider names (a UBE slider's name holds `n|p` or `p|n`), and gives UBE NPCs (their body under `meshes\!UBE`) only UBE presets and everyone else only the others. Every converted preset lists such a slider, so it is never put on a 3BA body.
  - **-Refit presets** keep the names OBody pairs them by: "<name>-Refit Push" becomes "<name> (UBE)-Refit Push", next to "<name> (UBE)"; the additive "Female-Refit…" become "UBE Female-Refit…", converted as offsets. Without them OBody's ORefit leaves UBE bodies as they are.
  - **Your OBody rules** carry over in an include file, `SKSE\Plugins\OBody\obody_includes\zz_corpus_renovatum_ube_presets.json` in the mod, which OBody reads like any mod's: each rule in your OBody config and include files that names a converted preset (by NPC, form ID, faction, class, plugin, race and outfit) names its UBE version too, a race rule also for UBE's twin race (`00UBE_NordRace` for `NordRace`), and the UBE versions of presets kept out of random distribution are kept out too. OBody skips the preset made for the other body, so each NPC gets the one for theirs. The include file loads after yours (by its name), and is read again after each run; changes made in OBody's menu afterwards are yours to repeat for the UBE presets.
- **What carries over.** Size and proportions: breasts, shoulders, waist, hips, butt, thighs, legs. Over 700 presets, the bodies lie a median of 0.15 units from the 3BA ones, 95% within about 0.5.
- **What doesn't.** 3BA's posture sliders (HipForward, KneeHeight, CrotchBack, ButtShape2): UBE has nothing that tilts the pelvis or changes the legs' proportions, so on UBE the butt sits further back than on a preset that tilts the hips. Genital and nipple sliders: UBE has its own. UBE's muscles are shaped differently, so fit and skinny presets keep about half to three-quarters of their muscle relief, in UBE's style, and skinny ones come out a little curvier.
- **Report.** `corpus_renovatum_ube_presets.csv` lists each converted preset, its file and mod, the 3BA sliders left out, slider names 3BA doesn't have (often a feet or hands set's), and any UBE slider clipped at -100 or 200.
- **Not carried.** OBody's nipple and genital randomizing (CBBE only in OBody) and its built-in ORefit values (made for CBBE and UNP) don't apply to UBE bodies, converted presets or not.

**Old-format heads** on the Output page (`corpus-omnia-cli oldheads`) finds every winning FaceGen head in the old format and writes it again in SE's format, with nothing else changed.

- **What changes.** Only the file format and the shapes' block type. Nodes, shapes, vertices, triangles, UVs, skinning, body-part partitions, shaders, textures, alpha and the root's strings (an SMP config pointer) are carried over as they are, and every head is checked against its original after writing; a head that doesn't come out the same, or holds something that can't be carried over (a shape that isn't a `NiTriShape`, extra data other than strings), is left as it is, and the run names it and says why. Bone weights are stored as SE stores them, to about four decimal places.
- **Which heads.** Every FaceGen head (`meshes\actors\character\facegendata\facegeom\<plugin>\<formid>.nif`) that wins in your load order, loose or in an archive, whose header says Skyrim LE. PGPatcher's output and this step's own mod are never read: the original mod's head is, so PGPatcher's re-saved copy doesn't count as the head. Heads in SE's format are left alone, and so are files in any other game's format.
- **Where they go.** Into their own mod, `Corpus Renovatum Old Heads`, next to the output mod, under the same paths. Enable it below every NPC mod and above Corpus Renovatum's output mod, so its heads win over the NPC mods' and the output's HPH+ heads win over them, then run PGPatcher again so it patches the new heads. As with the neck seams, the step writes only into an empty folder or its own mod.
- **Run it again after adding NPC mods.** Tick **Convert old-format heads after the heads**, or use **Convert old-format heads only**. Only what changed is redone: each head's source (its mod or archive, size and date) is noted in `corpus_renovatum_old_heads.json`; a head whose mod now ships it in SE's format, or that is gone, is removed from the mod. **Rebuild every head** (`--full`) redoes them all. **Dry run** (`--dry-run`) lists the old-format heads by the mod or archive they come from and writes nothing. A head that can't be written this time is listed and tried again next run; then the command ends with exit code 3, which the window doesn't count as an error.
- **Speed.** Reading the headers of every head takes seconds for loose files; heads in archives are read whole. Converting takes a fraction of a second per head, spread over the worker processes.

## High Poly Head+ Heads (separate download)

`HPH+ Heads <version>.zip` holds ready-made HPH+ heads. The male HPH+ head: the head, its expression, character-creation and race TRIs, its eight expression packs, `HPHP Male.esp` and its `morphs.ini`, built from stock High Poly Head 1.4 and High Poly Head+. Install it with your mod manager instead of running the men's side when you only want the head, for your character or for NPCs you make in the Creation Kit or RaceMenu. Its installer asks the same questions as High Poly Head's: choose the face morphs (Vanilla, No Sunken Vampire Face, Expressive Facegen Morphs) and facial animations (Vanilla, Expressive Facial Animation Male) you chose there. It also offers HPH+'s female head with the UVs around the eyes of the High Poly Head layout you use (Default or Symmetrical Eyes (Female)); place it below High Poly Head+.

To convert existing NPC heads, use the tool: it builds its own copy of the head from your load order. Don't install both copies of `HPHP Male.esp`.

Maintainers build it with `python resource_pack.py --hph-zip "High Poly Head v1.4 (SE).zip" --hphp "<High Poly Head+ mod folder>"`. It builds the head once for each combination of High Poly Head's options, puts files that are the same in all of them in the core folder, and writes the FOMOD.

## Men's heads

The male High Poly Head+ is built on your PC each run, from your own High Poly Head and High Poly Head+ installs: HPH female is registered onto HPH male (its eye openings fitted to HPH male's, so the lids hug the game's male eyes), kept symmetric left to right, and HPH+ follows it through its binding to HPH female, so the male head has HPH+'s 5,939-vertex mesh, with its UVs moved onto HPH male's layout so the male textures line up. Its expressions are HPH+'s own, turned and scaled to the male shape; its character-creation and race morphs (and SkinnyMorph) come from HPH male. The output mod (`Corpus Renovatum Output`, shared with the women's heads) holds the head, its TRIs and expression packs, `HPHP Male.esp` and its `morphs.ini`. RaceMenu then offers it for male characters of every race except Argonians and Khajiit.

- **Convert male NPC heads** (`--facegen`): every male NPC FaceGen head on HPH male's mesh is converted, sculpt carried over, and the HPH male head parts they use switch to the male HPH+ head. Head parts that share files switch together, and only when every head using them converts.
- **Include NPCs on the game's own male head** (`--vanilla`): converted too, and given the male HPH+ head part through small ESL-flagged override plugins, `HPHP Male Heads - <plugin>.esp`. Enable them all, after every other plugin.
- **Add SMP physics** (`--smp`, needs [Predator]'s head): [Predator]'s 13 lip, cheek, nose and throat bones, moved onto the male face, configured by their own `SKSE\Plugins\hdtSkinnedMeshConfigs\HPH Male Plus\HP_Head_Male.xml`, so the women's `HP_Head.xml` isn't changed. With DeepFit installed, it moves the mouth bones instead of physics.
- **Hair with its own physics** works as on the women's side (see "Hair with its own physics" above): a man's head whose hair has its own SMP config, as Vanilla Hair Remake SMP's NPC files give, is converted too. Without physics it keeps its hair's config as it is; with **Add SMP physics** it points at one merged file per hairstyle, `SKSE\Plugins\hdtSkinnedMeshConfigs\HPH Male Plus\Hair\<hairstyle> <id>.xml`, which holds `HP_Head_Male.xml` and the hair's config. A head whose config is missing from the load order, configures a head shape, can't share one file with `HP_Head_Male.xml`, or that has more than one config, is left alone, with the reason in the report (`has an SMP config`).
- Children, female NPCs, NPCs that take their looks from a template and FaceGen files with no NPC record are left alone. Every head and what happened to it is in `hph_male_plus_facegen.csv` in the output.

## DeepFit

[DeepFit](https://github.com/nicklo8382-sys/DeepFit) moves the SMP head's lip, corner, throat and cheek bones itself during oral scenes, fitting them around the partner. SMP physics on the same bones overwrites what it sets, so the two fight. When DeepFit fits women's mouths too (`MalesOnly = 0` in its `DeepFit.ini`, "Women's heads too" in its menu), the tool's `HP_Head.xml` makes those 13 bones kinematic: they follow DeepFit instead of physics and still push what they touch. Nose Center keeps its physics.

- `--deepfit auto` (the default) does this when DeepFit's DLL is in your load order and `MalesOnly = 0`. With `MalesOnly = 1`, DeepFit leaves women's heads to their physics and nothing changes.
- `--deepfit on` always hands the bones over. `--deepfit off` never does.
- In the window: **DeepFit moves the mouth bones** on the Women's heads page, which also says whether DeepFit was found and fits women's mouths.
- The cheeks no longer jiggle outside scenes while DeepFit has them. If you turn DeepFit's women's setting off later, run the tool again.
- DeepFit ships its jaw, lip and throat morphs for women's HPH heads (`DF_HPH_Human_Female.tri`, through its MuFacialExpressionExtended file). They're built for HPH's vertices, so the tool carries them over to HPH+ for the head parts it switched, the same way as PPA's. Installed DeepFit (or any other mouth-morph mod) after your last run? `--morphs-only` updates the existing output's morph extensions without rebuilding any head, so PGPatcher's output can stay enabled.

## Vanilla heads (optional)

**Also convert vanilla female heads** (`--vanilla`, with `hphp` or `both`) converts NPCs that still use the game's own female head to HPH+. It covers the human, elf and orc races (vampire variants and Dremora included), and the base game's own NPCs as well as mod-added ones. Their sculpt, race shape (elf ears and so on) and FaceGen tint carry over. Brows, hairlines and hair near the scalp move with the skin under them; eyes and the mouth stay as they are, as they do on HPH heads.

Khajiit and Argonian heads and other custom heads can't be converted. Vanilla male heads are handled on the men's side (see "Men's heads").

Vanilla head parts (FemaleHeadNord and the rest) are shared by every NPC on the vanilla head and by the player, so they can't be switched by replacing files the way HPH head parts are. Instead the tool gives each converted NPC High Poly Head+'s own head part (`FemaleHead_HPHP` from `HPHP.esp`), through generated override plugins:

- One small ESL-flagged plugin, `HPHP Female Heads - <plugin>.esp`, for each plugin that holds a converted NPC's winning record. Each copies that winning record unchanged except for its head part list, so the NPC keeps whatever every other mod gave it.
- Before 2.0.0 these were named `HPHP Heads - <plugin>.esp`. If you still have plugins with that name, they come from an earlier run: disable them, or rename them to the new name (they hold only overrides, so the rename is safe).
- **Enable all of them and keep them at the end of your load order.** A plugin loading after them that edits the same NPCs would put the vanilla head part back and leave that NPC with mismatched expressions.
- They're generated patches like the FaceGen heads: run the tool again whenever you change NPC mods, and don't edit them by hand.

Skipped, with the reason in the report: child races, NPCs that take their looks from a template, FaceGen files with no NPC record behind them, and heads whose head part isn't a vanilla-layout face. Heads saved in Skyrim LE's format (`NiTriShape` shapes) are converted too, and come out in SE's format (see [Old-format heads](#old-format-heads)). Vanilla faces were painted for the vanilla mesh, so expect the same small texture misfits as on HPH heads converted to HPH+.

## COtR heads (SMP only)

In `smp` and `both` modes the tool also gives SMP physics to female heads on other head layouts, such as COtR (Redguarddiaspora's Refined series, 3,127 vertices) and COtR HQ (Karura's Ordinary People, 12,206 vertices). These heads keep their own mesh, UVs, textures and expression TRIs, and only gain the helper bones and weights. They are never converted to HPH+, because HPH+ has different UVs and their skins wouldn't line up.

- **How the weights are made.** The tool finds each such layout through the female face head parts in your plugins, and reads its base mesh from the head part's expression TRI. Each base vertex takes [Predator]'s weights at the closest point on the HPH head. The run log says how many such layouts it found. A layout whose fit to HPH is worse than 0.15 units (median) or 0.6 units (95th percentile) where the helper bones act is left alone, which is the case for the beast-race and child layouts.
- **Male heads get theirs from the men's side.** [Predator]'s SMP head is female, so its bones sit where a woman's lips and throat are. With **Add SMP physics** (`--smp`), the men's side gives male heads on other layouts the male HPH+ head's physics instead: each base vertex takes the male head's weights at the closest point, the bones sit where a man's lips and throat are, and the head shape names go into the men's own `HP_Head_Male.xml`. Its fit limit is looser, 0.35 units (median) and 0.8 (95th percentile), because a male head mesh is a sculpt of its own rather than a fit of HPH's: Dark Brotherhood DF Edition's male head, for one, lies 0.25 units off evenly over the lips, nose and throat. Beast-race layouts still don't line up and are left alone.
- **Head parts with no sex flag count for either side.** Some face head parts are flagged neither male nor female (UBE's are). Such a layout can be fitted by either side, and the NPC's own record says whose head it is: a woman's goes to this side, a man's to the men's side.
- **Children are never included.** Child head parts don't define or join a layout, and child heads are skipped before anything else (see "What gets skipped").
- **Heads far from their layout's base are skipped,** more than 3 units where the bones act. This is a second safeguard against a head in another frame.
- The head shape names (`0HeadFemale`, `KWA_FemaleHead`, ...) are registered in `HP_Head.xml` like any other SMP head.
- `--no-cotr` turns this off.

## UBE heads (SMP only)

In `smp` and `both` modes, female NPCs on UBE 2.0's head (11,498 vertices; UBE followers and NPCs moved to UBE's races) get the physics [Predator] made for UBE rather than a fit of HPH's. [Predator] ships its own copy of UBE's head, `meshes\!UBE\Head\FemaleHead_tangent.nif`, with the lip, cheek, nose and throat bones authored on it, and `UBE_Head_SMP\UBE_Head_SMP.xml` for them. Every UBE FaceGen head has that mesh's vertex order, so its weights and helper nodes go on as they are, and the head points at `UBE_Head_SMP.xml`. The output carries a copy of that file with the heads' shape names added (cloned from its `00UBE_FemaleHead` entry), with the lips stopped at the teeth and DeepFit's bones handed over as for `HP_Head.xml`. A head whose hair has its own physics points at one file per hairstyle under `UBE_Head_SMP\Hair`, as HPH heads do under `HP_Head SMP\Hair`.

- UBE heads keep their mesh, UVs, textures and expression TRIs, and are never converted to HPH+: UBE's UVs and neck are its own, made for UBE's body.
- [Predator]'s copy of the head must win over UBE 2.0's own (its lip bones are how the tool knows it). When it doesn't, or `UBE_Head_SMP.xml` is missing, the run says so and UBE heads are treated like COtR heads (see above).
- UBE's head parts are flagged neither male nor female, so the NPC's own record decides: only women's UBE heads get these physics.
- In `hphp` mode UBE heads are left alone, with that reason in the report.
- **Experimental, command line only:** `--target ube` (with `hphp` or `both`) gives converted heads UBE's head instead of HPH+: the NPC's face fitted onto UBE's mesh as it is onto HPH+'s, UBE's UVs, skin textures and skinning, the neck edge left where UBE's body meets it, and UBE's mouth in place of the NPC's (UBE's Orc race uses the same human mouth, so tusks go). No head part files change. The NPCs aren't moved to UBE's races yet and their face tints aren't redrawn for UBE's UVs, so this output is for checking heads, not for playing. See [the UBE scope](corpus_renovatum_ube_scope.md).

## Lip physics

The tool keeps [Predator]'s lip physics as shipped, with one change: **the lips stop at the teeth.** The lips rest only a fraction of a unit in front of the teeth, so any inward travel lets them swing behind the teeth when the head jerks, which looks like a skull grin. The tool gives every lip a hard stop at its rest depth: lips still move outward, up, down and sideways, but never into the mouth. (The teeth can't be made a collision object instead: the inner lip touches them at rest, so physics would push the lips constantly.) With DeepFit moving the lips, none of this applies: physics doesn't move them at all.

Lip contact needs a collision config on the other mesh that doesn't exclude the `HighPolyHead` tag. PPA (Penetration Physics) and GT Softbody both work. After editing `HP_Head.xml` by hand, type `smp reset` in the console to reload it.

## Personal use only: don't redistribute the output

The generated mods contain geometry, morphs and physics data derived from High Poly Head+, High Poly Head, the expression mods and [Predator]'s SMP head. They are **for personal use only**, in your own game. No licence to distribute them is granted or implied, by Corpus Omnia, by its GPL or by running the tool. Share the tool, and let people generate their own output from their own downloads of these mods.

The tool runs only once you accept this: tick **I accept** on Corpus Omnia's Settings page, or give `smp`, `hphp`, `both`, `men` or `morphs` the `--accept-personal-use` flag. A chatbot, coding assistant or other agent working for you is expected to put the question to you and get your answer before it uses that flag (see [AGENTS.md](../AGENTS.md)).

## Licence

Corpus Renovatum's code is part of Corpus Omnia, licensed under the **GNU General Public License, version 3**
([LICENSE](../LICENSE)). This covers the code only. The files it generates are derived from the mods it reads, and the
rule above still applies to them.

## Translations

See [Corpus Omnia's guide](../README.md#translations).
