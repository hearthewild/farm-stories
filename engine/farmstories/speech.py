"""Voice notes into words, for the farm assistant (talk.py) and WhatsApp (whatsapp.py).

Two ways, chosen by what is set up on the computer where the farm lives:

- Sarvam (sarvam.ai, servers in India): Indian languages and mixed speech ("Tamil with English words"), English
  too. The farmer brings their own Sarvam API key; it is kept like the Claude key, in the farmer's own config folder
  (~/.config/farmstories/sarvam-api-key, readable only by them), never in the farm file or on phones. About ₹30 an
  hour of audio (their published rate), so a 20-second note costs a few paise.
- Whisper on this computer (`pip install faster-whisper`): nothing leaves the computer; good in English, weaker in
  Tamil and Kannada. Used when there is no Sarvam key, or when the farm chose "on this computer" (farm_meta
  'speech' = 'local').

The voice is sent to Sarvam only when the farmer has put in their own key: it is between the farm and Sarvam.
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import urllib.error
import urllib.request
import uuid
from typing import Any, Dict, Optional

from . import places as _places

SARVAM_URL = "https://api.sarvam.ai/speech-to-text"
SARVAM_MODEL = "saaras:v4"
MAX_BYTES = 8 * 1024 * 1024
LANGS = {"en-IN": "English", "ta-IN": "Tamil", "kn-IN": "Kannada", "te-IN": "Telugu", "ml-IN": "Malayalam",
         "hi-IN": "Hindi", "mr-IN": "Marathi", "bn-IN": "Bengali", "gu-IN": "Gujarati", "pa-IN": "Punjabi", "od-IN": "Odia"}


class SpeechUnavailable(Exception):
    """No way to turn speech into words on this computer, or it failed: the words say what to do."""


# ------------------------------------------------------------------ the Sarvam key (per computer)
def key_file(home: Optional[str] = None) -> str:
    d = os.environ.get("FARMSTORIES_KEYDIR") or _places.private_dir(".config/farmstories", home)
    return os.path.join(d, "sarvam-api-key")


def _key(home: Optional[str] = None) -> str:
    try:
        with open(key_file(home), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return os.environ.get("SARVAM_API_KEY", "").strip()


def set_key(key: str, home: Optional[str] = None) -> Dict[str, Any]:
    key = (key or "").strip()
    if len(key) < 16 or len(key) > 400 or any(c.isspace() for c in key):
        raise ValueError("that doesn't look like a Sarvam API key (copy it from dashboard.sarvam.ai)")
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
    return state(None, home)


def forget_key(home: Optional[str] = None) -> Dict[str, Any]:
    try:
        os.remove(key_file(home))
    except OSError:
        pass
    return state(None, home)


def _whisper_ok() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def chosen(con: Optional[sqlite3.Connection]) -> str:
    if con is None:
        return "auto"
    r = con.execute("SELECT value FROM farm_meta WHERE key='speech'").fetchone()
    return r[0] if r and r[0] in ("auto", "sarvam", "local") else "auto"


def set_chosen(con: sqlite3.Connection, how: str) -> Dict[str, Any]:
    if how not in ("auto", "sarvam", "local"):
        raise ValueError("speech is auto, sarvam or local")
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('speech', ?)", (how,))
    con.commit()
    return state(con)


def state(con: Optional[sqlite3.Connection], home: Optional[str] = None) -> Dict[str, Any]:
    k = _key(home)
    how = chosen(con)
    use = "sarvam" if (how in ("auto", "sarvam") and k) else ("local" if _whisper_ok() and how != "sarvam" else None)
    return {"sarvam": bool(k), "last4": k[-4:] if len(k) >= 12 else "", "local": _whisper_ok(), "chosen": how, "uses": use}


# ------------------------------------------------------------------ turning a voice note into words
def _multipart(fields: Dict[str, str], name: str, data: bytes, mime: str) -> tuple:
    b = uuid.uuid4().hex
    out = []
    for k, v in fields.items():
        out.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (b, k, v)).encode())
    out.append(('--%s\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\nContent-Type: %s\r\n\r\n'
                % (b, name, mime)).encode() + data + b"\r\n")
    out.append(("--%s--\r\n" % b).encode())
    return b"".join(out), "multipart/form-data; boundary=" + b


def _ext(mime: str) -> str:
    m = (mime or "").split(";")[0].strip().lower()
    return {"audio/ogg": "ogg", "audio/opus": "opus", "audio/mp4": "m4a", "audio/m4a": "m4a", "audio/x-m4a": "m4a",
            "audio/aac": "aac", "audio/mpeg": "mp3", "audio/wav": "wav", "audio/x-wav": "wav", "audio/webm": "webm",
            "video/webm": "webm", "audio/amr": "amr", "audio/3gpp": "3gp"}.get(m, "ogg")


def _sarvam(data: bytes, mime: str, lang: Optional[str], key: str, post=None) -> Dict[str, Any]:
    body, ctype = _multipart({"model": SARVAM_MODEL, "mode": "transcribe", "language_code": lang or "unknown"},
                             "note." + _ext(mime), data, (mime or "audio/ogg").split(";")[0])
    req = urllib.request.Request(SARVAM_URL, data=body, method="POST",
                                 headers={"api-subscription-key": key, "Content-Type": ctype})
    try:
        if post:
            out = post(req)
        else:
            with urllib.request.urlopen(req, timeout=60) as r:
                out = json.loads(r.read())
    except urllib.error.HTTPError as ex:
        if ex.code in (401, 403):
            raise SpeechUnavailable("Sarvam didn't accept the key: check it in Settings › Assistant") from ex
        if ex.code == 429:
            raise SpeechUnavailable("Sarvam is busy or the key's credit is used up; try again in a minute") from ex
        raise SpeechUnavailable("Sarvam couldn't read that voice note (%d); a note under 30 seconds works best" % ex.code) from ex
    except OSError as ex:
        raise SpeechUnavailable("Sarvam can't be reached: no internet connection?") from ex
    return {"text": (out.get("transcript") or "").strip(), "lang": out.get("language_code"), "by": "sarvam"}


_model = None


def _local(data: bytes, mime: str, lang: Optional[str]) -> Dict[str, Any]:
    global _model
    try:
        from faster_whisper import WhisperModel
    except ImportError as ex:
        raise SpeechUnavailable("no way to hear voice notes on this computer: add a Sarvam key in Settings › "
                                "Assistant, or install Whisper (pip install faster-whisper)") from ex
    if _model is None:
        _model = WhisperModel(os.environ.get("FARMSTORIES_WHISPER", "small"), device="auto", compute_type="int8")
    with tempfile.NamedTemporaryFile(suffix="." + _ext(mime), delete=False) as f:
        f.write(data)
        path = f.name
    try:
        segs, info = _model.transcribe(path, language=(lang or "")[:2] or None, vad_filter=True)
        text = " ".join(s.text.strip() for s in segs).strip()
    finally:
        os.unlink(path)
    return {"text": text, "lang": getattr(info, "language", None), "by": "whisper"}


def transcribe(con: Optional[sqlite3.Connection], data: bytes, mime: str = "audio/ogg", lang: Optional[str] = None,
               post=None) -> Dict[str, Any]:
    """Words from a voice note: {"text", "lang", "by"}."""
    if not data:
        raise ValueError("the voice note is empty")
    if len(data) > MAX_BYTES:
        raise ValueError("the voice note is too long: keep it under a minute or two")
    if lang and lang not in LANGS:
        lang = None
    st = state(con)
    if st["uses"] == "sarvam":
        out = _sarvam(data, mime, lang, _key(), post)
    elif st["uses"] == "local":
        out = _local(data, mime, lang)
    else:
        raise SpeechUnavailable("no way to hear voice notes on this computer: add a Sarvam key in Settings › Assistant, "
                                "or install Whisper (pip install faster-whisper)")
    if not out["text"]:
        raise SpeechUnavailable("couldn't make out any words in that voice note; try again closer to the phone")
    return out
