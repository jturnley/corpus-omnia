# Corpus Renovatum: UBE as a destination head (scope)

Written 2026-12-21. Phases 1 and 2 are built (unreleased); the rest isn't yet. This is the design for letting women's heads go to **UBE 2.0**'s head
instead of High Poly Head+, in the same run and with the same rules. The Erin race is out of scope: Reno only recognizes its
head and leaves it alone.

## What was measured

Everything below was measured read-only on the test load order (profile "Project Testing").

| | HPH+ | UBE 2.0 |
|---|---|---|
| Head mesh | `meshes\HPHP\head\femalehead.nif`, 5,939 verts | `meshes\!UBE\Head\FemaleHead_tangent.nif`, 11,498 verts |
| Distance from HPH's surface (median / 95th percentile) | fitted to it | 0.084 / 0.409 units overall; eyes 0.09 / 0.31, lips 0.08 / 0.18, nose 0.14 / 0.26, throat 0.19 / 0.52 |
| UVs compared with HPH's at the same surface point | the same (median 0.0001) | **different layout** (median 0.08, 95th percentile 0.79 in UV units) |
| Skinning | Head, Spine2 | Head, Spine2, **both clavicles** (the neck runs down into the shoulders) |
| Neck edge compared with 3BA's body neck | median 0.48 units | median 1.8, max 5.7 units: **made for UBE's body, not 3BA's** |
| SMP physics | [Predator]'s HPH reference + `HP_Head.xml` | **[Predator] ships UBE's own**: `meshes\!UBE\Head\FemaleHead_tangent.nif` with the lip, cheek, nose and throat bones authored, and `UBE_Head_SMP\UBE_Head_SMP.xml` naming `00UBE_FemaleHead` |
| Expressions | HPH+'s TRI (45 morphs) + morphs.ini | UBE's `FemaleHead.tri` (49), `FemaleHeadCharGen.tri` (35), [Predator]'s `PPA_UBE` MuFacialExpressionExtended morphs |
| Head part flags | female | **neither sex** (UBE's head parts set only "playable") |

UBE comes as its own races (`00UBE_NordRace` and the rest: Breton, Imperial, Nord, Redguard, Dark Elf, High Elf,
Wood Elf, Orc, each with a vampire race, plus two custom races). There are none for Khajiit, Argonians or
elders. UBE's skin (`00UBE_SkinNaked`) and its body, hands and feet addons list only UBE's races, and so do the UBE
variants of armour mods. The races carry Race Compatibility's keyword, so with Race Compatibility SKSE (installed) the
game treats `00UBE_NordRace` as Nord in race checks.

**Not ready on this setup:** UBE's body hasn't been built in BodySlide. `!UBE\Body\femalebody_tangent_1.nif` isn't in
the load order, so any UBE-race NPC, Psyna included, has no body. Build the "UBE SE 2.0 Release Body/Hands/Feet" sets
first.

## What this means

1. **The face itself converts easily.** UBE lies as close to HPH as HPH+ does where it matters, so an NPC's sculpt
   carries over the way HPH+ already takes it (`heads.HPHPlus`: each destination vertex follows the closest point on
   HPH). The NPC's own eyes, brows, lashes and hair still sit right, because the eye sockets and lips are within about
   0.1 units of HPH's. Vanilla heads go through the HPH fit the way `VanillaFit` does for HPH+.
2. **A UBE head needs a UBE body.** Its neck is cut to meet UBE's body, which is 1.8 to 5.7 units off 3BA's neck. A
   UBE head on a 3BA body shows a gap, and the game only puts the UBE body on UBE races. So an NPC whose head goes to
   UBE has to **move to the matching UBE race** (`NordRace` → `00UBE_NordRace`, `NordRaceVampire` →
   `00UBE_NordRaceVampire`, and so on). That is how UBE's own follower conversions work, and Race Compatibility
   keeps race-checked dialogue and quests working. The NPC's clothes then come from the UBE armour variants you have
   installed. Anything without a UBE variant falls back as the game decides, so whether that looks right depends on
   the armour mods.
3. **The FaceGen tint has to be moved to UBE's UVs.** Each NPC's tint
   (`textures\actors\character\facegendata\facetint\<plugin>\<id>.dds`: makeup, brows, lip colour, war paint) is
   painted for HPH's and vanilla's UV layout. HPH+ keeps that layout, so Reno never had to touch tints. UBE's layout is
   different, so each converted NPC's tint has to be redrawn on UBE's layout. For each UBE texel, take the HPH surface
   point under it and look up the colour at that point's HPH UV. Integrum's `integrum/tints.py` already reads, finds
   and writes these tints (`own_tint`, `read_image`, `dds_bytes`).
4. **The physics come from [Predator], not from a fit.** The UBE head mesh [Predator] ships has the same vertex order
   as every UBE FaceGen head, so its weights copy across vertex for vertex, with its helper nodes and a pointer to
   `UBE_Head_SMP.xml`. That is the same approach the HPH heads get from [Predator]'s HPH reference. It also replaces
   what the unreleased change on this branch does for UBE heads now (a closest-point fit to HPH's weights pointing at
   `HP_Head.xml`). [Predator]'s authored weights are better, and that change should switch to them in phase 1.

## Design

### Option and scope

- A new destination choice for women's heads: **High Poly Head+** (today's behaviour, the default) or **UBE 2.0**.
  It is `--target hphp|ube` on the command line and a choice on the Corpus Renovatum page. It applies to `hphp` and
  `both`; `smp` doesn't convert heads.
- It needs UBE 2.0 and its built body, and with physics on, [Predator]'s UBE files. The run stops early with a
  clear message when any of them is missing, the way it does for HPH+ and [Predator] today.
- **Which heads:** female NPCs on HPH heads or (with `--vanilla`) the game's own head, whose race has a UBE race.
  Children, Khajiit, Argonians, elders, other layouts (COtR and the rest) and NPCs already on UBE are left alone, and
  the report gives each one its reason. A head part group (heads sharing files) still converts all together or not
  at all.
- Men are left out, by decision (2026-12-23); they stay on High Poly Head+. UBE 2.0 has no male shape of its own: its
  male head part (`00UBE_MaleHead`) uses the female head's mesh, its male body is built from the female body's, and its
  Nord race gives men the female skeleton and animations.

### Per head (the FaceGen NIF)

- Replace the HPH or vanilla head shape with UBE's head carrying the sculpt. This is a new `heads.Destination`
  (UBE): the same closest-point transfer as `HPHPlus` (sculpt and normals), but with the destination's own UVs and
  textures, and its weights taken from [Predator]'s UBE head when SMP is on. `HPHPlus` becomes one case of it.
- Name the shape `00UBE_FemaleHead`, the name UBE's head part and `UBE_Head_SMP.xml` both use.
- Add UBE's mouth (`00UBE_FemaleMouth`) in place of the NPC's mouth shape, moved with the skin under it (the existing
  `conform` handling). Keep the NPC's eyes, brows, lashes, hair and scars.
- Point the skin slots at UBE's head textures (`textures\!UBE\Head\FemaleHead_d/_n/_sk.dds`), or the NPC's own UBE
  texture set where it has one. The tint slot points at the redrawn tint.
- With SMP: [Predator]'s UBE weights and nodes, and `UBE_Head_SMP.xml` (hair configs merged into it the way they are
  merged into `HP_Head.xml` now, under a `UBE` folder of their own).

### Per NPC (an override plugin, like `--vanilla`'s)

`write_npc_plugins` already writes ESL override plugins that change a converted NPC's head parts. For UBE each one
also:

- sets the race (RNAM) to the matching UBE race;
- swaps the face part for `00UBE_FemaleHead` and the mouth for `00UBE_FemaleMouth`;
- leaves the skin (WNAM) unset or at the race's, so the NPC wears UBE's skin;
- keeps the NPC's own tint layers, skin tone (QNAM), height and weight. The tint layers only matter where the game
  makes a tint itself; FaceGen NPCs use their baked one.

HPH NPCs need a plugin too. With HPH+, Reno writes HPH+'s mesh at the HPH head part's own paths, so no record
changes. That can't work for UBE, because those head parts are shared with the player and every other NPC on the
same race and body. So the UBE destination never touches head part files. It changes the NPC records instead, which
also means a group of heads sharing a head part doesn't have to convert together.

### Per tint (a new step in the same run)

- For each converted NPC, read its winning tint (Integrum's `own_tint` rules). Redraw it on UBE's UV layout
  through the per-vertex correspondence (rasterize UBE's UV triangles and interpolate the HPH UV at each texel), and
  write it at the same path in the output.
- An NPC with no tint gets none. Vampires keep theirs, redrawn the same way.

### Incremental and report

- The destination goes into the run's settings fingerprint, so changing it redoes every head.
- The report gets a `target` column, and new skip reasons: "no UBE race for <race>", "UBE body not built", and
  "already a UBE head".

## Phases

Since phase 3 the UBE heads are a step of their own (`corpus-omnia-cli ube heads`, `ube/ubeheads.py`): it runs the
women's head conversion with UBE as the destination (`corpus_renovatum.main(target="ube")`, not an option of `hphp` or
`both`) into its own mod, *Corpus Renovatum UBE Heads*, which no women's run reads back as a source.

1. **UBE heads that already exist (small). Built 2026-12-21.** Psyna and any UBE follower get physics from [Predator]'s own UBE head
   and `UBE_Head_SMP.xml` instead of the fitted HPH weights. This replaces the branch's current fit for UBE and keeps
   its "no sex flag" fix for other layouts.
2. **The destination core. Built 2026-12-21** (`heads.UBEHead`; then `--target ube`, now the `ube heads` step). `heads.Destination`, UBE head building, mouth swap and textures, tested on a handful of
   NPCs with `--only`. The output NIFs are checked in NifSkope or Outfit Studio, not yet in game.
3. **Race and head part plugins. Built 2026-12-21** (`ube/ubenpcs.py`). Decided: races change, and every
   eligible woman moves (no choice by mod). Each converted NPC gets an override, one ESL plugin per plugin that owns
   the winning record ("UBE NPCs - <plugin>.esp"): race set to its `00UBE_` twin (found by editor ID), face and mouth
   head parts replaced by `00UBE_FemaleHead` and `00UBE_FemaleMouth`, and its own skin (WNAM) taken out so it wears
   the UBE race's. A head whose NPC can't move (no UBE twin race, not female, template looks, no record) isn't
   converted. Checked offline on the test load order (Aela: AI Overhaul.esp's record onto `00UBE_NordRace`); not
   yet in game.
4. **Tints. Built 2026-12-21** (`ube/ubetints.py`). Measured first: the game's head and HPH share one tint
   layout (median 0.0009 of the UV square apart where their surfaces meet), so one map serves HPH and vanilla NPCs.
   UBE's layout is its own, and about 260 of its triangles cross a seam of HPH's, so the map is made pixel by pixel,
   not per triangle: each pixel of UBE's layout is a point on UBE's surface (rasterized with Integrum's
   `render.rasterize`), the nearest point on HPH's surface gives its UV in the old layout, and the NPC's tint is
   sampled there. Pixels outside UBE's islands take the nearest island pixel, so mips don't bleed. The map is made
   once per size (about 2 s at 512); each tint is then a lookup and a DXT1 encode, about 0.3 s. Written over the
   NPC's tint path in the UBE heads' mod, from the winning copy (leaving out Integrum's output). Checked offline on 40
   NPCs (makeup, tattoos, war paint, handprints land on UBE's face); not yet in game.
5. **In-game check** with DevBench on a few NPCs: neck seam, eyes, expressions, physics, armour. Also lashes: every
   UBE race but the vampires has 00UBE_HumanFemaleLashes as a default part, which converted heads don't contain; check
   that this doesn't darken the face, or bake UBE's lashes in as the mouth is.
6. **Skin steps.** The Neck seams and Skin brightness steps learn UBE's head and body textures.

## Decisions to make before building

- **Changing NPCs' races (recommended: yes, it's needed).** Without it the head can't meet the body. The cost is
  that mods which check race without Race Compatibility, or check for a specific race form, may treat those NPCs
  differently.
- **Which NPCs:** every eligible woman, or only some (by mod, or a list)? A full switch also changes every woman's
  clothing to UBE variants. Choosing by mod keeps that under control.
- **Tints:** redraw them (recommended) or drop them for UBE's generic face. Dropping them loses every NPC's makeup and
  war paint.
