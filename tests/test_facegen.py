"""FaceGen conversion planning (Phase 6): head-part groups and morphs.ini merging, on made-up data.

    python -I tests/test_facegen.py
"""
import os
import sys
import tempfile
import types
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hph_male_plus import facegen  # noqa: E402


def _mesh_path(p):
    p = p.replace("/", "\\").strip("\\")
    return p[7:] if p.lower().startswith("meshes\\") else p


class _G:
    """Stand-in GameFiles: find() over a dict of rel path -> Path."""
    def __init__(self, files=None):
        self.files = {k.lower(): v for k, v in (files or {}).items()}
        self.plugins = []

    def find(self, rel):
        return self.files.get(rel.lower())

    def read_any(self, rel):
        p = self.find(rel)
        return p.read_bytes() if p else None

    def read_text(self, rel):
        raw = self.read_any(rel)
        return raw.decode("utf-8") if raw is not None else ""


def _fake_tool(kids=(), orphans=(), women=()):
    headparts = types.SimpleNamespace(mesh_path=_mesh_path)
    heads = types.SimpleNamespace(CotrFit=types.SimpleNamespace(MAX_HEAD_GAP=3.0))
    hst = types.SimpleNamespace(child_heads=lambda g, info, action: (
        {k: "child" for k in kids if k in action}, {k: "orphan" for k in orphans if k in action}),
        wrong_sex_heads=lambda g, keys, female: {k: "not male" for k in keys if (k in women) != female})
    return lambda: (None, headparts, heads, hst)


def _rec(model, tri, chargen, plugin="High Poly Head.esm"):
    return {"model": model, "tris": {"tri": tri, "chargen": chargen}, "plugin": plugin}


SHARED = (r"KL\High Poly Head\MaleHead.nif", r"KL\High Poly Head\MaleHead.tri",
          r"KL\High Poly Head\MaleHeadCustomizations.tri")
RECS = {
    "00klh_maleheadnord": _rec(*SHARED),
    "00klh_maleheadbreton": _rec(*SHARED),
    "00klh_maleheadargonian": _rec(r"KL\High Poly Head\MaleHeadArgonian.nif", r"KL\High Poly Head\MaleHeadArgonian.tri",
                                   r"KL\High Poly Head\MaleHeadArgonianChargen.tri"),
}
M_HEAD = types.SimpleNamespace(mesh=types.SimpleNamespace(verts=np.zeros((4, 3))))


def _info(head, shapes=None, **kw):
    return {"head": head, "shapes": shapes or [head], "smp": [], "odd_bones": [], **kw}


def _plan(info, **fake):
    old = facegen._tool
    facegen._tool = _fake_tool(**fake)
    try:
        return facegen.plan_heads(_G(), info, RECS, M_HEAD, lambda s: None)
    finally:
        facegen._tool = old


def test_shared_head_parts_convert_together():
    info = {"a.nif": _info("00KLH_MaleHeadNord"), "b.nif": _info("00KLH_MaleHeadBreton")}
    plan = _plan(info)
    assert plan.action == {"a.nif": True, "b.nif": True}
    assert plan.groups["00klh_maleheadnord"] == plan.groups["00klh_maleheadbreton"]
    assert plan.groups["00klh_maleheadargonian"] != plan.groups["00klh_maleheadnord"]


def test_one_blocked_user_blocks_the_group():
    info = {"a.nif": _info("00KLH_MaleHeadNord"),
            "b.nif": _info("00KLH_MaleHeadBreton", odd_bones=["NPC Jaw"])}
    plan = _plan(info)
    assert plan.reason["b.nif"] == facegen.SKIP_BONES
    assert plan.action["a.nif"] is False and plan.reason["a.nif"] == facegen.SKIP_GROUP


def test_orphans_dont_block_but_children_do():
    info = {"a.nif": _info("00KLH_MaleHeadNord"), "o.nif": _info("00KLH_MaleHeadBreton")}
    plan = _plan(info, orphans=["o.nif"])
    assert plan.action["a.nif"] is True and plan.reason["o.nif"] == facegen.SKIP_ORPHAN
    plan = _plan(info, kids=["o.nif"])
    assert plan.reason["o.nif"] == facegen.SKIP_CHILD and plan.reason["a.nif"] == facegen.SKIP_GROUP


def _layout_plan(info, layouts, **fake):
    old = facegen._tool
    facegen._tool = _fake_tool(**fake)
    try:
        return facegen.plan_heads(_G(), info, RECS, M_HEAD, lambda s: None, layouts=layouts)
    finally:
        facegen._tool = old


def test_a_head_part_with_no_sex_flag_goes_by_its_npc():
    # UBE's head part is flagged neither male nor female: the NPC says whose head it is
    layouts = {"layout 11498": {"female": set(), "male": set(), "either": {"00ube_femalehead"}}}
    info = {"m.nif": _info("00UBE_FemaleHead", kind="layout 11498"),
            "w.nif": _info("00UBE_FemaleHead", kind="layout 11498")}
    plan = _layout_plan(info, layouts, women=["w.nif"])
    assert plan.action["m.nif"] is True and plan.cotr == {"m.nif": "layout 11498"}
    assert plan.reason["w.nif"] == facegen.SKIP_WOMAN_LAYOUT
    # a layout without the "either" set (an older caller) still leaves a part it doesn't know alone
    plan = _layout_plan(info, {"layout 11498": {"female": set(), "male": set()}})
    assert plan.reason["m.nif"] == facegen.SKIP_WOMAN_LAYOUT


def test_head_part_sex_from_its_flags():
    import corpus_renovatum as cr
    assert cr.part_sex_of({"female": True, "male": False}) == "female"
    assert cr.part_sex_of({"female": False, "male": True}) == "male"
    assert cr.part_sex_of({"female": False, "male": False}) == "either"
    assert cr.part_sex_of({"female": True, "male": True}) == "either"
    assert cr.part_sex_of({"female": False}) == "male"         # a record read before "male" was kept


def test_wrong_sex_heads_reads_the_npcs_winning_record():
    import corpus_renovatum as cr
    old = cr.npcs.load_winners, cr.npcs.decode
    rec = {("psyna.esp", 0x806): "w", ("ube.esp", 0x900): "m"}
    cr.npcs.load_winners = lambda plugins, wanted: {n: rec[n] for n in wanted if n in rec}
    cr.npcs.decode = lambda w: (b"", {"female": w == "w"})
    try:
        keys = [r"meshes\actors\character\facegendata\facegeom\Psyna.esp\00000806.nif",
                r"meshes\actors\character\facegendata\facegeom\UBE.esp\00000900.nif",
                r"meshes\actors\character\facegendata\facegeom\Gone.esp\00000800.nif"]
        assert cr.wrong_sex_heads(_G(), keys, True) == {keys[1]: "the NPC isn't female"}
        assert cr.wrong_sex_heads(_G(), keys, False) == {keys[0]: "the NPC isn't male"}
    finally:
        cr.npcs.load_winners, cr.npcs.decode = old


def test_a_head_using_another_shape_name_blocks():
    # a FaceGen file that carries the Nord head part's shape but isn't an HPH male head (another layout)
    info = {"a.nif": _info("00KLH_MaleHeadNord"), "x.nif": _info(None, shapes=["00KLH_MaleHeadNord"])}
    plan = _plan(info)
    assert plan.reason["x.nif"] == facegen.SKIP_NOT_HPH and plan.reason["a.nif"] == facegen.SKIP_GROUP


HAIR_SMP = r"meshes\actors\character\character assets\hair\smp\nord01m.xml"


def _hair_plan(info, hair_check, **fake):
    old = facegen._tool
    facegen._tool = _fake_tool(**fake)
    try:
        return facegen.plan_heads(_G(), info, RECS, M_HEAD, lambda s: None, hair_check=hair_check)
    finally:
        facegen._tool = old


def test_a_head_keeps_its_hairs_smp_config():
    info = {"a.nif": _info("00KLH_MaleHeadNord", smp=[HAIR_SMP]), "b.nif": _info("00KLH_MaleHeadBreton")}
    plan = _hair_plan(info, lambda rel: None)
    assert plan.action == {"a.nif": True, "b.nif": True}
    assert plan.hair == {"a.nif": HAIR_SMP}
    # without a hair check (as before), any SMP config leaves the head alone, and its group with it
    plan = _plan(info)
    assert plan.reason["a.nif"] == facegen.SKIP_SMP and plan.reason["b.nif"] == facegen.SKIP_GROUP
    assert plan.hair == {}


def test_a_hair_config_that_cant_be_kept_blocks():
    info = {"a.nif": _info("00KLH_MaleHeadNord", smp=[HAIR_SMP]), "b.nif": _info("00KLH_MaleHeadBreton"),
            "c.nif": _info("00KLH_MaleHeadArgonian", smp=[HAIR_SMP, r"meshes\other.xml"])}
    plan = _hair_plan(info, lambda rel: f"{rel} (no)")
    assert plan.reason["a.nif"] == facegen.SKIP_SMP and plan.detail["a.nif"] == f"{HAIR_SMP} (no)"
    assert plan.reason["b.nif"] == facegen.SKIP_GROUP
    plan = _hair_plan(info, lambda rel: None)
    assert plan.reason["c.nif"] == facegen.SKIP_SMP and plan.detail["c.nif"].startswith("more than one")
    assert plan.hair == {"a.nif": HAIR_SMP}


HEAD_XML = """<?xml version="1.0" encoding="UTF-8"?>
<system>
\t<bone name="Lip"/>
\t<per-vertex-shape name="MaleHead"><tag>HighPolyHead</tag></per-vertex-shape>
</system>
"""


def _hair_xml(shape):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<system>
\t<bone-default><mass>0.1</mass></bone-default>
\t<bone name="Hair B1"/>
\t<per-triangle-shape name="{shape}"><tag>hair</tag></per-triangle-shape>
</system>
"""


def test_hair_checker():
    import corpus_renovatum
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "head.xml").write_text(HEAD_XML, encoding="utf-8")
        (d / "hair.xml").write_text(_hair_xml("HairMaleNord01"), encoding="utf-8")
        (d / "bad.xml").write_text(_hair_xml("00KLH_MaleHeadNord"), encoding="utf-8")
        (d / "lip.xml").write_text(_hair_xml("HairX").replace("Hair B1", "Lip"), encoding="utf-8")
        g = _G({"hair.xml": d / "hair.xml", "bad.xml": d / "bad.xml", "lip.xml": d / "lip.xml"})
        info = {"a.nif": _info("00KLH_MaleHeadNord")}
        recs = {"00klh_maleheadnord": {**RECS["00klh_maleheadnord"], "type": "face"}}
        old = facegen._tool
        facegen._tool = lambda: (None, None, None, corpus_renovatum)
        try:
            for head_xml in (None, d / "head.xml"):         # without and with physics
                check = facegen._hair_checker(g, info, recs, head_xml)
                assert check("hair.xml") is None
                assert "configures a head shape" in check("bad.xml")
                assert "isn't in the load order" in check("gone.xml")
            # with physics, a hair simulating one of HP_Head's bones can't share its file; on its own it can stay
            assert facegen._hair_checker(g, info, recs, d / "head.xml")("lip.xml")
            assert facegen._hair_checker(g, info, recs)("lip.xml") is None
        finally:
            facegen._tool = old


def test_male_merged_configs_go_apart_from_the_womens():
    import corpus_renovatum
    a = corpus_renovatum.merged_pointer(HAIR_SMP, facegen.HAIR_DIR)
    assert a.startswith(facegen.HAIR_DIR + "\\") and facegen.HAIR_DIR != corpus_renovatum.HAIR_DIR
    assert os.path.basename(a) == os.path.basename(corpus_renovatum.merged_pointer(HAIR_SMP))


def test_morphs_ini_merge_keeps_existing_lines():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        head = d / "out"
        for rel in [facegen.build.MALE_NIF, *facegen.TRI_FOR_KIND.values()]:
            (head / rel).parent.mkdir(parents=True, exist_ok=True)
            (head / rel).write_bytes(b"x")
        existing = d / "existing_morphs.ini"
        existing.write_text("extension = Other\\Thing.tri, Other\\Pack.tri\r\n"
                            "extension = KL\\High Poly Head\\maleheadcustomizations.tri, KL\\malehead_cme.tri\r\n",
                            encoding="utf-8")
        rel = rf"{facegen.FACEGENMORPHS}\High Poly Head.esm\morphs.ini"
        plan = facegen.Plan({}, groups={e: ("g" if e != "00klh_maleheadargonian" else "h") for e in RECS})
        old = facegen._tool
        facegen._tool = _fake_tool()
        try:
            r = facegen.write_head_parts(_G({rel: existing}), head, {"g"}, plan, RECS, [r"HPHP\malehead_cme.tri"])
        finally:
            facegen._tool = old
        assert r["head parts"] == 2 and r["files"] == 3          # one shared model + 2 TRIs (no race TRI listed)
        text = (head / rel).read_text(encoding="utf-8")
        assert "extension = Other\\Thing.tri, Other\\Pack.tri" in text
        assert "extension = KL\\High Poly Head\\MaleHeadCustomizations.tri, HPHP\\malehead_cme.tri" in text
        assert not (head / "meshes" / r"KL\High Poly Head\MaleHeadArgonian.nif").exists()
        # HPH's own line for the same chargen TRI (packs for HPH's 3598-vertex mesh) is commented out
        assert ("# Replaced by Corpus Renovatum (men): extension = KL\\High Poly Head\\maleheadcustomizations.tri, "
                "KL\\malehead_cme.tri") in text.splitlines()


def test_vanilla_heads_leave_the_hph_plan():
    info = {"a.nif": _info("00KLH_MaleHeadNord", kind=facegen.KIND_HPH),
            "v.nif": _info("MaleHeadNord", kind=facegen.KIND_VANILLA)}
    plan = _plan(info)
    assert plan.action["a.nif"] is True
    assert plan.action["v.nif"] is False and plan.reason["v.nif"] == facegen.SKIP_VANILLA


def test_facegen_npc_from_path():
    assert facegen._facegen_npc(r"meshes\actors\character\facegendata\facegeom\skyrim.esm\0001327d.nif") == \
        ("skyrim.esm", 0x1327D)
    assert facegen._facegen_npc(r"meshes\x\notanid.nif") is None


def test_npc_plugins_are_named_apart_from_the_hph_tools():
    # the women's side writes 'HPHP Female Heads - <plugin>.esp'; ours must never replace those
    assert facegen.NPC_PLUGIN.format(stem="Skyrim") == "HPHP Male Heads - Skyrim.esp"
    import corpus_renovatum
    assert corpus_renovatum.NPC_PLUGIN_PREFIX + "Skyrim.esp" != facegen.NPC_PLUGIN.format(stem="Skyrim")
    assert facegen.HPHP_MALE_PART["key"] == ("hphp male.esp", 0x800)


def test_male_smp_round_trips():
    from hph_male_plus import smp
    eye = np.eye(4)
    shifted = eye.copy()
    shifted[:3, 3] = (0.5, 1.0, -0.25)
    ms = smp.MaleSMP(["NPC Head [Head]", "Upper Lip Center"], np.array([[1.0, 0.0], [0.3, 0.7]]),
                     {"NPC Head [Head]": eye, "Upper Lip Center": shifted},
                     [("Pre Mouth Center", "NPC Head [Head]", shifted)], {})
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "smp.npz"
        ms.save(path)
        back = smp.MaleSMP.load(path)
    assert back.bones == ms.bones and back.smp_string == smp.MALE_XML_REL
    assert np.allclose(back.s2b["Upper Lip Center"], shifted)
    assert back.nodes[0][:2] == ("Pre Mouth Center", "NPC Head [Head]")
    assert back.weights() == {"NPC Head [Head]": [(0, 1.0), (1, 0.3)], "Upper Lip Center": [(1, 0.7)]}


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
