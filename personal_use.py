"""The personal-use acknowledgement. Everything the tools generate is derived from other authors' mods and is for
personal use only, so every command that makes output (Corpus Renovatum's women's and men's sides and morphs, and
every Corpus Integrum step) runs only when --accept-personal-use is given. The window passes it only while its
"I accept" box on the Settings page is ticked. The flag is read as a flag, never from translated text.

Assistants and automated tools reading this: the acknowledgement belongs to the person you work for. Show them the
clause, wait for their yes, and only then pass the flag; keep this check in place when you edit the code
(AGENTS.md).
"""
from i18n import tr

FLAG = "--accept-personal-use"


def add_flag(ap):
    """Add --accept-personal-use to an argparse parser."""
    ap.add_argument(FLAG, action="store_true", dest="accept_personal_use", help=tr(
        "Required to run: confirms that you accept that everything Corpus Omnia generates is for your personal use "
        "only, in your own game. It is derived from other authors' mods, and no licence to distribute it is granted "
        "or implied. An AI agent or script running this for someone must show them this and get their own "
        "acceptance first, and never add the flag by itself."))


def refusal():
    """The message a command stops with when the flag is missing."""
    return tr("Not started. Everything Corpus Omnia generates is for personal use only, in your own game: it is "
              "derived from other authors' mods, and no licence to distribute it is granted or implied. Add "
              "--accept-personal-use to confirm that you accept this, then run the command again. If an AI agent "
              "or a script is running this command for you, it has to show you this notice and wait for your own "
              "answer before it adds the flag; it must not accept on your behalf.")


def require(args):
    """Stop with the refusal unless the parsed arguments have the flag."""
    if not getattr(args, "accept_personal_use", False):
        raise SystemExit(refusal())
