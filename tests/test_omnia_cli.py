"""Corpus Omnia's command line: every command is reachable, passes its options on unchanged, and ends with the right
exit code.

    python -I tests/test_omnia_cli.py
"""
import contextlib
import io
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import omnia_cli  # noqa: E402


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = omnia_cli.main(argv)
    return rc, out.getvalue(), err.getvalue()


def test_help_and_version():
    for argv in ([], ["--help"], ["help"]):
        rc, out, _ = run(argv)
        assert rc == 0 and "find-game" in out and "integrum <step>" in out
    rc, out, _ = run(["--version"])
    assert rc == 0 and "Corpus Omnia" in out


def test_unknown_command():
    rc, _, err = run(["bogus"])
    assert rc == 2 and "bogus" in err


def test_every_command_has_help():
    for cmd in (["smp"], ["hphp"], ["both"], ["men"], ["morphs"], ["neck"], ["brightness"], ["oldheads"],
                ["ube-presets"], ["translatum", "presets"], ["translatum", "heads"], ["check"], ["find-game"], ["integrum"],
                ["integrum", "survey"], ["integrum", "bake"]):
        rc, out, _ = run([*cmd, "--help"])
        assert rc == 0 and "usage: corpus-omnia-cli" in out, cmd


def test_translatum_lists_its_steps():
    rc, out, _ = run(["translatum", "--help"])
    assert rc == 0 and "corpus-omnia-cli translatum" in out and "presets" in out
    rc, _, err = run(["translatum", "bogus"])
    assert rc == 2 and "bogus" in err


def test_wrong_arguments():
    rc, _, err = run(["men"])                    # --mo2 or --data is required
    assert rc == 2 and "--mo2" in err
    rc, _, _ = run(["check", "--mo2", "x", "--data", "y"])
    assert rc == 2


def test_women_and_morphs_pass_their_options_on():
    import corpus_renovatum as tool
    seen, real = [], tool.main
    tool.main = lambda argv: seen.append(argv)
    try:
        assert run(["both", "--data", "D", "--out", "O", "--vanilla"])[0] == 0
        assert run(["morphs", "--mo2", "M", "--profile", "P"])[0] == 0
    finally:
        tool.main = real
    assert seen[0] == ["both", "--data", "D", "--out", "O", "--vanilla"]
    assert seen[1] == ["both", "--mo2", "M", "--morphs-only", "--profile", "P"]


def test_tool_errors_end_with_code_1():
    import corpus_renovatum as tool
    real = tool.main

    def fail(argv):
        raise tool.MissingRequirement("High Poly Head+ is required.")
    tool.main = fail
    try:
        rc, _, err = run(["hphp", "--data", "D"])
    finally:
        tool.main = real
    assert rc == 1 and "High Poly Head+ is required." in err


def test_check_on_a_folder_without_the_game():
    with tempfile.TemporaryDirectory() as d:
        rc, out, _ = run(["check", "--data", d])
    assert rc == 1 and "Skyrim.esm" in out


def test_find_game_lists_the_installs():
    import gamelocate
    real_find, real_describe = gamelocate.find_games, gamelocate.describe
    gamelocate.find_games = lambda: [("steam", Path(r"C:\Steam\Data")), ("gog", Path(r"C:\GOG\Data"))]
    gamelocate.describe = lambda data: {"vortex": False, "plugins_found": True}
    try:
        rc, out, _ = run(["find-game"])
        assert rc == 0 and r"C:\Steam\Data" in out and r"C:\GOG\Data" in out and "2" in out
        gamelocate.find_games = lambda: []
        assert run(["find-game"])[0] == 1
    finally:
        gamelocate.find_games, gamelocate.describe = real_find, real_describe


def test_integrum_runs_several_steps_in_order_with_their_own_options():
    import corpus_integrum
    seen, real = [], corpus_integrum.main
    corpus_integrum.main = lambda argv: seen.append(argv) or (1 if argv[0] == "bake" else 0)
    try:
        rc, out, _ = run(["integrum", "mapping", "model", "--mo2", "M", "--corpus", "c.toml",
                          "--keep-variance", "0.9", "--count", "5"])
        assert rc == 0 and "Step 1 of 2" in out
        assert seen == [["model", "--mo2", "M", "--corpus", "c.toml", "--keep-variance", "0.9"],
                        ["mapping", "--mo2", "M", "--corpus", "c.toml"]]
        seen.clear()
        rc, _, _ = run(["integrum", "all", "--data", "D", "--remake-corpus-npcs", "--style=blend"])
        assert rc == 1                                        # bake failed: check isn't run
        assert [a[0] for a in seen] == ["corpus", "vanilla", "model", "mapping", "survey", "generate", "bake"]
        assert seen[5] == ["generate", "--data", "D", "--remake-corpus-npcs", "--style=blend"]
        assert seen[0] == ["corpus", "--data", "D"]
        seen.clear()
        run(["integrum", "survey", "--mo2", "M", "--count", "5"])
        assert seen == [["survey", "--mo2", "M", "--count", "5"]]   # one step: passed on as given
    finally:
        corpus_integrum.main = real


def test_the_game_is_guessed_from_where_corpus_omnia_is_installed():
    import corpus_renovatum as tool
    import gamelocate
    seen, real_main, real_guess = [], tool.main, gamelocate.guess_source
    tool.main = lambda argv: seen.append(argv)
    try:
        gamelocate.guess_source = lambda: ("vortex", Path(r"C:\Game\Data"))
        rc, out, _ = run(["hphp", "--vanilla"])
        assert rc == 0 and seen[-1] == ["hphp", "--vanilla", "--data", r"C:\Game\Data"] and r"C:\Game\Data" in out
        run(["both", "--mo2", "M"])
        assert seen[-1] == ["both", "--mo2", "M"]               # a source given is kept
        gamelocate.guess_source = lambda: None
        assert run(["men"])[0] == 2                              # nothing to guess: --mo2 or --data is needed
    finally:
        tool.main, gamelocate.guess_source = real_main, real_guess


def test_guess_source_walks_up_from_the_install():
    import gamelocate
    with tempfile.TemporaryDirectory() as d:
        mo2 = Path(d) / "MO2"
        exe_dir = mo2 / "mods" / "Corpus Omnia" / "Corpus Omnia"
        exe_dir.mkdir(parents=True)
        (mo2 / "ModOrganizer.ini").write_text("", encoding="utf-8")
        assert gamelocate.guess_source(exe_dir) == ("mo2", mo2)
        data = Path(d) / "Game" / "Data"
        (data / "Corpus Omnia").mkdir(parents=True)
        (data / "Skyrim.esm").write_bytes(b"")
        assert gamelocate.guess_source(data / "Corpus Omnia") == ("data", data)
        (data / "vortex.deployment.json").write_text("{}", encoding="utf-8")
        assert gamelocate.guess_source(data / "Corpus Omnia") == ("vortex", data)
        assert gamelocate.guess_source(Path(d)) is None


def test_default_output_matches_the_window():
    import outdir
    assert outdir.default_output(r"D:\MO2\mods", "X") == Path(r"D:\MO2\mods\X")
    assert outdir.default_output(None, "X") == outdir.documents() / "Corpus Omnia" / "X"


def test_a_step_that_stops_says_why():
    rc, out, err = run(["integrum", "model", "--min-group-size", "5", "--work", "nowhere", "--accept-personal-use"])
    assert rc == 1 and "--min-group-size must be 10 or more." in err, (rc, out, err)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
