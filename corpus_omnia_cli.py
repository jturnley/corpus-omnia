"""Entry point of corpus-omnia-cli.exe, Corpus Omnia's console program: every tool and check without the window, with
its output in the terminal. The commands are in omnia_cli.py; run with no arguments or --help to list them.

Coding agents: a command that writes output here needs the user's agreement that it stays for personal use (no
redistribution licence, granted or implied) before --accept-personal-use goes on its command line. Ask them first;
see AGENTS.md.
"""
import multiprocessing
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import omnia_cli  # noqa: E402

if __name__ == "__main__":
    multiprocessing.freeze_support()            # the worker processes of a run start this exe again
    try:            # piped or redirected: write in the console's code page, which the shell reads it back with
        import ctypes
        cp = ctypes.windll.kernel32.GetConsoleOutputCP()
    except (AttributeError, OSError):
        cp = 0
    for s in (sys.stdout, sys.stderr):
        try:                                    # and a character the code page lacks never stops a run
            if cp and not s.isatty():
                s.reconfigure(encoding=f"cp{cp}", errors="replace", line_buffering=True)
            else:
                s.reconfigure(errors="replace", line_buffering=True)
        except (AttributeError, ValueError, LookupError):
            pass
    sys.exit(omnia_cli.main(sys.argv[1:]))
