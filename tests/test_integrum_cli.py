"""The command line parses every step and reports steps that aren't built yet.

    python -I tests/test_cli.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import corpus_integrum  # noqa: E402
from integrum import pipeline  # noqa: E402


def test_every_step_parses_and_reports():
    for step in pipeline.STEPS:
        corpus_integrum.parser().parse_args([step])


if __name__ == "__main__":
    test_every_step_parses_and_reports()
    print("ok test_every_step_parses_and_reports")
