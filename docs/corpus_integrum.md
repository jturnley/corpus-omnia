# Corpus Integrum - NPC Style Unifier

Part of **[Corpus Omnia - Universal NPC Overhaul Tool](../README.md)**, beside **[Corpus Renovatum - NPC Remaster Tool](corpus_renovatum.md)**, whose High Poly Head+ conversions and code it builds on: the **Corpus Integrum** tab of the Corpus Omnia app. It was called Face Synth until it was renamed.

> **PERSONAL USE ONLY.** The faces Corpus Integrum generates, and its corpus, models and mappings, are for use in your own game only. They are derived from other authors' face mods, and no licence to distribute them is granted or implied. See "Permissions" below.

Gives NPCs who have no face from an overhaul a realistic **High Poly Head** face that is still recognisably them.
It learns how real faces differ from the realistic face mods in your own load order, keeps each NPC's own identity
and bakes normal FaceGen files into one new MO2 mod. Nothing runs while you play.

**Status: milestone 2 (pilot).** Every step works: corpus heads from MO2 mods (through their High Poly Head+
conversions) and from Recast face packs, the game's own faces paired with them, one face model per race and sex, a
mapping that redraws each NPC's own face in the corpus's style, and the survey, generate, bake and check steps. The 20-NPC pilot is baked and
checked offline; it hasn't been tried in game yet. The design, milestones and open questions are in [corpus_integrum_scope.md](corpus_integrum_scope.md).

## In the app

In Corpus Omnia, choose your game under **Corpus Omnia, Settings** (Mod Organizer 2, Vortex or no mod manager), then
open the **Corpus Integrum** tab:

1. **Setup:** choose the corpus list, the face mods to learn from. **Choose mods…** lists your installed mods with a
   search box and how many faces each gives the corpus (the heads Corpus Renovatum converted from it): search, for
   example, `nithi`, tick the results and save, and it writes the list (`corpus.toml` in the work folder, or the list
   you chose). Each mod has two ticks, **Women** and **Men**: women and men can learn from different mods (men of one
   style, women of another), and a sex with no mod ticked keeps the faces it has. A mod ticked for one sex only is
   saved with `sex = "F"` or `sex = "M"`; folder and pack entries take that line by hand. Mods disabled in the profile are listed too, marked as disabled. A list you already have is changed
   only in its plain `[[mod]]` entries: comments, settings, folder and pack entries, pools and related races stay as
   they are. `corpus_integrum.example.toml` explains the list's settings. Then a work folder (one per corpus list; it grows to several gigabytes) and the output mod (`<MO2>\mods\Corpus Integrum Output` with MO2,
   `Documents\Corpus Omnia\Corpus Integrum Output` otherwise). Corpus Renovatum's output folder is filled in from
   the Corpus Renovatum tab (its Women's heads page, or its Output page with Convert to High Poly Head+ off); change it only if its heads are somewhere else.
2. **Steps:** the first run needs every step. Later, run only the steps from the one you changed. Choose how many NPCs
   (20 for a pilot), the style (`blend`, or one face mod's name) and the style strength: how far each NPC's own
   face is redrawn in the corpus's style (1 as the mapping learned it, 0 only the corpus's average change).
3. **Run:** start, and follow the log. The steps stop at the first that fails.

Corpus Integrum reads Corpus Renovatum's output (`Corpus Renovatum Output`, or `HPHP_Tool_Output` from the HPH SMP Head
Tool 2.x; with Vortex, the mod holding its marker file whatever its name), so run Corpus Renovatum first.

**High Poly Head+ and UBE.** Corpus Integrum works with either set of Corpus Renovatum's heads, with nothing to choose:
`Corpus Renovatum UBE Heads` is found by itself (`--ube-heads` names another folder), and each NPC gets the new face on
the head it wears in your game, whichever set wins. Faces are always made on High Poly Head+, so it must stay installed
and enabled for UBE too, and a new face is then carried onto UBE's head. Enable only one set of Corpus Renovatum's heads
at a time, or the last one in your mod list overwrites the other's.

- The corpus, model and mapping are the same for both, so after switching sets run only survey, generate, bake and
  check. With only UBE heads made, the corpus is learned from those.
- An NPC on UBE keeps UBE's skin textures and neck edge, and `--skin` leaves her alone: a skin made for the game's
  layout doesn't fit UBE's. Her face tint is made as for everyone else, then redrawn on UBE's layout.
- NPCs on UBE's races count as their vanilla race (00UBE_NordRace as NordRace), vampires included.
- Include NPCs on the game's own female head (`--vanilla`) in the UBE run: those are the NPCs that get new faces.
- UBE is for women only. Men get new faces on High Poly Head+, while the mod with Corpus Renovatum's men's heads is
  enabled. To have them beside the UBE set, make them into an output folder of their own; once that mod
  is enabled it is found by itself.
- After switching sets, run every NPC: heads of NPCs that `--sex`, `--source` or `--count` leaves out are taken out of
  the output when they were made for the other set.
- Corpus Renovatum leaves Corpus Integrum's output out of what it reads, so it can stay enabled when you run Corpus
  Renovatum again; run Corpus Integrum after it. A UBE result hasn't been checked in game yet.

The corpus list names face mods as MO2 or Vortex names them (Vortex: the folder name in its staging folder). With no
mod manager there are no mod folders to tell them apart, and Corpus Renovatum's report can't say which mod a head
came from. A face mod made on the vanilla head can still be given as a folder of its own (`kind = "folder"` with its
`path`, for example the extracted archive, as in the example list): its heads are carried onto HPH+ directly. Face
mods made on High Poly Head need Mod Organizer 2 or Vortex.

## Steps on the command line

With `corpus-omnia-cli integrum <step> ...` (the command-line program next to `Corpus Omnia.exe`; `corpus-omnia-cli integrum
<step> --help` lists a step's options), or from the source folder. `corpus-omnia-cli integrum all` runs every step in
the order below (or name several, `corpus-omnia-cli integrum model mapping`), giving each step only the options it takes
and stopping at the first that fails, as the window does. Intermediate files go to
`%LOCALAPPDATA%\Corpus Omnia\Corpus Integrum work` (the window's work folder; `--work` for another), and `bake`
writes to `<MO2>\mods\Corpus Integrum Output` with MO2, otherwise `Documents\Corpus Omnia\Corpus Integrum Output`
(`--out` for another). Every step needs `--accept-personal-use`, your acceptance that the output is for personal use
only (see Permissions); the examples below leave it out for short.

`corpus-omnia-cli integrum mods` is the mod picker on the command line, and not a step: it lists your installed mods
with their face counts (`--search TEXT`, `--with-faces`, `[x]` marking the ones in the list) and changes the corpus
list (`--corpus`, default `corpus.toml`): `--add "Mod name"`, `--add-matching nithi` (with `--with-faces`, only mods
with faces), `--remove "Mod name"`, and `--sex F`, `--sex M` or `--sex both` with `--add` or `--add-matching` for the
faces they give (`[F]` and `[M]` mark one-sex mods in the listing). Names match without regard to case. As in the window, only the plain `[[mod]]` entries change;
the rest of the file, comments included, stays as written, and a list that already names those mods isn't rewritten.

```powershell
python -I corpus_integrum.py corpus     # gather the heads to learn from (corpus.toml)
python -I corpus_integrum.py vanilla    # the game's own faces on HPH+, paired with the corpus faces of the same NPCs
python -I corpus_integrum.py model      # one face model per race, sex and age
python -I corpus_integrum.py mapping    # how the corpus redraws a face: its average change and its style
python -I corpus_integrum.py survey     # which NPCs need a face (--source "<mod>" --count 20 for a pilot, --sex F,
                                        # --skip-vampires)
python -I corpus_integrum.py generate   # each NPC's own face redrawn by its mapping (--strength 0.5 for half
                                   # the style; the corpus's own NPCs keep their face)
python -I corpus_integrum.py bake       # FaceGen files into the output mod (see above; --out for another folder; --skin largest
                                   # to follow the skin of the corpus mod with the most heads; --tints own to
                                   # leave the face tints as they are); head parts
                                   # follow the new face, and stubble, short beards, hairlines and brows are lifted
                                   # just clear of the skin so they don't flicker through it
python -I corpus_integrum.py check      # compare each baked NIF with its source, before/after sheets in <work>/check
```

A corpus can also be an old face mod on the vanilla head that isn't installed: extract its download and list it with
`kind = "folder"` (a `[[mod]]` entry with `kind = "folder"` and its `path`). A small corpus gets one pooled mapping over several races (`[[pool]]`);
each race keeps its own average face and change in it. A pool's `inputs` line is no longer used: every mapping now
keeps each NPC's own face.
Face mods on the COtR head (the Skyrim Refined series) work the same way with `kind = "cotr"`, which also names the
COtR head part's TRIs (`base_female`, `base_male`) that their faces were sculpted on (`kind = "cotr"` with `base_female` and `base_male`). With
`one_face_per_npc = true` under `[settings]`, an NPC that an earlier source already gave a face isn't read again.
Give `model` and `mapping` the same `--corpus` file, and keep each corpus in its own `--work` folder.

**How a new face is made.** Corpus Renovatum's High Poly Head+ conversion of each NPC is that NPC's own face on the
new head: the sculpt Bethesda gave it, carried over. The mapping step learns how the corpus's authors redraw faces,
from the NPCs that have both a vanilla face and an overhaul face (the pairs), and `generate` applies that to each
NPC's own face:

- **The average change.** The pairs' average difference between overhaul and vanilla face, for each race (shrunk
  toward the change over every race when the race has few pairs) and for each face mod (`--style`).
- **The style.** Each NPC's own sculpt, its difference from the average vanilla face of its race and sex, is redrawn
  the way the corpus's faces differ from theirs: made bigger or smaller as a whole, so faces vary about as much as the
  corpus's, and turned partly toward the directions the corpus's authors vary faces in (a Gaussian optimal-transport
  map between the vanilla faces' spread and the corpus's, taken 40% of the way). One overall scale changes no NPC's
  likeness to another; the 40% moves the faces toward the corpus's style while every NPC stays recognisable.
- **Only the sculpt.** The smooth shape of that difference is redrawn; its fine surface detail is kept as it is,
  since scaling that up crumples the skin.
- **Only what Bethesda's faces can be.** Bethesda's FaceGen heads all come from one set of morphs, so every vanilla
  head lies in their span. A mod's FaceGen head built on another base mesh can lie far outside it (on a test load
  order about 4% of the NPCs, most from Death Consumes All), and the change learned on Bethesda heads folded its
  surface; each NPC's face is read through that span first, which leaves base-game NPCs exactly as they are.

On a test load order, the NPCs' faces stayed 95-98% as like and unlike each other as their own faces are (the
correlation of the distances between every two NPCs' faces) and varied as much as the corpus's; their distance from the
corpus's style fell to a third to two thirds of what the average change alone leaves. The cost is that a paired NPC's
redrawn face is 0.05 to 0.09 units further from its author's own version than the average change alone puts it, since
no mapping can know how a particular author will reshape a particular face. Before this, the mapping step chose
whichever kind of mapping came closest to the authors' own faces, and on a real corpus that was always the average
face plus a weight adjustment and random detail, so every NPC of a race and sex got nearly the same face.
**Style strength** on the Steps page (`--strength` for `generate`) sets how far the style is applied: 1 as learned, 0
the NPC's own face plus the average change only. Run the mapping step again after updating; `generate` and `bake` then
remake every head.

**Small groups borrow from related races.** Each race and sex (on one head layout) is a group with its own face model
and mapping. A group with fewer heads or pairs than `min_group_size` (under `[settings]`, 40 by default, 10 at least;
`--min-group-size` overrides it) borrows from its `[related]` races, for example
`human = ["NordRace", "ImperialRace", "BretonRace", "RedguardRace"]`. Every race and sex in a set gets a
mapping of its own whenever any related race has pairs on its head, and a model of its own when it has heads in the
corpus:

- `mapping` fits each such race and sex a mapping of its own (`related-<race>-<sex>-<layout>`) over the pairs of
  its related races on its head layout, with the race as an input, so the race keeps its own change as far as its
  pairs show it. A race with no pairs of that sex at all uses the head layout of its vanilla NPCs (from the
  `vanilla` step; else its set's layout with the most pairs) and gets the related races' average change added to its
  own face, then the style; a race with no vanilla heads either (a mod's race) gets only the average change, since
  there is no average face of its own to measure its sculpt from. A race with a mapping of its own
  keeps it, and so does a race a `[[pool]]` names (only the mapping step reads `[[pool]]`).
- `model` takes the ways faces differ from its related races on the same layout (each race measured from its own
  average face) and keeps the group's own average face.
- Lent faces count half: the race's own faces count fully and every other race's at 50%. When that leaves the pool
  counting fewer than `min_group_size`, the lent faces count just enough more to reach it, up to 100%; a race with no
  faces of its own has nothing to favour, so everything counts fully. The reports give the weight used
  (`lender_weight`), and the model step's held-out figures are for the weighted model it saves.
- A race borrows from the first set it is in, and lends to every set it is in. When that set has fewer than
  `min_group_size` faces on the race's head layout (for example four elf races with a few women each), every race in
  any set lends instead, still on the same head layout, so only races sharing the head; the reports say so
  (`widened`). If even that is too few, the race gets nothing yet. The reports (`models\report.json`,
  `mappings\report.json`) say which groups borrowed and from which races; each run works the borrowing out afresh,
  so taking a race out of `[related]` takes its borrowed mapping away.

**The mapping report, region by region.** Each mapping is judged on NPCs it wasn't fitted on: how far its faces are
from their real corpus faces, as the mean distance per vertex (in game units), beside the group's average face. That
one number counts every vertex the same, so the skull, neck and ears outweigh the features that make a face. The
report (`mappings\report.json`, and a line under each mapping in the log) therefore also scores the face's regions:
eyes (with their lids), nose, mouth, cheeks, chin and forehead, plus the rest of the head. For each, `error` (mean
distance), `position` (how far its centre is off), `size` (how much bigger or smaller it is, as a share) and `shape`
(what is left once it is moved, turned and scaled onto the real one: the form of the eyes and lips that much of an
author's style is), each beside the average face's (`average`). `face_error` is the mean of the six face regions'
errors, each region counting the same. The regions are placed on each head layout from where the eyes and mouth sit
in the vanilla heads (the `vanilla` step records it) and the tip of the nose, scaled by the distance between the
eyes; `mappings\regions\<mapping>.png` shows them for each mapping. Pairs made before this need the `vanilla` step run again.

**Running again only makes what changed.** `corpus` keeps its result (in `work\corpus`, with a fingerprint in
`corpus.json`) and uses it again when nothing it is made from changed: the corpus list's mods and settings, every head
file it reads (its size and time stamp), the NPC record each head belongs to (race and sex), and the files the packs'
heads are carried through (the HPH+ heads, a COtR pack's base TRIs, a Recast pack's files and reference meshes, the
game's archive the vanilla head comes from). A group the corpus no longer has is deleted, and `vanilla` deletes its
pairs, so the mapping step doesn't fit it from old heads; files the steps didn't write there are left alone. `generate` keeps a face when nothing it is made from has
changed since the last run: the mapping's numbers (or the corpus face), the NPC's record values (weight, race), the
style and detail options, and the head it starts from. `bake` keeps a head when its face and the NIF it is built
from are the same and the baked file is still as it left it. So after a corpus change only the groups whose mapping
changed are made again, and a refit that comes out the same makes nothing new. A run that leaves NPCs out on purpose
(**Women only** or **Men only** on the Steps page, one mod's NPCs, or a count; survey's `--sex`, `--source`,
`--count`) makes only those it
picks, and every other NPC that could be a target keeps the face and head it has from earlier runs: a run for women
only after one for everyone leaves the men as they are. Heads an earlier bake wrote into the same output folder for
NPCs that can no longer be targets at all (their race and sex lost its mapping, another mod's head now wins, the NPC
is gone) are deleted; a head you changed after it was baked, and every file Integrum didn't bake, is left alone, and a head that
can't be deleted (open in another program) is tried again next time. Bake puts `CorpusIntegrum.json` in the output
folder: `survey` passes over a mod with it, so once you install the output, its heads don't count as another mod's and
their NPCs stay targets. Bake into a folder of its own: a folder that already held other files isn't marked (bake
says so), so its heads stay another mod's. **Make every
head again** on the Faces page (`--rebuild-all` for `corpus`, `generate` and `bake`) skips the check. The vanilla,
model and mapping steps still work everything out again on each run.

Bake writes the generated face over the head except at the neck: the open edge where the body joins keeps the head it starts from, which meets the body's neck at the NPC's weight, and the new face fades into it over the bottom 2 units of the neck, so there's no gap or step where head and body meet. Each NPC's eyes are moved as one piece to sit where the new face puts them, as deep under the lids as on the head it starts from, and the skin within 0.8 units of each eye (the lids and the eye corners) moves with its eye, fading into the new face over the next 1.5 units. The lid openings keep the shape they had on that head, so the eyeball never shows past the lids at the corners: the new face decides where the eyes sit, not the shape of the lids.

Install the baked folder as a new MO2 mod. If ParallaxGen (PG_Output) is in the load order, run it again afterwards:
it copies FaceGen heads and must copy the new ones.

Every step takes the game as `--mo2` (with `--profile`) or `--data` (the Data folder, for Vortex or no mod manager),
and `--renovatum` (Corpus Renovatum's output folder; found by itself with MO2 and Vortex), `--work`, `--out`,
and `--workers`. The NPCs' race, sex, voice type and weight are read straight from the plugins in your load order,
on the worker threads; nothing else has to be installed or built first. From source it needs Python 3.11+, `numpy` and `scipy`, and reuses Corpus
Renovatum's load-order, NIF and plugin code from the same folder.

**Face tints in the corpus's style.** A FaceGen tint (`textures\actors\character\facegendata\facetint\<plugin>\<form>.dds`)
is the NPC's skin tone as a flat background with the face's colour on top: brows, lash lines, eye shadow, lips, blush,
freckles, dirt, paint. Bethesda's tints on a corpus-style face look out of place, so bake gives every generated NPC a
new one (**Face tints in the corpus's style** on the Steps page, on by default; `--tints own` for `bake` leaves them
as they are). The overhaul authors' tints are crisp, a lash line a few pixels wide, single freckles, and averaging them
would smear exactly that, so a tint isn't predicted the way a face is: each NPC takes one real corpus tint of its race
and sex (its donor), picked at random seeded by its FormID, so it gets the same one every run. Only the donor's pattern
is taken, the tint divided by its background colour, and laid on the NPC's own background: the body takes its colour
from the NPC record's skin tone, which the NPC's own tint was made to match (SkyPatcher can't change it), so another
background would show as a seam at the neck. Tints come in two kinds, told apart by bold marks away from the eyes and
lips: plain (makeup, freckles, blush, age spots, dirt) and painted (war paint, tattoos, skull paint, white or black
patches). An NPC takes a donor of its own tint's kind, so a bard doesn't get a Forsworn's war paint and a bandit with
vanilla war paint gets an overhaul author's paint. A corpus tint with any bold mark counts as painted, so the plain
donors are clean. An NPC's own kind comes from its record: it is painted when one of its tint layers uses a mask its
race marks as paint (war paint, tattoos, the races' markings) at 20% strength or more, following its traits template
when it has one. The image can't tell paint from blush on a pale face: read from the image, about 1,400 of 7,500
NPCs on a test load order counted as painted with no paint in their record. Only an NPC whose record has no tint
layers (420 of those 7,500) is judged from its own tint's image, as painted only with clearly visible paint. A plain
NPC never borrows a painted donor. A race and sex with fewer than 3 donors of a kind borrows its related
races' (the corpus list's `[related]`, which the corpus step records in `corpus\settings.json` in the work folder; a
corpus made before this version is read from `corpus.toml` in the work folder until the corpus step runs again). An
NPC whose race and sex have no plain donors, even borrowed, keeps its own tint if it is plain. On a test load order 453 corpus tints split 243 plain and 210 painted. Vampires keep
their own tint, and so do the corpus's own NPCs from installed mods (their tint in game is already that mod's); an NPC
from a face pack that isn't installed (recast, folder and COtR packs) gets its own pack tint, on its in-game skin
tone. A corpus tint that can't be read (a DDS format Pillow doesn't decode) is never used, and an NPC whose own tint
can't be read keeps it; bake says how many of each, and the head is baked either way. The skin inside each eye socket, which the vanilla-shaped lids leave showing in a gap around the eyeball, isn't taken from the donor (overhaul tints are skin-coloured there, which showed as a pale ring): bake finds it on each head and shades it as a shadow, the NPC's own skin tone at 30%. The new tint is square, the largest power of two not above the donor's size, from 512 to
1024 pixels, in DXT1 with mipmaps (about 0.7 MB at 1024; about 5 GB for 7,700 NPCs). The NPC's own tint is the copy that wins in the load
order, leaving out Corpus Integrum's own outputs (as survey finds them), else the base game's archives. Which corpus tints are painted is kept in
`tints\kinds.json` in the work folder, so only new or changed ones are read again; a head is baked again when its own
tint, its race and sex's donors or the tint settings change.

**The skin the heads wear.** By default every baked head keeps the textures its NPC's FaceGen head named, and the
NPC its body skin (**Skin: Each NPC's own**, `--skin own`). **The corpus mod with the most heads** (`--skin largest`)
or **One corpus mod** (`--skin "<mod>"`) makes the new heads follow that mod's skin instead. Each sex follows its own:
the mod with the most heads of that sex, or the named mod for the sex it gives faces of (with women and men from
different mods, one mod's skin can't speak for both). For each race and sex, bake
takes the skin most of that mod's NPCs of that race and sex wear in game, and the head textures most of those heads
name. Only skins other NPCs can wear count: the race's own (no skin armor, or the race's skin set again), or a skin
armor at least two of the mod's heads wear with no head, hair, wig, circlet or ear piece (biped slots 30, 31, 41, 42,
43). One NPC's own body, or a skin armor carrying a wig, is never handed out. With Racial Skin Variance active, an NPC
RSV covers wears RSV's race skin in game whatever its record says, so it counts as wearing the race's own; only the
NPCs RSV leaves alone count with their skin armor. Those are read from the `RSVignore` keyword: SkyPatcher lines that
add it, and SPID lines that list NPCs by EditorID or form (SPID lines that pick NPCs by name, faction and the like
aren't followed). Then, NPC by NPC:

- An NPC that wears a skin armor of its own keeps it, and its head keeps its textures. Skin armors carry more than a
  body: hair and wigs (Racial Skin Variance's skin-armor hair problem: replacing the skin armor takes the wig with
  it), creature and corpse bodies, a follower's own body. Bake never replaces one, so nothing they carry is lost.
- When the mod's NPCs wear their race's own skin, nothing changes. The heads already name the race's head textures,
  which a skin replacer such as BnP replaces, and Racial Skin Variance (RSV) gives every NPC it covers its race's skin
  and head textures in game; it finds the head by its head part's name, which bake keeps. RSV's own textures are not
  baked into the heads: an NPC RSV leaves alone (its `RSVignore` keyword: NPCs whose skin armor carries hair, NPCs a
  patch hub excludes) keeps the plain race skin on its body, and its head has to match it.
- When they wear a skin armor, the head gets that mod's head textures (diffuse, normal, subsurface and specular; the
  complexion detail and the tint stay the NPC's own), and the body that skin armor through SkyPatcher: bake writes
  `SKSE\Plugins\SkyPatcher\npc\Corpus Integrum\CorpusIntegrum_Skin.ini` into the output mod. With RSV active, those
  NPCs also get `RSVignore`, so RSV doesn't put its own skin over the one chosen (SkyPatcher adds it as the game
  loads, before RSV's distribution runs).

Bake says which mod the heads follow and how many NPCs took its skin, kept their own, or had no heads of their race
and sex in that mod to follow. The choice is part of each head's fingerprint, so changing it bakes only the heads it
changes; going back to **Each NPC's own** removes the INI. An INI you edited is left alone (delete it to have bake
write it again). The skin choice needs a corpus made by this version, which records each head's file: the first
corpus run after updating reads every head again. Vampire-race NPCs always keep their race's skin and head textures.

**Vampires: their living race's face, made gaunt.** The generic vampires are on vampire races (`NordRaceVampire`
and the like), and Bethesda sculpted them gaunt: sunken cheeks and temples. The corpus has too few overhauled vampires
to learn a vampire style from (15 over every group on a test load order, never more than 3 in one), and the overhauls
mostly gave them ordinary faces. So a vampire-race NPC gets a new face from its living race's mapping, as any NPC of
that race does, and then the vampire look: the average vanilla vampire face of its race and sex minus the average
vanilla face of the rest of that race and sex. The mapping step measures it from the vanilla step's faces and saves it
as `mappings\vampire_gaunt.npz`. Each race's own measure rests on few vampires (7 to 20), so it is blended with the
one shared by every race of the same sex, by how many vampires it has; a race with fewer than 5 (Orcs, Redguards, Wood
Elves on a test load order) takes the shared one. Every mapping now keeps the NPC's own face, which is already gaunt, so a
vampire gets only its race's change and style, and the measured look is no longer added. **Vampires too, made gaunt** on the Steps page (on by default;
`--skip-vampires` for `survey`) leaves every vampire as it is when off. A mapping step run before this version
measured nothing, so vampires stay out until it runs again. Serana, Valerica and Harkon are on `NordRace` in their
records, so they are treated like any Nord.

## Speed: cores and AVX

The steps that work head by head (`corpus`, `vanilla`, `generate`, `bake`, `check`) spread the heads over worker
processes: every logical CPU but two by default, so the system stays responsive. `--workers N` sets the number;
`--workers 1` does everything in one process. Bake makes each NPC's face tint in the same worker as its head, and reads
the corpus's tints for paint in workers too. Results come back in the same order whatever the number of workers,
and each NPC's random detail comes from its own seed, so the output files are the same byte for byte. Each worker uses one maths thread, so the workers don't
compete with NumPy's own threads for the cores.

The maths is NumPy's, which picks AVX2 or AVX-512 code at run time where the CPU has it and plain code where it
doesn't. The review renderer rasterizes all of a head's triangles in a few large array operations rather than one
triangle at a time. There is no GPU path: the work is dominated by reading and writing NIF files, which a GPU can't
speed up.

## Tests

```powershell
python -I tests/test_integrum_model.py
```

```powershell
python -I tests/test_integrum_corpus.py
```

```powershell
python -I tests/test_integrum_sources.py
```

```powershell
python -I tests/test_integrum_mapping.py
```

```powershell
python -I tests/test_integrum_survey.py
```

```powershell
python -I tests/test_integrum_geometry.py
```

```powershell
python -I tests/test_integrum_cli.py
```

## Permissions

The model is learned from other authors' face mods installed on your PC, so everything Corpus Integrum makes (the
output mod, and the corpus, models and mappings in its work folder) is **for personal use only**, in your own game. No
licence to distribute it is granted or implied, by Corpus Omnia, by its GPL or by running the tool. Don't publish it
without those authors' permission.
Every step runs only after you accept this, with the **I accept** box on Corpus Omnia's Settings page or the
`--accept-personal-use` flag (`integrum mods` doesn't need it). Assistants and automation acting for you have to
ask you first and leave that choice to you; [AGENTS.md](../AGENTS.md) spells it out for them. Corpus Integrum contains no code from
M.O.R.W.H.A or any other face mod.

## Translations

See [Corpus Omnia's guide](../README.md#translations).
