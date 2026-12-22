"""smpxml: merging a hair's own SMP config with HP_Head.xml.

    python -I tests/test_smpxml.py
"""
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import smpxml  # noqa: E402

KINDS = smpxml.MERGE_KINDS


SKINS = {"FemaleHead": ["NPC Head [Head]", "NPC Spine2 [Spn2]"]}     # a head shape's skin bones, as in HPH heads


def fsmp_read(text, skins=SKINS):
    """What FSMP ends up with for each bone and constraint, following SkyrimSystemCreator's rules: an unnamed default
    changes the running one (starting from it), a named one is stored under its name, `extends`/`template` fall back
    to the running default when unknown, and the first <bone> with a name wins. Settings are the default's child
    elements as text, the element's own children over them. A constraint's body that no <bone> declared is created
    from the running bone default at that point, as FSMP's findBones does. A shape's skin bones (`skins`, by shape
    name) that don't exist yet are made from the running default too, but without reading their node's transform
    (generateMeshBody): "_transform" says which, and a constraint on such a body gets "_frames" = "origin", its frame
    baked against the world origin. Returns {("bone", name) or (kind, bodyA, bodyB): settings}."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    body = text[re.search(r"<system\b[^>]*>", text).end():text.rindex("</system>")]
    templates = {k: {"": {}} for k in KINDS}
    got = {}
    elem = re.compile(r"<([\w-]+)((?:\s+[\w:.-]+\s*=\s*\"[^\"]*\")*)\s*(?:/>|>(.*?)</\1>)", re.S)

    def settings(inner):
        return {m.group(1) + m.group(2): (m.group(3) or "").strip()
                for m in re.finditer(r"<([\w-]+)((?:\s+[\w:.-]+\s*=\s*\"[^\"]*\")*)\s*(?:/>|>(.*?)</\1>)", inner or "", re.S)}

    def walk(s):
        for m in elem.finditer(s):
            name, attrs, inner = m.group(1), dict(re.findall(r'([\w:.-]+)\s*=\s*"([^"]*)"', m.group(2))), m.group(3)
            if name == "constraint-group":
                walk(inner)
            elif name.endswith("-default"):
                kind = name[:-len("-default")]
                base = templates[kind].get(attrs.get("extends", ""), templates[kind][""])
                templates[kind][attrs.get("name", "")] = {**base, **settings(inner)}
            elif name in KINDS:
                t = templates[name].get(attrs.get("template", ""), templates[name][""])
                key = ("bone", attrs["name"]) if name == "bone" else (name, attrs["bodyA"], attrs["bodyB"])
                bodies = [b for b in (attrs.get("bodyA"), attrs.get("bodyB")) if b]
                for body in bodies:
                    if ("bone", body) not in got:
                        got["bone", body] = {**templates["bone"][""], "_transform": "read"}
                if key not in got:
                    got[key] = {**t, **settings(inner)}
                    if name == "bone":
                        got[key]["_transform"] = "read"
                    elif any(got["bone", b]["_transform"] != "read" for b in bodies):
                        got[key]["_frames"] = "origin"
            elif name in ("per-vertex-shape", "per-triangle-shape"):
                for bone in skins.get(attrs.get("name"), ()):
                    if ("bone", bone) not in got:
                        got["bone", bone] = {**templates["bone"][""], "_transform": "unread"}

    walk(body)
    return got


HAIR = """<?xml version="1.0" encoding="UTF-8"?>
<!-- <bone name="Commented Out"/> -->
<system xmlns="FSMP-Validator">
  <bone name="NPC Head [Head]"/>
  <bone-default>
    <mass>0.1</mass>
    <linearDamping>0.8</linearDamping>
  </bone-default>
  <bone name="Hair F1"/>
  <bone-default>
    <linearDamping>0.5</linearDamping>
  </bone-default>
  <bone name="Hair B1"/>
  <bone name="Hair B2" template="nowhere"><gravity-factor>2</gravity-factor></bone>
  <bone-default name="stiff" extends="unknown">
    <angularDamping>0.9</angularDamping>
  </bone-default>
  <bone name="Hair S1" template ="stiff"/>
  <generic-constraint-default name="base">
    <angularLowerLimit x="0" y="0" z="-0.5"/>
  </generic-constraint-default>
  <generic-constraint-default name="side" extends="base">
    <angularUpperLimit x="0.15" y="0" z="0.5"/>
  </generic-constraint-default>
  <generic-constraint-default>
    <linearLowerLimit x="0" y="0" z="0"/>
  </generic-constraint-default>
  <constraint-group>
    <generic-constraint bodyA="Hair F1" bodyB="NPC Head [Head]" template="base"/>
    <generic-constraint bodyA="Hair B1" bodyB="NPC Head [Head]" template="side"/>
    <generic-constraint bodyA="Hair B2" bodyB="Hair B1"/>
    <generic-constraint bodyA="Hair Undeclared" bodyB="Hair B2" template="nowhere"/>
  </constraint-group>
</system>
"""

# A head config that changes the running defaults too (HP_Head.xml uses named ones only today) and reuses "base".
HEAD = """﻿<?xml version="1.0" encoding="UTF-8"?>
<system>
\t<bone-default>
\t\t<mass>5</mass>
\t\t<linearDamping>0.01</linearDamping>
\t</bone-default>
\t<bone-default name="base">
\t\t<mass>3</mass>
\t</bone-default>
\t<bone name="Lip" template="base"/>
\t<generic-constraint-default>
\t\t<angularUpperLimit x="9" y="9" z="9"/>
\t</generic-constraint-default>
\t<generic-constraint-default name="base">
\t\t<angularLowerLimit x="-9" y="0" z="0"/>
\t</generic-constraint-default>
\t<generic-constraint bodyA="Lip" bodyB="Pre Lip" template="base"/>
\t<per-vertex-shape name="FemaleHead">
\t\t<tag>HighPolyHead</tag>
\t</per-vertex-shape>
</system>
"""


def _head_file(tmp):
    p = Path(tmp) / "HP_Head.xml"
    p.write_bytes(HEAD.encode("utf-8"))
    return p


def test_merged_config_reads_the_same_for_both_parts():
    with tempfile.TemporaryDirectory() as tmp:
        head = _head_file(tmp)
        dst = Path(tmp) / "merged.xml"
        bones = smpxml.merge_hair(head, HAIR.encode("utf-8"), dst, "Hair.test.", "hair\\test.xml")
        raw = dst.read_bytes()
        assert raw.startswith(b"\xef\xbb\xbf"), "the head file's BOM is kept"
        merged = fsmp_read(raw.decode("utf-8-sig"))
    alone_hair, alone_head = fsmp_read(HAIR), fsmp_read(HEAD.lstrip("﻿"))
    assert bones == ["NPC Head [Head]", "Hair F1", "Hair B1", "Hair B2", "Hair S1"]
    assert alone_hair["bone", "Hair Undeclared"]["mass"] == "0.1"      # made from the hair's running default
    assert alone_head["bone", "NPC Head [Head]"]["_transform"] == "unread"   # the head shape makes it
    assert ("bone", "Commented Out") not in merged
    # A bone both parts use (only as a skin or constraint body in HP_Head.xml) is the hair's: on its own HP_Head.xml
    # leaves NPC Head's transform unread, which nothing there hangs on, but every strand of the hair does.
    for key, want in {**alone_head, **alone_hair}.items():
        assert merged[key] == want, (key, merged[key], want)
    assert set(merged) == set(alone_hair) | set(alone_head)
    assert not [k for k, v in merged.items() if v.get("_frames")], "a constraint baked against the world origin"


def test_only_named_defaults_are_renamed():
    body, shapes, bones = smpxml.namespace_hair(HAIR, "H.")
    assert shapes == []
    assert "<bone-default>" in body                                      # the running default stays running
    assert '<bone name="Hair B2" template="">' in body                    # unknown template: the running default
    assert '<bone-default name="H.stiff" extends="">' in body             # unknown extends: the running default
    assert '<bone name="Hair S1" template="H.stiff" />' in body
    assert '<generic-constraint-default name="H.side" extends="H.base">' in body
    assert "Commented Out" not in body


def test_what_cant_be_merged_is_refused():
    with tempfile.TemporaryDirectory() as tmp:
        head = _head_file(tmp)
        for hair, why in (
                (HAIR.replace("</system>", '<shape name="ball"><radius>1</radius></shape></system>'), "<shape>"),
                (HAIR.replace("</system>", '<per-vertex-shape name="FemaleHead"></per-vertex-shape></system>'),
                 "configures FemaleHead"),
                (HAIR.replace("</system>", '<bone name="Lip"/></system>'), "simulates Lip"),
                (HAIR.replace("</system>", '<per-triangle-shape name="S"><shared>private</shared>'
                                           '</per-triangle-shape></system>'), "private"),
                (HAIR.replace("<constraint-group>", '<constraint-group><pattern name="p"/>'), "<pattern>"),
                (HAIR.replace("<constraint-group>", "<constraint-group><bone-default><mass>0</mass></bone-default>"),
                 "inside <constraint-group>"),
                (HAIR.replace("</system>", "<repeat></repeat></system>"), "<repeat>"),
                ("<nothing/>", "no <system>")):
            try:
                smpxml.check_hair(head, hair, "H.", "hair")
            except ValueError as e:
                assert why in str(e), (why, e)
            else:
                raise AssertionError(f"accepted: {why}")
        shapes = smpxml.check_hair(head, HAIR.replace(
            "</system>", '<per-triangle-shape name="HairShape"></per-triangle-shape></system>'), "H.")
        assert shapes == ["HairShape"]


def test_merged_pointer_names_each_hair_apart():
    import corpus_renovatum as t
    a = t.merged_pointer(r"meshes\actors\character\character assets\hair\smp\nord01.xml")
    b = t.merged_pointer(r"meshes\other\nord01.xml")
    assert a != b and a.startswith(t.HAIR_DIR + "\\") and a.endswith(".xml") and "nord01 " in a
    assert a == t.merged_pointer(r"Meshes/Actors/Character/Character Assets/Hair/SMP/NORD01.xml")
    assert re.fullmatch(r"[A-Za-z0-9.]+", t.hair_prefix(r"meshes\x\Bob & Co--x.xml"))


def test_odd_hair_file_names_still_make_valid_xml():
    import xml.etree.ElementTree as ET
    import corpus_renovatum as t
    rel = r"meshes\x\Bob & Co--x.xml"
    text = smpxml._merged_text(HEAD.lstrip("\ufeff"), HAIR, t.hair_prefix(rel), rel)[0]
    ET.fromstring(re.sub(r"<\?xml[^>]*>", "", text).replace('xmlns="FSMP-Validator"', ""))


def test_patch_clones_another_configs_head_shape():
    # UBE_Head_SMP.xml configures 00UBE_FemaleHead; a follower's UBE head with another shape name gets a copy of it
    src = """<system>
	<per-vertex-shape name="00UBE_FemaleHead">		<!-- NPCs/follower -->
		<weight-threshold bone="Upper Lip Center">0.01</weight-threshold>
	</per-vertex-shape>

</system>
"""
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / "UBE_Head_SMP.xml", Path(d) / "out.xml"
        a.write_text(src, encoding="utf-8")
        added, handed, _ = smpxml.patch(a, b, ["00UBE_FemaleHead", "MyFollowerHead"], template="00UBE_FemaleHead")
        text = b.read_text(encoding="utf-8")
        try:
            smpxml.patch(a, Path(d) / "x.xml", ["X"])     # the default template, FemaleHead, isn't in it
        except ValueError:
            pass
        else:
            raise AssertionError("patch should refuse a config without its template shape")
    assert added == ["MyFollowerHead"] and handed == []
    assert text.count('<per-vertex-shape name="MyFollowerHead">') == 1
    assert text.count('<per-vertex-shape name="00UBE_FemaleHead">') == 1
    assert text.count('bone="Upper Lip Center"') == 2


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
