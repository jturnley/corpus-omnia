# Corpus Integrum - NPC Style Unifier: scope

(Called Face Synth when this was written.)

Written 2026-12-07. Nothing is built yet except the skeleton in this folder.

## The problem

NPC face overhauls cover the vanilla cast only in part, and mod-added NPCs hardly at all. The coverage work from
2026-11-22 (`../Refined NPC coverage gaps.md`, `../Spare OP and NITHI faces plan.md`) left these gaps even after
reusing every spare Ordinary People and NITHI face:

| Group | Still without an overhaul face |
|---|--:|
| Vanilla named NPCs | 46 |
| Mod-added named NPCs with their own mod's face | 868 |
| Mod-added named NPCs with another overhaul | 385 |
| Vanilla generic NPCs | 1,562 |

Hand-made overhauls also share one problem: each author has one idea of a good face, so their NPCs look like variations
on it.

## The goal

A tool that gives every NPC without an overhaul face a **realistic High Poly Head+ face that is still recognisably
that character**, made from statistics of realistic faces you already have, and baked as normal FaceGen files.

- **Recognisable:** the NPC's current face is the *donor*. The new face keeps its identity (its distinctive shape,
  measured against the race average) and gains realistic detail.
- **Realistic and varied:** detail comes from a model learned from many realistic faces of the same race and sex,
  not from one author's faces and not from random sliders.
- **The same every time:** each NPC's random numbers are seeded from its plugin and FormID, so a rebuild gives the
  same face.
- **Like any face mod:** output is one new MO2 mod (`Corpus Integrum Output`) with FaceGen files, plus a patch plugin
  only from milestone 4 on. Nothing runs while you play.

### Not in scope

- Spawning new NPCs while you play (that's what M.O.R.W.H.A does), and any SKSE plugin.
- Skin, body and hair texture mods. Realism in screenshots depends heavily on them, but they're your load order's
  business.
- Publishing faces made from other authors' heads. The model is learned from mods on your PC, so its output is
  for your own game. See "Permissions" below.

## What we checked

- **The model is built on High Poly Head+ (decided 2026-12-07).** In this setup Corpus Renovatum's output replaces both
  HPH head meshes (`meshes\KL\High Poly Head\FemaleHead.nif` / `MaleHead.nif`) with HPH+, and converts the FaceGen
  heads, so HPH+ is what the game shows. Women and men share **one HPH+ layout: 5,939 vertices, 11,649 triangles**,
  so a single layout serves both sexes. (Plain HPH is 3,832 vertices for women and 3,598 for men.) Every head on the
  layout lines up vertex for vertex, with an identity shape transform and the same head-bone binding, so a
  principal-component (PCA) model over vertex positions works without registration.
- **Corpus heads come from the HPH+ conversions.** `Corpus Renovatum`'s reports (`hph_smp_report.csv` for women,
  `hph_male_plus_facegen.csv` for men) give each converted head's source mod. For Modpocalypse NPCs v4 that's 2,924
  heads (1,016 women, 1,908 men), converted with exactly the fit the game's head uses. The HPH+ conversion carries
  over an HPH sculpt and doesn't add detail, so the model's detail is what HPH can hold; a corpus sculpted on HPH+
  itself would add more.
- **Donors** are converted onto HPH+ the same way (`Corpus Renovatum`: `HPHPlus` for HPH women, `MaleHPHPlus` for HPH
  men, `VanillaFit` for vanilla heads), or read from Corpus Renovatum's output when it has already converted them.
- **A FaceGen NIF** holds the head plus every head part the record names (mouth, eyes, brows, hairline, hair).
  The head's FacegenDetail slot points at `textures\actors\character\facegendata\facetint\<plugin>\<formid>.dds`.
  The game uses these files as they are, so each head part in the NIF must match the record, or the face goes dark
  or wrong. houseCARL's `housecarl_check` catches such mismatches.
- **Face overhauls in the current profile ("Project Testing"):** Modpocalypse NPCs v4 and its add-ons (about 6,000
  heads, plus 4,400 for OBIS and 1,400 for Beyond Reach), and the 10,000 heads in Corpus Renovatum's output. Women/Men of
  Skyrim Refined and Ordinary People aren't in this profile. SkQE's databases are stale (rebuild before counting
  anything for real).
- **Reusable code in `../Corpus Renovatum`:** `gamefiles.GameFiles` (MO2 virtual file system, plugins, BSAs),
  `heads.Topology` / `VanillaFit` / `closest_on_mesh` (layout matching, vanilla → HPH, moving head parts with the
  skin), `npcs` (reading winning NPC records, writing override plugins), `trifile`, `i18n` (gettext) and the bundled
  PyNifly.

## How it works

```
 survey ──► corpus ──► model ──► generate ──► bake ──► check
```

1. **survey:** list the target NPCs: each NPC record whose winning FaceGen head is not from an overhaul you trust,
   with its race, sex, age (voice type, child race) and where its current head comes from. Reuses the coverage
   logic from 2026-11-22 (then SkQE's `facegen` + `winning_forms`; the NPC records are now read from the plugins,
   `integrum/records.py`).
2. **corpus:** gather the realistic heads to learn from, from mods you name in `corpus.toml` (allow-list, not
   everything). Each head is read from FaceGen, converted onto HPH+ when needed, aligned with a rigid fit (no scaling),
   and stored as one row of vertex positions, grouped by layout × race × sex × age. Heads with sculpts that are
   broken or extreme are dropped (outlier distance in the model, checked twice).
3. **model:** per group, a PCA model: the mean face, the main ways faces differ (components) and how much each
   varies. Races with few heads borrow from related races (for example Breton ↔ Imperial ↔ Nord, the three elf races,
   Redguard alone if it has enough). Beast races and children get their own groups or are skipped until there are
   enough heads.
4. **generate:** for each target NPC:
   - project the donor head (converted onto HPH+) into the model of its group: its **identity** is its position in
     face space;
   - pull extreme positions back inside the realistic range (a limit on Mahalanobis distance), so a sculpt made with
     vanilla sliders loses its "potato" extremes and keeps what makes it unique;
   - add **detail** from the small components the vanilla sliders can't reach, drawn with a seed from the NPC's
     FormID;
   - turn the result back into vertex positions.
   A setting controls how far the face may move from its donor (`identity_weight`).
5. **bake:** write the FaceGen NIF: a copy of the NPC's current head (same head parts, same order, same textures)
   with only the head's vertices replaced, and brows, hairline, eyes and mouth moved with the skin under them
   (`VanillaFit.conform`). Normals and tangents are recalculated. The tint DDS is copied unchanged until milestone 3.
6. **check:** compare every output with its record (head parts, race, plugin), run `housecarl_check` on
   `Corpus Integrum Output`, render contact sheets (donor | new) for review, and write a report.

### Later milestones

- **Tint (milestone 3):** a new FaceTint DDS made from the race's tint masks, with complexion, age and makeup
  learned from the corpus tints, kept in line with the record's skin colour (QNAM) so the neck doesn't show a seam.
- **Head parts (milestone 4):** pick hair, brows and eye colour from the race and the donor (for example a grey-haired
  NPC stays grey), which means a patch plugin that overrides PNAM/HCLF. That brings in the usual override rules:
  one plugin per plugin that owns a record, masters in order (as `npcs.write_plugin` already does), and EasyNPC or
  sort-order compatibility.

## Milestone 1 results (2026-12-07)

`corpus` read all 2,924 Modpocalypse NPCs v4 heads (HPH+ conversions), none skipped, into 23 race × sex groups.
`model` fitted 15 groups with at least 40 heads (outputs in `work/models/`: `<group>.npz`, `<group>_components.png`,
`report.json`). Each leaves 9–15% of an unseen head's shape unexplained (Elder men: 27%, from only 45 heads).

| Too few heads for a model of their own (under 40) | Heads |
|---|--:|
| Wood Elf women / men | 22 / 38 |
| Orc women | 30 |
| Elder women | 19 |
| DA13 Afflicted women, Dremora men, Snow Elf men, Fox | 36, 24, 7, 1 |

**The corpus is made from sliders, not sculpts.** In every group about 44 components carry the variation (Nord
women: 18 for 98%, 42 for 99.9%), and beyond that there is essentially nothing. Hand-sculpted faces would leave a long
tail. So Modpocalypse's faces are combinations of the game's face sliders and morph presets. The model learns
realistic **proportions** per race and sex and keeps faces away from slider extremes, but it can't add **sculpted
detail** that this corpus doesn't have: on Nord women a new face differs from its donor by 0.2–0.4 game units
(`work/models/NordRace_F_donor_vs_new.png`). For detail beyond sliders, the corpus needs hand-sculpted HPH or HPH+
heads; check a candidate mod with the same spectrum test before adding it.

## Vanilla pairs and a sculpted corpus (2026-12-07)

**Vanilla capture (`vanilla` step).** Bethesda's own FaceGen heads for every base-game and DLC NPC are in
`Skyrim - Meshes0.bsa` (3,158 heads). The step converts them onto HPH+ in memory with `Corpus Renovatum`'s vanilla fit,
groups them like the corpus, and pairs each corpus head with the same NPC's vanilla head (`work/vanilla/`,
`work/pairs/`). 3,009 heads converted; 104 skipped as beast or custom heads, 44 children, 1 with no record.
- Checked against Corpus Renovatum's output's own vanilla conversions: men match to 0.000008 units. For women the tool used
  the winning `femalehead.nif` (GT - Softbody's copy, in model space), while Bethesda's copy keeps its vertices in
  head-bone space and the tool's female path assumes model space. Corpus Integrum brings Bethesda's head into HPH+'s
  frame for both sexes (the men's code), so the result doesn't depend on load order. 47 of 5,939 points at the lip and
  eye seams then attach to a neighbouring triangle (tie-breaks), differing by up to 0.08 units.
- **Worth reporting upstream:** `Corpus Renovatum --vanilla` gives wrong female heads when the winning vanilla
  `femalehead.nif` is Bethesda's own (head-bone space). It works here only because GT - Softbody's copy wins.

**Visions NPCs Recasted (Nexus 109529) as a second corpus.** A Recast face pack (Recast, Nexus 186025): 97 clone NPCs
in `CS_Visions_N1.esp`, mapped onto vanilla NPCs by Recast patches. Read from an extract in `work/src_visions`
(not installed) and converted with `heads.HPHPlus`, measured from the stock HPH head. (Corpus Renovatum's output measured
Modpocalypse heads from BodySlide's built copy of the HPH head, which moves 22 points by up to 0.0135 units.) The
Recast download itself holds only the SKSE plugin and its settings. 97 pairs with vanilla heads.
- **Visions is sculpted.** A model trained only on Modpocalypse leaves 0.056–0.10 units of a Visions head
  unexplained, against 0.001–0.004 for Modpocalypse heads it hasn't seen. About 0.028 of that is one shape Visions
  shares (its head parts, around the eyes and brows); about 0.055 per head is individual sculpting. 51 Visions Nord
  women need 41 of 50 possible components for 99.9%.
- **Outliers are now judged per mod.** Against the whole group, most Visions heads looked like outliers and were
  dropped (all 9 Breton women). Each mod's heads are now judged among themselves. With Visions kept, the Nord women
  model has 28 components, up from 23.
- Visions only covers 97 NPCs, mostly named women, so its detail reaches the women's models (Nord, Imperial, Breton,
  Dark Elf, High Elf, Redguard) and not the men's.

## What predicts an overhaul face (`mapping` step, 2026-12-07)

`integrum/mapping.py` learns, from the pairs, a conditional face model: an overhaul-style face predicted from what is
known about an NPC, plus a residual model for what the authors chose freely, drawn per NPC with its seed. On NPCs held
out of training (5 folds, an NPC's heads always in one fold) it compares three inputs (record weight; the vanilla
face; both) with the vanilla face as it is, the vanilla face plus the average change, and the average overhaul face.

| Group | Pairs | Best input | Error | Average face | Vanilla as is |
|---|--:|---|--:|--:|--:|
| Nord women | 315 | weight | 0.094 | 0.095 | 0.221 |
| Nord men | 690 | weight | 0.084 | 0.101 | 0.182 |
| Breton women / men | 189 / 250 | weight | 0.089 / 0.094 | 0.093 / 0.112 | 0.244 / 0.233 |
| Dark Elf women / men | 182 / 274 | weight | 0.085 / 0.102 | 0.085 / 0.117 | 0.281 / 0.280 |
| High Elf women / men | 120 / 131 | weight | 0.088 / 0.104 | 0.091 / 0.116 | 0.277 / 0.271 |
| Imperial women / men | 127 / 191 | weight | 0.099 / 0.081 | 0.100 / 0.098 | 0.235 / 0.196 |
| Redguard women / men | 61 / 133 | weight | 0.085 / 0.078 | 0.086 / 0.101 | 0.218 / 0.180 |
| Orc men | 70 | weight | 0.116 | 0.138 | 0.396 |
| Elder men | 45 | vanilla + weight | 0.036 | 0.107 | 0.150 |
| DA13 Afflicted men | 56 | vanilla + weight | 0.007 | 0.032 | 0.099 |

(Errors are mean vertex distances in game units. Groups with fewer than 40 pairs have no mapping yet.)

- **The overhauls replaced faces rather than refining them.** Apart from weight, the vanilla face hardly predicts the
  overhaul face: per component, held-out R² is negative for nearly every overhaul component. The exceptions are
  elders and the DA13 Afflicted, which Modpocalypse kept close to Bethesda's.
- **Weight is the one strong link** (NPC_ NAM7: correlation 0.81–0.95 with one overhaul component per group). It
  reshapes the neck and jaw, so a generated face must take its weight from the record or the neck won't meet the
  body. It helps the men's groups much more than the women's.
- **So for generating:** a new face = the overhaul style's prediction from the record (weight, mod style, vampire race)
  + seeded detail from the residual model. Keeping a donor's identity is then a choice (named NPCs, elders), not
  something the overhauls teach. Open question 2 stays open.
- **Vampire races.** The generic encounter vampires use vampire races (NordRaceVampire...) and Bethesda sculpted them
  gaunt; Serana, Valerica and Harkon are NordRace on the record. In vanilla the vampire-race average differs from the
  rest by 0.04–0.09 units. As a mapping input (`vampire_race`) it made predictions slightly worse, on vampire-race
  NPCs too (Nord women 0.097 → 0.100, Breton women 0.108 → 0.112): Modpocalypse gives them ordinary faces, and the
  smaller gap seen in its averages (0.02–0.04) is noise from 7–25 heads. So the mapping doesn't use it. To keep the
  feral look, generation can add Bethesda's own vampire offset (vanilla vampire-race average minus the rest of the
  group) as an option for vampire-race NPCs; that is a choice, not something the overhauls teach.

## Pilot run (milestone 2, 2026-12-07)

20 NPCs from **Convenient Carriages** (10 women, 10 men; Nord, Imperial, Breton, Dark Elf and High Elf), geometry only,
`--style blend`, detail 1.0. Survey, generate, bake and check ran end to end: 20 heads baked into
`work/Corpus Integrum Output`, the check found no problems (same shapes in the same order, same vertex and triangle counts, the
head is exactly the generated face). Head parts follow the new head: eyes, mouth and teeth move rigidly, brows, hairlines,
hair and beards conform; parts moved 0.05–1.25 units. Sheets: `work/check/sheet_1..4.png`.

What the survey learned on the way:
- **Templates:** an NPC with a template (TPLT) only takes its face from it with the *Use Traits* flag (ACBS template
  flags 0x0001). Excluding every NPC with a template dropped 2,063 heads that have faces of their own.
- **ParallaxGen:** PG_Output copies 2,612 of these heads for its shader patching, always straight over
  Corpus Renovatum's output's copy. Generated output like that is now seen through (found by `ParallaxGen_Diff.json` or
  `PGPatcher.esp` at a mod's root): the survey takes Corpus Renovatum's output's head beneath it as the source and says that
  ParallaxGen must be run again after the new heads are installed.
- After both fixes: 3,600 vanilla-layout heads qualify (BSHeartland 845, Folkstead 260, Jehanna 210, ...); 793 wait for a
  mapping of their race and sex (beast races, Orcs and other small groups), 141 are vampire races.

How varied the faces are: within a group, the generated faces differ from each other about as much as corpus faces do
(average distance between two heads: Nord men 0.17 vs 0.21 in the corpus, Nord women 0.22 vs 0.16). Five of the six Nord
men share weight 50, so only the seeded detail separates them; that is the case to judge in game.

Still to do for milestone 2: install, look in game (no dark faces, expressions), `housecarl_check` on the output.

First look in game (2026-12-11, installed, ParallaxGen re-run, so PG_Output now copies the Corpus Integrum heads exactly):
- The faces load and look right.
- A bald woman ("Ingritha Jurdotter [Drivers Guild Guard]") is not a Corpus Integrum head: she is a Convenient Carriages
  levelled guard (`CC_CartGuardColdLvl`) whose face comes from the vanilla Nord bandit women, which Modpocalypse v4 gives
  the `HairBald` head part.
- Vanilla hair and beards don't sit well on the HPH+ head. Measured per part (share of vertices inside the skin, median
  gap), Corpus Integrum keeps exactly the fit Corpus Renovatum's vanilla-to-HPH+ conversion gave (Rorikstead driver: hair 6.6% →
  6.7%, long beard 10.7% → 10.9%), so the misfit is inherited, not added. HPH ships refitted duplicates of 153 vanilla
  beards, brows and scars (`00KLH_<vanilla editor ID>` in High Poly Head.esm, meshes under `KL\High Poly Head`), but none
  of scalp hair. Using them means changing the NPCs' head parts, which is milestone 4 (head parts + patch plugin).
- The most visible part of it, shaved heads, stubble and short beards, is z-fighting: vanilla's low-poly decals keep
  their vertices just above the skin, but on the rounder HPH+ head their flat triangles cut into it (sampled inside
  each triangle, 7-54% of their surface lay under the skin on Corpus Renovatum's heads). The bake now lifts each skin-tight
  part (at least 30% of its vertices within 0.3 of the skin: hairlines, stubble, short beards, brows; scalp hair and
  long beards have at most 24%) just enough that its triangles clear the skin by 0.01, no vertex more than 0.15. After
  the rebake (2026-12-11): 0-2.5% under the skin. Vertex and triangle layouts are unchanged, so head-part morphs still
  apply. Long beards and scalp hair are not changed.

## An old vanilla-head mod as the pattern: Bijin on HPH+ (2026-12-11)

The test: take an old but still popular face mod built on the vanilla head and rebuild every woman in the game to its
pattern, on High Poly Head+. Modpocalypse is off for it.

- Corpus: Bijin NPCs SE 1.2.1, Bijin Warmaidens SE 3.1.3 and Bijin Wives SE 1.1.2, read from their downloads
  extracted into `work\src_bijin` (`kind = "folder"` in `corpus_bijin.toml`), only the main faces (`01 Characters`).
  Nothing is installed: Bijin's 2016-19 NPC records would override every later change to those NPCs. Every Bijin
  FaceGen head is on the vanilla female layout (996 vertices, `996-a008531f`) even though each NPC ships her own
  femalehead.nif, so the vanilla fit carries them onto HPH+ like the game's own heads. 46 heads, all paired with their
  vanilla originals: Nord 23, Imperial 7, Breton 5, Dunmer 5, Orc 2, Redguard 2, Altmer 1, Bosmer 1.
- 46 faces over eight races are far too few for a mapping per race (40 pairs each), so one pooled mapping covers every
  woman on the human head (`[[pool]]`, race as a category).
- New input, `delta`: the change Bijin makes to a vanilla face, added to each NPC's own face. Held out, it is off by
  0.156 units (vanilla as it is 0.199, average face 0.216). `weight` (a Bijin average per race plus random detail)
  scores 0.154, but would make every woman a variation on 46 faces, so the pool may only use `delta` inputs.
- Detail: the residual is drawn at 0.5. At 1 the drawn detail carries the 46 faces' individual quirks and makes faces
  lumpy and older (`work_bijin/detail_scales.png`).
- The women Bijin itself covers keep their own Bijin face, carried onto HPH+ (`--remake-corpus-npcs` to remake them).
- Steps: `corpus`, `vanilla`, `mapping` with `--work work_bijin --corpus corpus_bijin.toml`, then `survey --sex F`,
  `generate --detail 0.5`, `bake`, `check` with `--work work_bijin`.
- Load order: FYE Unique Voices.esp mastered Modpocalypse (its three NPC records were Modpocalypse copies with a new
  voice); with the user's approval they were re-copied from AI Overhaul.esp (Ysolda, Camilla) and
  BecomeKingofSkyrimTNG.esp (Elisif) with the voice types set again (backup in
  `E:\Code\UniqueVoices\backup-20261211-before-bijin`). "Modpocalypse NPCs v4 Resources" has no plugin and no faces
  but is the load order's only loose copy of High Poly Head's male, Khajiit and Argonian heads and KS Hairdo's, so it
  has to stay on; Corpus Renovatum's men's side stops without it.
- Who gets a face: 2,511 of the 2,559 women whose head Corpus Renovatum carried from the vanilla head to HPH+. The pool
  also covers races on the human head that Bijin has no face for (Midwood Isle's Sun Elves, Snow Elves: the average
  Bijin change) and races that copy a living race (`[pool.same_as]`: doppelgangers, spirits, Astrid). With a delta
  mapping, vampire-race women are targets too (they keep their own gaunt face). Left out: the Afflicted, daedra,
  undead and mannequins (48 heads). Only 2 of Bijin's own women were targets (Ugor, the Falkreath housecarl); they keep
  their Bijin face.
- The big gap: 983 women's heads, most of the named women Bijin covers among them, are never converted to HPH+.
  With Modpocalypse off their winning FaceGen comes from "Vanilla hair remake SMP NPCs", whose hair has its own SMP
  config in the head file, and Corpus Renovatum leaves heads with another physics config on the vanilla head. Covering
  them means Corpus Renovatum converting a head while keeping its hair's config (no HP_Head face physics on those).
- Results: every head baked; mean change 0.12-0.18 units per vertex (`work_bijin/before_after.png`). The skin
  clearance lift reaches its 0.15 cap on most women's hairlines, but Corpus Renovatum's heads already have hairlines below
  the skin (a median 21% of each hairline in a sample of 73 parts); after the bake it is 3.6%.

## Milestones

| # | What | Done when |
|---|---|---|
| 0 | Skeleton, scope (this) | CLI and tests run |
| 1 | survey + corpus + model | **done** (all groups with 40+ heads) |
| 2 | **Pilot:** 20 NPCs from one mod with no overhaul, geometry only | **baked and checked offline** (Convenient Carriages); still: contact sheet reviewed by you, in game with no dark faces, `housecarl_check` clean |
| 3 | Tint | no neck seam on the pilot NPCs, complexions vary by age |
| 4 | Hair, brows and eyes + patch plugin | pilot passes again with the plugin enabled |
| 5 | Every playable race and sex, batch run over all targets, incremental rebuilds | full run finishes; report lists every NPC skipped and why |
| 6 | Beast races, children, elders | their own models, or a clear "skipped" list |

## Risks and decisions

- **Dark faces:** come from a NIF that doesn't match its record. Until milestone 4 we never change head parts, only
  vertex positions, which keeps this risk low.
- **Too few heads in a group:** PCA with fewer heads than about 3× its components is unreliable. Fall back to related
  races, and report the group's size.
- **Shared look:** if most of the corpus comes from one author, the model learns that author's face. The report gives
  how much of each group's model comes from each mod, and `corpus.toml` can limit a mod's share.
- **Expressions:** vertices that move but keep the HPH+ layout still work with HPH+'s expression TRIs, because those
  are offsets per vertex. Large shape changes around the mouth and eyes can make expressions look wrong, so the pilot
  checks a few expressions in game.
- **Permissions:** the model is derived from other authors' faces (Modpocalypse, Visions). Using it in your own game is fine; publishing the
  output, or the model, needs those authors' permission. The tool writes the corpus list into its report so that's
  easy to check.
- **M.O.R.W.H.A's licence:** only its Public API files (`MORWHA_PublicAPI.h`, `MORWHA.psc`) are MIT. Everything
  else is source-available under the author's licence: personal use only, and no copying or extracting its algorithms
  for another tool (sections 2–3). Corpus Integrum takes only the general idea (a donor face plus learned variation) and
  is written independently from published face-modelling methods (PCA / 3D morphable models). **Don't read
  M.O.R.W.H.A's C++ or `morwha_core` while working on this tool**, so nothing of it can end up here. If the runtime
  route is ever wanted, build it as an add-on that calls the Public API and needs the official release.
- **Performance:** 1,562 + 1,299 heads at a few seconds each is fine as a batch. Incremental rebuilds (only NPCs whose
  donor, corpus or settings changed) copy the approach of `Corpus Renovatum/incremental.py`.

## Open questions for you

1. ~~Which mods count as "realistic" for the corpus?~~ Modpocalypse NPCs v4 only (decided 2026-12-07).
2. Should named NPCs keep more of their donor (higher `identity_weight`) than generic NPCs?
3. ~~Pilot mod~~ Convenient Carriages (2026-12-07).

## COtR faces as a corpus: the Skyrim Refined series (2026-12-12)

- **Source.** Women, Men and True Sons of Skyrim Refined, plus People of Skyrim Refined, from MO2's downloads, extracted
  to `work\src_refined` (meshes and plugins only). All are made on the COtR head (3,127 vertices) that Redguarddiaspora
  Resources ships as `cotr\head\FemaleHead.tri` / `MaleHead.tri`.
- **Fit.** `integrum/cotr.py`: the COtR base head is brought into HPH+'s frame through the two heads' skin-to-head-bone
  transforms (the same for women; different for men, as for vanilla male heads). Each HPH+ vertex then follows the
  closest point on it, and the NPC's sculpt (FaceGen head minus that base) is carried across, as for vanilla heads.
  The female base lies within 0.08 units of HPH+ (median; 95th percentile 0.28).
- **Corpus.** 195 women (Nord 84, Imperial 27, Breton 16, Elder 15, Redguard 15, Dunmer 13, Orc 10, Altmer 9,
  Bosmer 6) and about 830 men. People of Skyrim Refined added nobody: the three newer mods cover all of its NPCs.
- **Mapping.** 191 women paired with their vanilla faces (Bijin: 46). The pooled women's mapping picks `delta`, off by
  0.366 units on unseen NPCs, against 0.553 for the vanilla face as it is and 0.415 for vanilla plus the average
  change. The average face alone does better still (0.349): Refined redesigns each face far more than Bijin does
  (vanilla as it is: 0.553 against Bijin's 0.199), so an NPC's vanilla face says little about her Refined one.
  Men: 732 pairs, `delta+weight` 0.314 (vanilla 0.417).
- **Not done yet.** No faces were generated or baked from it.

