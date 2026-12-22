"""Translation (gettext, domain "corpus_translatum"), the same scheme as Corpus Renovatum and Corpus Integrum (i18n.py).

Everything a user reads goes through tr("Whole sentence with {names}.").format(...) or trn("one", "many", n);
text is never built from pieces, and nothing the tool parses, compares or stores is translated. A translation is
locale/<language>/LC_MESSAGES/corpus_translatum.mo, made from locale/corpus_translatum.pot (python -I pot_extract.py rewrites it).
Without a translation everything reads in English.
"""
import gettext
import locale
import os
import sys
from pathlib import Path

DOMAIN = "corpus_translatum"


def _folder():
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
    return base / "locale"


def _languages():
    for key in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(key):
            return [x for x in os.environ[key].split(":") if x]
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(85)
        if ctypes.windll.kernel32.GetUserDefaultLocaleName(buf, 85):
            code = buf.value.replace("-", "_")
            return [code, code.split("_")[0]]
    except Exception:  # noqa: BLE001 (not Windows)
        pass
    code = (locale.getlocale()[0] or "") if hasattr(locale, "getlocale") else ""
    return [code, code.split("_")[0]] if code else []


_t = gettext.translation(DOMAIN, _folder(), languages=_languages() or None, fallback=True)


def tr(text):
    return _t.gettext(text)


def trn(one, many, n):
    return _t.ngettext(one, many, n)


def noop(text):
    return text
