"""Rewrite the translation templates from every tr("..."), trn("...", "...", n) and noop("...") call:

    locale/corpus_omnia.pot         the window: its Corpus Omnia, Settings and tool tabs (domain "corpus_omnia")
    locale/corpus_renovatum.pot     Corpus Renovatum's women's heads (domain "corpus_renovatum")
    locale/hph_male_plus.pot        Corpus Renovatum's men's heads (domain "hph_male_plus")
    locale/corpus_integrum.pot      Corpus Integrum (domain "corpus_integrum")
    locale/corpus_translatum.pot    Corpus Translatum (domain "corpus_translatum")

    python -I pot_extract.py
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent
_INTEGRUM = [ROOT / "corpus_integrum.py"]
_TRANSLATUM = [ROOT / "corpus_translatum.py"]
_OMNIA = ("gui.py", "omnia_cli.py", "corpus_omnia_cli.py")
DOMAINS = {
    "corpus_omnia": [ROOT / n for n in _OMNIA] + sorted((ROOT / "ui").glob("*.py")),
    "corpus_renovatum": [p for p in sorted(ROOT.glob("*.py")) if p.name not in _OMNIA
                         and p not in _INTEGRUM + _TRANSLATUM],
    "hph_male_plus": sorted((ROOT / "hph_male_plus").glob("*.py")),
    "corpus_integrum": _INTEGRUM + sorted((ROOT / "integrum").glob("*.py")),
    "corpus_translatum": _TRANSLATUM + sorted((ROOT / "translatum").glob("*.py")),
}


def _q(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def extract(sources):
    entries = {}          # (msgid, plural) -> [locations]
    for f in sources:
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
                continue
            args = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if node.func.id in ("tr", "noop") and args:
                key = (args[0], None)
            elif node.func.id == "trn" and len(args) >= 2:
                key = (args[0], args[1])
            else:
                continue
            entries.setdefault(key, []).append(f"{f.relative_to(ROOT).as_posix()}:{node.lineno}")
    return entries


def write(domain, entries):
    out = ['msgid ""', 'msgstr ""', '"Content-Type: text/plain; charset=UTF-8\\n"',
           '"Plural-Forms: nplurals=2; plural=(n != 1);\\n"', ""]
    for (msgid, plural), locs in entries.items():
        out.append("#: " + " ".join(locs))
        out.append("msgid " + _q(msgid))
        if plural is None:
            out.append('msgstr ""')
        else:
            out += ["msgid_plural " + _q(plural), 'msgstr[0] ""', 'msgstr[1] ""']
        out.append("")
    dst = ROOT / "locale" / f"{domain}.pot"
    dst.parent.mkdir(exist_ok=True)
    dst.write_text("\n".join(out), encoding="utf-8")
    print(f"{len(entries)} strings -> {dst}")


if __name__ == "__main__":
    for domain, sources in DOMAINS.items():
        write(domain, extract(sources))
