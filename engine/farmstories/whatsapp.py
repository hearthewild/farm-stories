"""The farm assistant on WhatsApp, through Meta's official WhatsApp Business Platform (Cloud API).

The farm owner makes a Meta app with WhatsApp, and gives Farm Stories (Settings › Assistant › WhatsApp):
- the phone number id (Meta's id for the farm's WhatsApp number) and an access token,
- the app secret (to check that each message really comes from Meta), and a verify token they choose.
Then in Meta's App Dashboard the webhook address is https://<the farm's public address>/whatsapp/webhook, which must
reach this engine (a tunnel or a proxy: docs/studies/VOICE-AND-WHATSAPP.md). Only numbers the owner added may talk
to the farm; anyone else is told politely that this number isn't on a farm.

A message (text, or a voice note heard by speech.py) goes to the assistant (talk.py); the answer comes back on
WhatsApp, with "Save" and "Don't save" buttons when entries were drafted. Typing yes/1 or no/2 works too. Messages
are between the farm, Meta and the services the farm chose; Farm Stories itself keeps nothing elsewhere.

farm_meta 'whatsapp': {"phone_id", "token": <sealed>, "secret": <sealed>, "verify", "on",
                       "people": {"919876543210": {"name": "Ravi", "can": "work" | "all"}}}
A "work" person can tell the farm what happened and send bills; only "all" may ask about money and switches.
"""
from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import re
import sqlite3
import threading
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import controls as _controls

GRAPH = "https://graph.facebook.com/v27.0"
YES = re.compile(r"^\s*(1|y|yes|ok|okay|save|haan|ha|aam|aama|sari|howdu|houdu|ஆம்|சரி|ಹೌದು)\s*[.!]*\s*$", re.I)
NO = re.compile(r"^\s*(2|n|no|don'?t|dont|drop|cancel|illa|venda|beda|வேண்டாம்|ಬೇಡ)\s*[.!]*\s*$", re.I)
Send = Callable[[str, Dict[str, str], Optional[bytes]], Tuple[int, Any]]


def _meta(con: sqlite3.Connection) -> Dict[str, Any]:
    r = con.execute("SELECT value FROM farm_meta WHERE key='whatsapp'").fetchone()
    try:
        return json.loads(r[0]) if r else {}
    except ValueError:
        return {}


def _put(con: sqlite3.Connection, v: Dict[str, Any]) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('whatsapp', ?)", (json.dumps(v, ensure_ascii=False),))
    con.commit()


def _digits(n: str) -> str:
    d = re.sub(r"\D", "", str(n or ""))
    if not 8 <= len(d) <= 15:
        raise ValueError("a WhatsApp number with its country code, like +91 98765 43210")
    return d


def settings(con: sqlite3.Connection) -> Dict[str, Any]:
    s = _meta(con)
    return {"phone_id": s.get("phone_id") or "", "has_token": bool(s.get("token")), "has_secret": bool(s.get("secret")),
            "verify": s.get("verify") or "", "on": bool(s.get("on") and s.get("token") and s.get("secret")),
            "people": [{"number": "+" + k, **v} for k, v in sorted((s.get("people") or {}).items())]}


def save_settings(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    s = _meta(con)
    if "phone_id" in body:
        pid = str(body.get("phone_id") or "").strip()
        if pid and not re.match(r"^\d{6,30}$", pid):
            raise ValueError("the phone number id is the long number Meta shows under API Setup")
        s["phone_id"] = pid
    if body.get("token"):
        t = str(body["token"]).strip()
        if len(t) < 20 or re.search(r"\s", t):
            raise ValueError("that doesn't look like a Meta access token")
        s["token"] = _controls._seal(t)
    if body.get("secret"):
        t = str(body["secret"]).strip()
        if not re.match(r"^[0-9a-fA-F]{16,128}$", t):
            raise ValueError("the app secret is the hex string under App settings › Basic")
        s["secret"] = _controls._seal(t)
    if "verify" in body:
        v = str(body.get("verify") or "").strip()
        if v and not re.match(r"^[\w.-]{8,80}$", v):
            raise ValueError("the verify token is 8 or more letters and numbers you choose")
        s["verify"] = v
    if "on" in body:
        s["on"] = body.get("on") is True
    _put(con, s)
    return settings(con)


def add_person(con: sqlite3.Connection, number: str, name: str, can: str = "work", trusted: bool = False) -> Dict[str, Any]:
    """`trusted`: when the owner approves workers' entries (approvals.py), this person's are saved straight away."""
    if can not in ("work", "all"):
        raise ValueError("can is work or all")
    name = str(name or "").strip()[:60]
    if not name:
        raise ValueError("say who this is")
    s = _meta(con)
    s.setdefault("people", {})[_digits(number)] = {"name": name, "can": can, "trusted": trusted is True}
    _put(con, s)
    return settings(con)


def remove_person(con: sqlite3.Connection, number: str) -> Dict[str, Any]:
    s = _meta(con)
    (s.get("people") or {}).pop(_digits(number), None)
    _put(con, s)
    return settings(con)


# ------------------------------------------------------------------ Meta's side
def verify(con: sqlite3.Connection, mode: str, token: str, challenge: str) -> Optional[str]:
    """The webhook check Meta makes when the address is saved: the challenge back if the verify token matches."""
    v = _meta(con).get("verify") or ""
    if mode == "subscribe" and v and hmac.compare_digest(token.encode(), v.encode()):
        return challenge[:200]
    return None


def signed(con: sqlite3.Connection, raw: bytes, header: str) -> bool:
    s = _meta(con)
    if not s.get("secret") or not header.startswith("sha256="):
        return False
    try:
        secret = _controls._unseal(s["secret"]).encode()
    except _controls.Unreachable:
        return False
    return hmac.compare_digest(hmac.new(secret, raw, hashlib.sha256).hexdigest(), header[7:])


def _http(method: str, url: str, headers: Dict[str, str], body: Optional[bytes]) -> Tuple[int, Any]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            if "json" in (r.headers.get("Content-Type") or ""):
                return r.status, json.loads(raw)
            return r.status, raw
    except urllib.error.HTTPError as ex:
        return ex.code, None


class Meta:
    """Talking to the Graph API with the farm's token."""

    def __init__(self, con: sqlite3.Connection, send: Optional[Send] = None):
        s = _meta(con)
        self.phone_id = s.get("phone_id") or ""
        self.token = _controls._unseal(s["token"]) if s.get("token") else ""
        self.send = send or (lambda url, h, b: _http("POST" if b is not None else "GET", url, h, b))

    def _h(self, json_body: bool = True) -> Dict[str, str]:
        h = {"Authorization": "Bearer " + self.token}
        if json_body:
            h["Content-Type"] = "application/json"
        return h

    def media(self, media_id: str) -> Tuple[bytes, str]:
        st, info = self.send("%s/%s" % (GRAPH, media_id), self._h(False), None)
        if st != 200 or not isinstance(info, dict) or not info.get("url"):
            raise RuntimeError("couldn't fetch the voice note from WhatsApp (%s)" % st)
        st, data = self.send(info["url"], self._h(False), None)
        if st != 200 or not isinstance(data, (bytes, bytearray)):
            raise RuntimeError("couldn't download the voice note from WhatsApp (%s)" % st)
        return bytes(data), info.get("mime_type") or "audio/ogg"

    def text(self, to: str, body: str) -> None:
        self.send("%s/%s/messages" % (GRAPH, self.phone_id), self._h(), json.dumps({
            "messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "text",
            "text": {"preview_url": False, "body": body[:4096]}}).encode())

    def buttons(self, to: str, body: str, buttons: List[Tuple[str, str]]) -> None:
        self.send("%s/%s/messages" % (GRAPH, self.phone_id), self._h(), json.dumps({
            "messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "interactive",
            "interactive": {"type": "button", "body": {"text": body[:1024]}, "action": {"buttons": [
                {"type": "reply", "reply": {"id": i[:256], "title": t[:20]}} for i, t in buttons[:3]]}}}).encode())


# ------------------------------------------------------------------ a message arrives
def messages(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The people's messages in a webhook call (status updates and the like are left out)."""
    out = []
    for e in payload.get("entry") or []:
        for ch in e.get("changes") or []:
            v = ch.get("value") or {}
            names = {c.get("wa_id"): (c.get("profile") or {}).get("name") for c in v.get("contacts") or []}
            for m in v.get("messages") or []:
                if m.get("from"):
                    out.append({**m, "_name": names.get(m["from"])})
    return out


def handle(con: sqlite3.Connection, m: Dict[str, Any], meta: Meta, hear=None, ask=None, lock: Any = None) -> str:
    """Answer one message. Returns what was done, for the log and tests."""
    from . import journal as _journal, speech as _speech, talk as _talk
    sender = str(m.get("from") or "")
    person = (_meta(con).get("people") or {}).get(sender)
    if not person:
        meta.text(sender, "Sorry, this number isn't on a farm in Farm Stories. Ask the farm's owner to add you.")
        return "stranger"
    who, by = "wa:" + sender, person["name"]
    kind = m.get("type")
    text, heard = "", None
    if kind == "interactive":
        rid = ((m.get("interactive") or {}).get("button_reply") or {}).get("id") or ""
        if rid.startswith(("save:", "drop:")):
            try:
                idx = int(rid.split(":", 1)[1])
            except ValueError:
                return "bad button"
            return _answer_saved(con, meta, sender, who, by, idx, drop=rid.startswith("drop:"), can=person.get("can"), lock=lock, trusted=person.get("trusted") is True)
        text = ((m.get("interactive") or {}).get("button_reply") or {}).get("title") or ""
    elif kind == "text":
        text = ((m.get("text") or {}).get("body") or "").strip()
        waiting = _talk.last_open(con, who)
        if waiting is not None and (YES.match(text) or NO.match(text)):
            return _answer_saved(con, meta, sender, who, by, waiting, drop=bool(NO.match(text)), can=person.get("can"), lock=lock, trusted=person.get("trusted") is True)
    elif kind == "audio":
        try:
            data, mime = meta.media((m.get("audio") or {}).get("id") or "")
            heard = (hear or _speech.transcribe)(con, data, mime)
            text = heard["text"]
        except (_speech.SpeechUnavailable, RuntimeError, ValueError) as ex:
            meta.text(sender, "I couldn't hear that voice note: %s" % ex)
            return "unheard"
    elif kind == "image":
        meta.text(sender, "Photos of bills are coming soon. For now, say or type what the bill was for and how much.")
        return "image"
    else:
        meta.text(sender, "Send a message or a voice note about the farm's work.")
        return "other"
    if not text:
        return "empty"
    try:
        r = _talk.say(con, text, who=who, by=by, heard=heard, ask=ask, money=person.get("can") == "all")
    except (_journal.ReaderUnavailable, ValueError) as ex:
        meta.text(sender, "The farm assistant can't answer just now: %s" % ex)
        return "unavailable"
    if person.get("can") != "all":     # a worker may tell the farm what happened, not switch things
        sw = [i for i, d in enumerate(r["messages"][-1]["drafts"]) if d["kind"] == "switch"]
        if sw:
            r = _talk.save(con, -1, which=sw, who=who, drop=True)
    last = r["messages"][-1]
    drafts = [d for d in last["drafts"] if d["state"] == "draft"]
    said = ('🎙️ "%s"\n\n' % text[:300]) if heard else ""
    if drafts:
        idx = len(r["messages"]) - 1
        body = "%s%s\n\n%s" % (said, last["text"], "\n".join("• " + d["line"] for d in drafts))
        meta.buttons(sender, body, [("save:%d" % idx, "Save"), ("drop:%d" % idx, "Don't save")])
        return "drafted %d" % len(drafts)
    meta.text(sender, said + last["text"])
    return "answered"


def _answer_saved(con: sqlite3.Connection, meta: Meta, sender: str, who: str, by: str, idx: int, drop: bool,
                  can: Optional[str], lock: Any = None, trusted: bool = False) -> str:
    lock = lock or contextlib.nullcontext()
    from . import approvals as _approvals, talk as _talk
    held = None
    if can != "all" and not trusted and _approvals.settings(con)["on"]:     # waits for the owner's OK
        held = lambda d: _approvals.hold_draft(con, d, "wa:" + _digits(sender), by)   # noqa: E731
    try:
        with lock:
            _talk.save(con, idx, who=who, by=by, drop=drop, hold=held)
    except KeyError:
        meta.text(sender, "That's no longer waiting.")
        return "gone"
    ds = _talk.history(con, who)[idx].get("drafts") or []
    if drop:
        meta.text(sender, "Okay, not saved.")
        return "dropped"
    ok = [d for d in ds if d.get("state") == "saved"]
    bad = [d for d in ds if d.get("state") == "failed"]
    wait = [d for d in ds if d.get("state") == "held"]
    words = "✅ Saved: " + "; ".join(d["line"] for d in ok) if ok else ("" if wait else "Nothing new to save.")
    if wait:
        words = (words + "\n" if words else "") + "⏳ Sent to the owner for their OK: " + "; ".join(d["line"] for d in wait)
    if bad:
        words += "\n⚠️ Not saved: " + "; ".join("%s (%s)" % (d["line"], d.get("error")) for d in bad)
    meta.text(sender, words)
    return "saved %d" % len(ok)


def receive(sync: Any, raw: bytes, signature: str) -> int:
    """A webhook call: checked, then answered in the background (Meta wants a quick 200)."""
    con = sync._con()
    try:
        if not signed(con, raw, signature):
            return 401
        on = settings(con)["on"]
    finally:
        con.close()
    if not on:
        return 200
    try:
        payload = json.loads(raw)
    except ValueError:
        return 400

    def work() -> None:
        for m in messages(payload):
            try:
                c = sync._con()
                try:
                    handle(c, m, Meta(c), lock=sync.lock)   # the AI is asked without holding the farm's lock
                finally:
                    c.close()
            except Exception as ex:  # noqa: BLE001 - one bad message never stops the others
                print("whatsapp: %s" % ex)
    threading.Thread(target=work, daemon=True).start()
    return 200


# ------------------------------------------------------------------ routes
def handle_open_get(sync: Any, h: Any) -> bool:
    """Meta's webhook check: no pairing code (Meta can't send one); the verify token is the check."""
    from urllib.parse import parse_qs, urlsplit
    url = urlsplit(h.path)
    if url.path != "/whatsapp/webhook":
        return False
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    ch = sync.read(verify, q.get("hub.mode", ""), q.get("hub.verify_token", ""), q.get("hub.challenge", ""))
    data = (ch or "no").encode()
    h.send_response(200 if ch else 403)
    h.send_header("Content-Type", "text/plain")
    h.send_header("Content-Length", str(len(data)))
    h.end_headers()
    h.wfile.write(data)
    return True


def handle_open_post(sync: Any, h: Any) -> bool:
    """A message from Meta: no pairing code; the app secret's signature is the check."""
    if h.path.split("?", 1)[0] != "/whatsapp/webhook":
        return False
    raw = h._body(1024 * 1024)
    if raw is None:
        return True
    st = receive(sync, raw, str(h.headers.get("X-Hub-Signature-256") or ""))
    h._send(st, {"ok": st == 200})
    return True


def handle_get(sync: Any, h: Any, path: str) -> bool:
    if path != "/whatsapp/settings":
        return False
    h._send(200, sync.read(settings))
    return True


def handle_post(sync: Any, h: Any, path: str, copy: bool) -> bool:
    if path not in ("/whatsapp/settings", "/whatsapp/people"):
        return False
    if copy:
        h._send(409, {"error": "Your farm can't be reached just now: change WhatsApp when it can."})
        return True
    if not h._farm_computer():
        h._send(403, {"error": "WhatsApp is set up on the farm's computer."})
        return True
    body = h._json()
    if body is None:
        return True
    try:
        if path == "/whatsapp/settings":
            h._send(200, sync.write(save_settings, body))
        elif body.get("remove"):
            h._send(200, sync.write(remove_person, str(body.get("number") or "")))
        else:
            h._send(200, sync.write(add_person, str(body.get("number") or ""), str(body.get("name") or ""),
                                    str(body.get("can") or "work"), body.get("trusted") is True))
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True
