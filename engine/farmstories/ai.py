"""AI in Farm Stories: one switch for the whole farm, and the farmer's own Claude API key.

- The switch (farm_meta 'ai', 'on' or 'off'; on when never chosen, as before it existed) turns every AI feature on or
  off together: the planner, the farm story, certification ideas, reading papers, the Planner's helper, and the
  journal reader. Off, each says to turn AI on in Settings first; nothing is sent to Claude or the computer model.
- Each farmer brings their own Claude API key. It is kept on the computer where the farm lives, in the farmer's own
  config folder (~/.config/farmstories/claude-api-key on a Mac or Linux, %APPDATA%\\Farm Stories on Windows), readable
  only by them: never in the farm file, its backups, copies or phones. Without one, the ANTHROPIC_API_KEY environment
  variable or an `ant auth login` sign-in on that computer is used, as before.
"""
from __future__ import annotations

import os
import sqlite3
from typing import Any, Dict, Optional

from . import places as _places


class AiOff(Exception):
    """AI is switched off for this farm."""


OFF_WORDS = "AI is turned off for this farm. Turn it on in Settings › AI to use this."


def on(con: sqlite3.Connection) -> bool:
    r = con.execute("SELECT value FROM farm_meta WHERE key='ai'").fetchone()
    return not r or r[0] != "off"


def set_on(con: sqlite3.Connection, yes: bool) -> bool:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('ai', ?)", ("on" if yes else "off",))
    con.commit()
    return yes


def require(con: sqlite3.Connection) -> None:
    """Raise the plain-words 'turn AI on first' error when AI is off."""
    if not on(con):
        from . import journal as _journal
        raise _journal.ReaderUnavailable(OFF_WORDS)


# ------------------------------------------------------------------ the API key
def key_file(home: Optional[str] = None) -> str:
    d = os.environ.get("FARMSTORIES_KEYDIR") or _places.private_dir(".config/farmstories", home)
    return os.path.join(d, "claude-api-key")


def _saved(home: Optional[str] = None) -> str:
    try:
        with open(key_file(home), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def api_key(home: Optional[str] = None) -> str:
    """The key to use: the one saved in Settings, else ANTHROPIC_API_KEY ('' = let the library find a sign-in)."""
    return _saved(home) or os.environ.get("ANTHROPIC_API_KEY", "").strip()


def _tail(k: str) -> str:
    return k[-4:] if len(k) >= 12 else ""


def signin_dir(home: Optional[str] = None) -> str:
    """Where `ant auth login` keeps its sign-in (ANTHROPIC_CONFIG_DIR, else ~/.config/anthropic)."""
    return os.environ.get("ANTHROPIC_CONFIG_DIR") or os.path.join(home or os.path.expanduser("~"), ".config", "anthropic")


def signed_in(home: Optional[str] = None) -> bool:
    """Whether this computer has a Claude sign-in from `ant auth login`. Only looks for the file; never reads it."""
    d = signin_dir(home)
    try:
        with open(os.path.join(d, "active_config"), encoding="utf-8") as f:
            name = f.read().strip() or "default"
    except OSError:
        name = "default"
    if not all(c.isalnum() or c in "-_." for c in name):
        return False
    return os.path.isfile(os.path.join(d, "credentials", name + ".json"))


def key_state(home: Optional[str] = None) -> Dict[str, Any]:
    """What Settings shows: never the key itself, only where it comes from and its last four characters.
    source: 'settings' (saved here), 'environment' (ANTHROPIC_API_KEY), 'signin' (`ant auth login`) or 'none'."""
    s = _saved(home)
    if s:
        return {"set": True, "source": "settings", "last4": _tail(s), "signin": signed_in(home)}
    e = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if e:
        return {"set": True, "source": "environment", "last4": _tail(e), "signin": signed_in(home)}
    if signed_in(home):
        return {"set": True, "source": "signin", "last4": "", "signin": True}
    return {"set": False, "source": "none", "last4": "", "signin": False}


def set_key(key: str, home: Optional[str] = None) -> Dict[str, Any]:
    key = (key or "").strip()
    if not key.startswith("sk-ant-") or len(key) < 30 or any(c.isspace() for c in key):
        raise ValueError("that doesn't look like a Claude API key (they start with sk-ant-)")
    path = key_file(home)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".new"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write((key + "\n").encode("utf-8"))
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return key_state(home)


def forget_key(home: Optional[str] = None) -> Dict[str, Any]:
    try:
        os.remove(key_file(home))
    except OSError:
        pass
    return key_state(home)


def client():
    """An Anthropic client with the farmer's key (or the library's own lookup when none is saved)."""
    import anthropic
    k = api_key()
    return anthropic.Anthropic(api_key=k) if k else anthropic.Anthropic()


def test_key() -> Dict[str, Any]:
    """Ask Claude for its list of models: free, and says whether the key works."""
    try:
        import anthropic
    except ImportError:
        return {"ok": False, "words": "the Claude library is not installed (pip install anthropic)"}
    try:
        c = client()
        c.models.list(limit=1)
        return {"ok": True, "words": "The key works: Claude answered."}
    except TypeError:
        return {"ok": False, "words": "No key yet: paste your Claude API key above."}
    except anthropic.AuthenticationError:
        return {"ok": False, "words": "Claude didn't accept this key. Check it in the Claude Console (console.anthropic.com)."}
    except anthropic.PermissionDeniedError:
        return {"ok": False, "words": "The key works but isn't allowed to use Claude's models. Check its workspace in the Claude Console."}
    except anthropic.APIConnectionError:
        return {"ok": False, "words": "No internet connection, so the key couldn't be checked."}
    except anthropic.APIStatusError as ex:
        return {"ok": False, "words": "Claude answered with a problem (%d). Try again in a minute." % ex.status_code}
