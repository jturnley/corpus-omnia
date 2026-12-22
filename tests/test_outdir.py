"""The shared output (outdir.py): each side removes only its own files, morphs.ini blocks and ini line edits.

    python -I tests/test_outdir.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import outdir  # noqa: E402

INI = r"meshes\actors\character\facegenmorphs\Some.esp\morphs.ini"
MFEE = r"SKSE\Plugins\MuFacialExpressionExtended\PPA.ini"


def _write(out, rel, text="x"):
    p = Path(out) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _run(out, side, files, ini_lines=None, edits=None, base_ini="", mfee_base="a\nb\nc\n"):
    before = outdir.claim(out, side)
    for f in files:
        _write(out, f, side)
    if ini_lines:
        outdir.write_block(out, INI, base_ini, side, outdir.HEADERS[side] + ": test", ini_lines)
    if edits:
        outdir.write_edits(out, MFEE, mfee_base, side, edits)
    outdir.record(out, side, before)


def test_sides_keep_each_others_files():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / outdir.DEFAULT_NAME
        _run(out, "women", ["meshes/w1.nif", "meshes/shared/w2.tri"], ["extension = w"], {0: "A-women"})
        _run(out, "men", ["meshes/m1.nif", "HPHP Male.esp"], ["extension = m"], {2: None})
        assert (out / "meshes/w1.nif").is_file() and (out / "meshes/m1.nif").is_file()
        ini = (out / INI).read_bytes().decode("utf-8")
        assert "extension = w" in ini and "extension = m" in ini
        assert (out / MFEE).read_text(encoding="utf-8").splitlines() == ["A-women", "b"]
        w = set((out / outdir.MANIFESTS["women"]).read_text(encoding="utf-8").split())
        m = set((out / outdir.MANIFESTS["men"]).read_text(encoding="utf-8").split())
        assert not (w & m), w & m
        assert not any("morphs.ini" in x or "PPA.ini" in x for x in w | m)

        # women again, now writing fewer files: their old ones go, the men's stay
        _run(out, "women", ["meshes/w1.nif"], ["extension = w2"], {1: "B-women"})
        assert not (out / "meshes/shared/w2.tri").exists() and not (out / "meshes/shared").exists()
        assert (out / "meshes/m1.nif").is_file() and (out / "HPHP Male.esp").is_file()
        ini = (out / INI).read_bytes().decode("utf-8")
        assert "extension = w2" in ini and "extension = m" in ini and "extension = w\r" not in ini
        assert (out / MFEE).read_text(encoding="utf-8").splitlines() == ["a", "B-women"]

        # men again with no ini lines or edits: their block and edit go, the women's stay
        _run(out, "men", ["meshes/m1.nif"])
        ini = (out / INI).read_bytes().decode("utf-8")
        assert "extension = m" not in ini and "extension = w2" in ini
        assert (out / MFEE).read_text(encoding="utf-8").splitlines() == ["a", "B-women", "c"]
        assert not (out / "HPHP Male.esp").exists()

        # women with nothing: shared files that only they held are removed
        _run(out, "women", [])
        assert not (out / INI).exists() and not (out / MFEE).exists()
        assert (out / "meshes/m1.nif").is_file()


def test_load_order_lines_kept():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        _run(out, "men", [], ["extension = male"], base_ini="[Head]\r\nextension = mine\r\n")
        _run(out, "women", [], ["extension = w"], base_ini="[Head]\r\nextension = mine\r\n")
        text = (out / INI).read_bytes().decode("utf-8")
        assert text.startswith("[Head]\r\nextension = mine\r\n")
        assert text.index("extension = w") < text.index("extension = male")


def test_load_order_lines_for_a_rebuilt_tri_are_replaced_and_put_back():
    base = "extension = KL\\FemaleChargen.tri, KL\\f_cme.tri\r\nextension = KL\\MaleChargen.tri, KL\\m_cme.tri\r\n"
    female = "extension = kl\\femalechargen.tri, HPHP\\f_cme.tri"          # case differs from the load order's
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        _run(out, "women", [], [female], base_ini=base)
        _run(out, "men", [], ["extension = KL\\MaleChargen.tri, HPHP\\m_cme.tri"], base_ini=base)
        lines = (out / INI).read_bytes().decode("utf-8").splitlines()
        assert lines[:2] == [outdir.REPLACED["women"] + "extension = KL\\FemaleChargen.tri, KL\\f_cme.tri",
                             outdir.REPLACED["men"] + "extension = KL\\MaleChargen.tri, KL\\m_cme.tri"]
        assert female in lines
        _run(out, "women", [], [female], base_ini=base)                  # a re-run marks the line once, not twice
        assert (out / INI).read_bytes().decode("utf-8").count(outdir.REPLACED["women"]) == 1
        _run(out, "men", [])                                             # the men's block goes: their line is back
        lines = (out / INI).read_bytes().decode("utf-8").splitlines()
        assert "extension = KL\\MaleChargen.tri, KL\\m_cme.tri" in lines and female in lines
        assert not any(outdir.REPLACED["men"] in l for l in lines)


def test_refuses_other_folders():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        _write(out, "something.esp")
        try:
            outdir.claim(out, "men")
        except outdir.NotOurFolder:
            pass
        else:
            raise AssertionError("a folder with other files must be refused")
        assert (out / "something.esp").is_file()


def test_a_real_run_may_follow_a_dry_run():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "out"
        out.mkdir()
        report = out / outdir.REPORTS["women"]
        report.write_text("dry run", encoding="utf-8")
        before = outdir.claim(out, "women")             # the dry run left its report and no marker
        assert not report.exists()
        report.write_text("real run", encoding="utf-8")
        outdir.record(out, "women", before)
        assert report.name in (out / outdir.MANIFESTS["women"]).read_text(encoding="utf-8")
        mixed = Path(d) / "mixed"
        mixed.mkdir()
        (mixed / report.name).write_text("x", encoding="utf-8")
        (mixed / "someone.esp").write_text("x", encoding="utf-8")
        try:
            outdir.claim(mixed, "women")                # other files beside a report: not ours
            raise AssertionError("claimed a folder with someone else's files")
        except outdir.NotOurFolder:
            pass


def test_old_womens_output_replaced_whole():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        _write(out, outdir.MARKERS["women"], "1.x")
        _write(out, "meshes/old.nif")
        outdir.claim(out, "women")
        assert not (out / "meshes").exists()


def test_output_of_the_2x_tool_is_read_and_renamed():
    """An output written as the HPH SMP Head Tool (2.x): old stamp, manifest and cache, old morphs.ini headers and
    commented-out lines. It's still ours, its files get the new names, and a re-run takes back exactly its own."""
    base = "extension = KL\\FemaleChargen.tri, KL\\f_cme.tri"
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "HPHP_Tool_Output"
        _write(out, "hph_smp_tool.stamp", "2.x")
        _write(out, "hph_smp_tool_files.txt", "meshes\\w_old.nif\n")
        _write(out, "hph_smp_tool_cache.json", "{}")
        _write(out, "meshes/w_old.nif")
        _write(out, INI, "# Replaced by hph_smp_tool.py: " + base + "\r\n\r\n"
               "# Added by hph_smp_tool.py: HPH+ expression morphs\r\nextension = kl\\femalechargen.tri, HPHP\\f.tri\r\n")
        assert outdir.is_ours(out)
        _run(out, "men", ["meshes/m1.nif"], ["extension = m"])            # the other side runs first: keeps hers
        assert (out / "meshes/w_old.nif").is_file()
        assert (out / outdir.MARKERS["women"]).is_file() and (out / outdir.CACHES["women"]).is_file()
        assert not (out / "hph_smp_tool.stamp").exists() and not (out / "hph_smp_tool_cache.json").exists()
        _run(out, "women", ["meshes/w1.nif"])                            # her re-run with no ini lines this time
        assert not (out / "meshes/w_old.nif").exists() and (out / "meshes/w1.nif").is_file()
        lines = (out / INI).read_bytes().decode("utf-8").splitlines()
        assert base in lines, "the line the 2.x tool commented out is back"
        assert not any("hph_smp_tool.py" in l for l in lines)
        assert lines[-2:] == [outdir.HEADERS["men"] + ": test", "extension = m"]


def test_ube_heads_and_renovatums_never_share_a_folder():
    import corpus_renovatum as reno

    def refused(out, target):
        try:
            reno.check_target(out, target)
        except reno.ToolError:
            return True
        return False
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assert refused(d / outdir.DEFAULT_NAME, "ube") and refused(d / outdir.UBE_HEADS_NAME, "hphp")
        assert not refused(d / outdir.DEFAULT_NAME, "hphp") and not refused(d / outdir.UBE_HEADS_NAME, "ube")
        out = d / "renamed"
        assert not refused(out, "ube") and not refused(out, "hphp")         # a new folder
        outdir.claim(out, "women")
        assert refused(out, "ube") and not refused(out, "hphp")
        with open(out / reno.STAMP, "a", encoding="utf-8") as f:
            f.write(reno.UBE_STAMP)
        assert refused(out, "hphp") and not refused(out, "ube")


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
