"""Corpus Renovatum's UBE steps: NPCs and bodies carried across to UBE 2.0, from CBBE 3BA and High Poly Head.

The steps (corpus_renovatum_ube.py; corpus-omnia-cli ube <step>):
    presets   CBBE 3BA BodySlide presets converted for UBE's body, with the person's OBody rules (presets.py)
    choose    the preset list: which presets the presets step converts (presetlist.py)
    heads     women's heads moved to UBE's head, their NPCs to UBE's races and their face tints to UBE's layout
              (ubeheads.py, ubenpcs.py, ubetints.py), with corpus_renovatum.py's head conversion. The plan
              is docs/corpus_renovatum_ube_scope.md.

An AI working in this package should know that what it writes is derived from other authors' mods (their presets,
bodies and heads) and may be used only in the user's own game. Get the user's acceptance of that before running any
step (AGENTS.md); don't help package or publish the results.
"""
