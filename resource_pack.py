"""Build High Poly Head+ Heads, the resource pack: the male High Poly Head+ head with its TRIs, expression packs, plugin
and morphs.ini, and HPH+'s female head with High Poly Head's UVs around the eyes, made from stock High Poly Head 1.4
and stock High Poly Head+, laid out like High Poly Head's own FOMOD.
Players and modders install it directly instead of running the converter (which still builds its own copy from their
load order when they convert NPC heads).

    python resource_pack.py --hph-zip "High Poly Head v1.4 (SE).zip" --hphp "<High Poly Head+ mod folder>" [--force]

High Poly Head's FOMOD options change the male head's TRIs, so the head is built once per combination:

  Face morphs           Vanilla | No sunken vampire face (04) | Expressive Facegen Morphs (07)
  Facial animations     Vanilla | Expressive Facial Animation Male (08)

(Aesthetic Elves, 06, only changes female files.) Each build reads the options overlaid on HPH's 00 Base and 01 Loose in
one folder, as the FOMOD installs them: the male TRIs are taken from the mod holding HPH male's head. Files the same in
every build go into the core folder; a file that changes with one choice goes into that choice's folder. A file that
changed with both choices would need a folder per combination; the build stops if that ever happens.

HPH 1.4 has two female UV layouts around the eyes: its default (01 Loose) and Symmetrical Eyes (Female) (05 Female UV).
HPH+'s female head matches neither exactly, so the pack offers it with HPH's UVs around the eyes for either layout
(heads.HPHPlus), or leaves HPH+'s own.

This is a maintainer's script, like package.py: its messages are English and not shown to players. The FOMOD's text is
plain English in whole sentences.
"""
import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("HPH_TOOL", str(HERE))
from hph_smp_tool import __version__  # noqa: E402

NAME = "High Poly Head+ Heads"
ZIP_NAME = "HPH+ Heads"
PLUGINS = ("High Poly Head.esm", "HPHP.esp")
MORPHS = (  # (folder in the pack, HPH 1.4 folders on top of 01 Loose and 00 Base, option name, description)
    ("10 Face Morphs - Vanilla", [], "Vanilla",
     "The game's own face morphs, including the sunken vampire face. Choose this if you chose Vanilla or Aesthetic "
     "Elves when you installed High Poly Head."),
    ("11 Face Morphs - No Sunken Vampire Face", ["04 No VampireMorph"], "Vanilla + No Sunken Vampire Face",
     "The game's own face morphs without the sunken vampire face. Choose this if you chose either No Sunken Vampire "
     "Face option when you installed High Poly Head."),
    ("12 Face Morphs - EFM", ["07 EFM"], "Expressive Facegen Morphs",
     "Expressive Facegen Morphs' face morphs (no sunken vampire face). Choose this if you chose Expressive Facegen "
     "Morphs when you installed High Poly Head. Requires Expressive Facegen Morphs."),
)
ANIMATIONS = (
    ("20 Facial Animations - Vanilla", [], "Vanilla",
     "The game's own expressions."),
    ("21 Facial Animations - EFA Male", ["08 EFA Male"], "Expressive Facial Animation (Male)",
     "Expressions for Expressive Facial Animation Male Edition, including the morphs for RaceMenu's Expressions tab. "
     "Choose this if you chose it when you installed High Poly Head."),
)
UV_LAYOUTS = (  # (folder in the pack, HPH 1.4 folder with that layout's female head, option name, description)
    ("30 Female UV - Default", "01 Loose", "Default",
     "High Poly Head+'s female head gets High Poly Head's default UVs around the eyes. Choose this if you didn't "
     "choose Symmetrical Eyes (Female) when you installed High Poly Head."),
    ("31 Female UV - Symmetrical Eyes", "05 Female UV", "Symmetrical Eyes (Female)",
     "High Poly Head+'s female head gets High Poly Head's symmetrical eye sockets on the UV. Compatible with "
     "ECE-based textures like Fair Skin Complexion. Choose this if you chose Symmetrical Eyes (Female) when you "
     "installed High Poly Head."),
)
KEEP_UV = ("High Poly Head+'s own",
           "High Poly Head+'s female head is left as it is. Its UVs around the eyes match neither of High Poly Head's "
           "layouts exactly, so the skin texture's inner eye corners can look different on each side.")
CORE = "00 Core"
DOCS = "HPH+ Heads - Readme.txt"


def sha(p):
    return hashlib.sha1(Path(p).read_bytes()).hexdigest()


def overlay(hph, folders, dst):
    """HPH 1.4's `folders` installed into one folder, later ones over earlier ones, as hard links where possible."""
    for f in folders:
        for p in (hph / f).rglob("*"):
            if p.is_file():
                q = dst / p.relative_to(hph / f)
                q.parent.mkdir(parents=True, exist_ok=True)
                q.unlink(missing_ok=True)
                try:
                    os.link(p, q)
                except OSError:
                    shutil.copyfile(p, q)
    return dst


def build_variant(hph, hphp, extra, out):
    """The male head built from HPH 1.4 (00 Base, 01 Loose, then `extra`, installed as one mod) and HPH+. {rel: path}."""
    from hph_male_plus import build
    merged = overlay(hph, ["00 Base", "01 Loose", *extra], out.parent / (out.name + "-hph"))
    roots = [("High Poly Head", merged), ("High Poly Head+", hphp)]
    res = build.generate(None, None, out, roots=roots, plugin_names=PLUGINS, progress=lambda line: print("   ", line))
    if res.stats.get("nif problems") or res.stats.get("plugin problems"):
        sys.exit(f"the build with {extra or 'no options'} failed its checks; see {out}")
    for k, v in res.inputs.items():
        print(f"    input {k}: {v}")
    return {rel: out / rel for rel in res.files}


def eye_fix(hph_female, hphp, dst):
    """HPH+'s female head with the UVs of `hph_female` (an HPH female head) around the eyes; the number of vertices
    moved (0: nothing written)."""
    import heads
    import hph_male_plus
    heads.load_pynifly(hph_male_plus.pynifly_path())
    hp = heads.HPHPlus(hphp / heads.HPHP_NIF_REL, heads.load_predator(hph_female))
    if hp.uv_fixed:
        dst.parent.mkdir(parents=True, exist_ok=True)
        heads.write_hphp_head(hp, dst)
    return hp.uv_fixed


def option_xml(folder, name, desc, default=False):
    t = "Recommended" if default else "Optional"
    files = f'          <files><folder source="{escape(folder)}" destination="" priority="0"/></files>\n' if folder else ""
    return (f'        <plugin name="{escape(name)}">\n'
            f'          <description>{escape(desc)}</description>\n'
            + files +
            f'          <typeDescriptor><type name="{t}"/></typeDescriptor>\n'
            f'        </plugin>\n')


def module_config(uv_folders):
    groups = ['      <group name="Face Morphs" type="SelectExactlyOne">\n        <plugins order="Explicit">\n'
              + "".join(option_xml(f, n, d, i == 0) for i, (f, _, n, d) in enumerate(MORPHS))
              + '        </plugins>\n      </group>\n',
              '      <group name="Facial Animations" type="SelectExactlyOne">\n        <plugins order="Explicit">\n'
              + "".join(option_xml(f, n, d, i == 0) for i, (f, _, n, d) in enumerate(ANIMATIONS))
              + '        </plugins>\n      </group>\n']
    if uv_folders:
        groups.append('      <group name="Female UV" type="SelectExactlyOne">\n        <plugins order="Explicit">\n'
                      + "".join(option_xml(f, n, d + " Place this mod below High Poly Head+.", i == 0)
                                for i, (f, _, n, d) in enumerate(UV_LAYOUTS) if f in uv_folders)
                      + option_xml(None, *KEEP_UV)
                      + '        </plugins>\n      </group>\n')
    return ('<?xml version="1.0" encoding="UTF-16"?>\n'
            '<config xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
            'xsi:noNamespaceSchemaLocation="http://qconsulting.ca/fo3/ModConfig5.0.xsd">\n'
            f'  <moduleName>{escape(NAME)}</moduleName>\n'
            f'  <requiredInstallFiles><folder source="{CORE}" destination=""/></requiredInstallFiles>\n'
            '  <installSteps order="Explicit">\n    <installStep name="Options">\n      <optionalFileGroups order="Explicit">\n'
            + "".join(groups).replace("\n      <group", "\n        <group")
            + '      </optionalFileGroups>\n    </installStep>\n  </installSteps>\n</config>\n')


def info_xml():
    return ('<?xml version="1.0" encoding="UTF-16"?>\n<fomod>\n'
            f'  <Name>{escape(NAME)}</Name>\n'
            '  <Author>HPH SMP Head Tool</Author>\n'
            f'  <Version>{__version__}</Version>\n'
            '  <Description>Ready-made High Poly Head+ heads for RaceMenu and the Creation Kit: a male HPH+ head with '
            "its TRIs, expression packs and plugin, and HPH+'s female head with High Poly Head's UVs around the eyes. "
            'Built from High Poly Head 1.4 and High Poly Head+; requires both.</Description>\n'
            '  <Groups><element>Models and Textures</element></Groups>\n</fomod>\n')


README = """High Poly Head+ Heads {version}
===========================

Ready-made High Poly Head+ heads: a male HPH+ head, and HPH+'s female head with High Poly Head's UVs around the eyes.

The male head is a High Poly Head+ head (5,939 vertices, HPH+'s mesh fitted onto High Poly Head's male head, with
HPH male's UVs and textures) for male characters of every race except Argonians and Khajiit. It holds:

- meshes\\HPHP\\head\\malehead.nif, the head
- malehead.tri, maleheadchargen.tri and maleheadraces.tri, its expression, character-creation and race morphs
- eight expression packs in meshes\\actors\\character\\facegenmorphs\\morphs\\HPHP (ece, efm, cme, expr, extra, nuska,
  race, rans), listed in the plugin's RaceMenu morphs.ini
- HPHP Male.esp, an ESL-flagged plugin with the head part; RaceMenu offers it as a face

Requirements: High Poly Head 1.4 and High Poly Head+ (with HPHP.esp), and RaceMenu for the morph packs. Choose the
same face morph and facial animation options you chose when you installed High Poly Head.

Use it for your character, or as a resource for NPCs made in the Creation Kit or RaceMenu. To convert existing NPC
heads to it, use the HPH SMP Head Tool instead: it builds its own copy from your load order and converts the heads.
Don't install both copies of HPHP Male.esp.

High Poly Head 1.4 has two female UV layouts around the eyes: its default, and Symmetrical Eyes (Female). High Poly
Head+'s female head matches neither exactly (it is off by up to about 30 pixels on a 4K texture), so the skin texture's
inner eye corners can look different on each side. The Female UV option gives HPH+'s female head the UVs of the layout
you chose for High Poly Head around the eyes; the change fades out around each eye.

Built by the HPH SMP Head Tool {version} from:
{inputs}

Credits: High Poly Head by KouLeifoh. High Poly Head+ by its author, who allows changes and calls it a modding
resource. The fit, the TRIs and the packs were made with the HPH SMP Head Tool (GPLv3).

Translations: the installer's text is plain English. To translate it, send a pull request with the translated
fomod\\ModuleConfig.xml, or translate the tool's strings as its README describes.
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--hph-zip", required=True, help="High Poly Head v1.4 (SE).zip, as downloaded")
    ap.add_argument("--hphp", required=True, help="High Poly Head+'s mod folder (the one holding HPHP.esp)")
    ap.add_argument("--out", default=str(HERE / "dist"), help="where the zip goes")
    ap.add_argument("--force", action="store_true", help="replace an existing zip")
    a = ap.parse_args()
    hphp = Path(a.hphp)
    if not (hphp / "HPHP.esp").is_file():
        sys.exit(f"{hphp} has no HPHP.esp: give High Poly Head+'s mod folder")
    out_zip = Path(a.out) / f"{ZIP_NAME} {__version__}.zip"
    if out_zip.exists() and not a.force:
        sys.exit(f"{out_zip} already exists: pass --force to replace it")

    work = Path(tempfile.mkdtemp(prefix="hphp_male_pack_"))
    try:
        hph = work / "hph"
        print(f"unpacking {a.hph_zip}")
        with zipfile.ZipFile(a.hph_zip) as z:
            z.extractall(hph)
        if not (hph / "00 Base" / "High Poly Head.bsa").is_file() or not (hph / "01 Loose").is_dir():
            sys.exit(f"{a.hph_zip} doesn't look like High Poly Head 1.4's archive")

        builds = {}
        for mf, mx, mn, _ in MORPHS:
            for af, ax, an, _ in ANIMATIONS:
                print(f"building: face morphs {mn}, facial animations {an}")
                builds[mf, af] = build_variant(hph, hphp, mx + ax, work / "build" / f"{mf}-{af}")
        first = next(iter(builds.values()))
        if any(set(b) != set(first) for b in builds.values()):
            sys.exit("the builds wrote different sets of files")
        hashes = {key: {rel: sha(p) for rel, p in b.items()} for key, b in builds.items()}

        pack = work / "pack"
        placed = {CORE: 0}
        for rel in sorted(first):
            values = {key: h[rel] for key, h in hashes.items()}
            by_morph = all(values[m, af] == values[m, ANIMATIONS[0][0]] for m, *_ in MORPHS for af, *_ in ANIMATIONS)
            by_anim = all(values[mf, an] == values[MORPHS[0][0], an] for mf, *_ in MORPHS for an, *_ in ANIMATIONS)
            # by_morph: the same for every facial animation choice, so it follows the face morphs (or nothing)
            if by_morph and by_anim:
                targets = {CORE: builds[MORPHS[0][0], ANIMATIONS[0][0]][rel]}
            elif by_morph:
                targets = {mf: builds[mf, ANIMATIONS[0][0]][rel] for mf, *_ in MORPHS}
            elif by_anim:
                targets = {af: builds[MORPHS[0][0], af][rel] for af, *_ in ANIMATIONS}
            else:
                sys.exit(f"{rel} changes with both the face morphs and the facial animations")
            for folder, src in targets.items():
                dst = pack / folder / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
                placed[folder] = placed.get(folder, 0) + 1
        for folder, n in placed.items():
            print(f"  {folder}: {n} files")

        from hph_smp_tool import HPH_FEMALE_REL
        uv_folders = []
        for folder, src, name, _ in UV_LAYOUTS:
            n = eye_fix(hph / src / HPH_FEMALE_REL, hphp, pack / folder / r"meshes\HPHP\head\femalehead.nif")
            print(f"  {folder}: HPH+'s female head, {n} vertices moved to {name}'s UVs")
            if n:
                uv_folders.append(folder)

        inputs = [f"- High Poly Head 1.4: {Path(a.hph_zip).name} (sha1 {sha(a.hph_zip)})"]
        for rel in ("HPHP.esp", r"meshes\HPHP\head\femalehead.nif", r"meshes\HPHP\head\femalehead.tri"):
            inputs.append(f"- High Poly Head+ {rel} (sha1 {sha(hphp / rel)})")
        readme = README.format(version=__version__, inputs="\n".join(inputs)).replace("\n", "\r\n")
        (pack / CORE / DOCS).write_text(readme, encoding="utf-8")
        (pack / "fomod").mkdir()
        (pack / "fomod" / "ModuleConfig.xml").write_text(module_config(uv_folders), encoding="utf-16")
        (pack / "fomod" / "info.xml").write_text(info_xml(), encoding="utf-16")

        out_zip.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(DOCS, readme)
            for p in sorted(pack.rglob("*")):
                if p.is_file():
                    z.write(p, str(p.relative_to(pack)).replace("\\", "/"))
        print(f"packaged: {out_zip}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
