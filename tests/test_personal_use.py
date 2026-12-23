"""Every command that makes output runs only with --accept-personal-use; the ones that make nothing don't ask for it.

    python -I tests/test_personal_use.py
"""
import contextlib
import io
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import corpus_integrum  # noqa: E402
import corpus_renovatum  # noqa: E402
import omnia_cli  # noqa: E402
import personal_use  # noqa: E402
from hph_male_plus import cli as male  # noqa: E402

_LOCAL = tempfile.TemporaryDirectory()
os.environ["LOCALAPPDATA"] = _LOCAL.name          # never this PC's own preset list ("ube choose" reads it)


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = omnia_cli.main(argv)
    return rc, out.getvalue(), err.getvalue()


def refused(err):
    return personal_use.FLAG in err and "personal use only" in err


def test_women_need_the_flag():
    with tempfile.TemporaryDirectory() as d:
        for mode in ("smp", "hphp", "both"):
            rc, _, err = run([mode, "--data", d])
            assert rc == 1 and refused(err), (mode, rc, err)
    assert corpus_renovatum.parse_args(["both", "--data", "D", personal_use.FLAG]).accept_personal_use
    assert not corpus_renovatum.parse_args(["both", "--data", "D"]).accept_personal_use


def test_men_need_the_flag():
    with tempfile.TemporaryDirectory() as d:
        rc, _, err = run(["men", "--data", d])
        assert rc == 2 and refused(err), (rc, err)
        rc, _, err = run(["men", "--data", d, personal_use.FLAG])      # past the check: no Skyrim.esm there
        assert rc == 2 and not refused(err) and "Skyrim.esm" in err, (rc, err)


def test_every_integrum_step_needs_the_flag_but_mods():
    from integrum.pipeline import ORDER
    with tempfile.TemporaryDirectory() as d:
        for step in ORDER:
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                rc = corpus_integrum.main([step, "--work", d])
            assert rc == 2 and refused(err.getvalue()), (step, rc, err.getvalue())
        rc, _, err = run(["integrum", "all", "--data", d])
        assert rc == 2 and refused(err)
    assert not hasattr(corpus_integrum.parser().parse_args(["mods"]), "accept_personal_use")


def test_neck_needs_the_flag():
    with tempfile.TemporaryDirectory() as d:
        rc, _, err = run(["neck", "--data", d])
        assert rc == 1 and refused(err), (rc, err)
        rc, _, err = run(["neck", "--data", d, personal_use.FLAG])     # past the check: no Skyrim.esm there
        assert rc == 1 and not refused(err), (rc, err)


def test_brightness_needs_the_flag():
    with tempfile.TemporaryDirectory() as d:
        rc, _, err = run(["brightness", "--data", d])
        assert rc == 1 and refused(err), (rc, err)
        rc, _, err = run(["brightness", "--data", d, personal_use.FLAG])
        assert rc == 1 and not refused(err), (rc, err)


def test_oldheads_needs_the_flag():
    with tempfile.TemporaryDirectory() as d:
        rc, _, err = run(["oldheads", "--data", d])
        assert rc == 1 and refused(err), (rc, err)
        rc, _, err = run(["oldheads", "--data", d, personal_use.FLAG])
        assert rc == 1 and not refused(err), (rc, err)


def test_ube_steps_need_the_flag():
    for cmd in (["ube", "presets"], ["ube-presets"], ["ube", "heads"]):
        with tempfile.TemporaryDirectory() as d:
            rc, _, err = run([*cmd, "--data", d])
            assert rc == 1 and refused(err), (cmd, rc, err)
            rc, _, err = run([*cmd, "--data", d, personal_use.FLAG])
            assert rc == 1 and not refused(err), (cmd, rc, err)


def test_morphs_passes_the_flag_on():
    seen, real = [], corpus_renovatum.main
    corpus_renovatum.main = lambda argv: seen.append(argv)
    try:
        run(["morphs", "--mo2", "M", personal_use.FLAG])
        run(["morphs", "--mo2", "M"])
    finally:
        corpus_renovatum.main = real
    assert personal_use.FLAG in seen[0] and personal_use.FLAG not in seen[1]


def test_commands_that_make_nothing_dont_ask():
    rc, out, _ = run(["--help"])
    assert rc == 0 and personal_use.FLAG in out
    with tempfile.TemporaryDirectory() as d:
        rc, _, err = run(["check", "--data", d])
        assert not refused(err)
        rc, _, err = run(["ube", "choose", "--data", d])     # lists presets, writes only the list
        assert not refused(err)
    for parser in (male.build_parser(),):
        assert personal_use.FLAG in parser.format_help()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
