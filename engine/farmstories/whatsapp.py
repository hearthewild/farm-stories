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

farm_meta 'whatsapp': {"phone_id", "token": <sealed>, "secret": <sealed>, "verify", "on", "waba_id" (optional),
                       "people": {"919876543210": {"name": "Ravi", "can": "work" | "all"}},
                       "link": {"ok", "text", "at"}, "problems": [{"code", "title", "at"}]}
"link" is the last check that Meta sends this WhatsApp account's messages to the farm's own app (check_link(), run
when the token is saved or answering is turned on). "problems" are the last few things that went wrong: Meta's
refusals (a failed status in the webhook, or an error when sending) and the engine's own errors, which used to be
printed where nobody could read them. Never message text, numbers or Meta's ids: a code, a title, when.
A "work" person can tell the farm what happened and send bills; only "all" may ask about money and switches.
"""
from __future__ import annotations

import contextlib
import datetime as _dt
import hashlib
import hmac
import json
import re
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import controls as _controls

GRAPH = "https://graph.facebook.com/v27.0"
YES = re.compile(r"^\s*(1|y|yes|ok|okay|save|haan|ha|aam|aama|sari|howdu|houdu|ஆம்|சரி|ಹೌದು)\s*[.!]*\s*$", re.I)
NO = re.compile(r"^\s*(2|n|no|don'?t|dont|drop|cancel|illa|venda|beda|வேண்டாம்|ಬೇಡ)\s*[.!]*\s*$", re.I)
Send = Callable[[str, Dict[str, str], Optional[bytes]], Tuple[int, Any]]
KEEP = 5      # problems kept
# Meta's error codes the owner can do something about, in plain words.
HINTS = {
    131031: "Meta has locked the business account: verify your business in Meta's Security Center "
            "(Business settings › Security Center). Until then Meta refuses every answer, even on the test number.",
    131030: "That number isn't allowed yet: add it as a recipient in Meta's API Setup (the test number only "
            "answers numbers added there).",
    131047: "More than 24 hours since that person last wrote: WhatsApp lets the farm answer only within a day of "
            "their message.",
    131026: "WhatsApp couldn't deliver to that number (not on WhatsApp, or an old app).",
    190: "The access token has expired or was revoked: make a new one in Meta (a system user's token doesn't "
         "expire) and paste it here.",
    "link": "Meta isn't sending this WhatsApp account's messages to your app. Save a new token, or add the "
            "Messaging account id below, and Farm Stories links it again.",
}


def _meta(con: sqlite3.Connection) -> Dict[str, Any]:
    r = con.execute("SELECT value FROM farm_meta WHERE key='whatsapp'").fetchone()
    try:
        return json.loads(r[0]) if r else {}
    except ValueError:
        return {}


def _put(con: sqlite3.Connection, v: Dict[str, Any]) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('whatsapp', ?)", (json.dumps(v, ensure_ascii=False),))
    con.commit()


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _plain(text: Any) -> str:
    """A title safe to keep: long digit runs (phone numbers, Meta's ids) are taken out, and it's kept short."""
    return re.sub(r"\+?\d[\d ]{5,}\d", "…", str(text or "")).strip()[:200]


def problem(con: sqlite3.Connection, code: Any, title: str, at: Optional[str] = None) -> None:
    """Keep one thing that went wrong (the last KEEP), for WhatsApp's settings."""
    s = _meta(con)
    ps = [p for p in (s.get("problems") or []) if isinstance(p, dict)]
    ps.append({"code": code if isinstance(code, int) else _plain(code)[:40], "title": _plain(title), "at": at or _now()})
    s["problems"] = ps[-KEEP:]
    _put(con, s)


def failures(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Meta's refusals in a webhook call: statuses 'failed', with their errors' code and title (nothing else)."""
    out = []
    for e in payload.get("entry") or []:
        for ch in e.get("changes") or []:
            for st in (ch.get("value") or {}).get("statuses") or []:
                if st.get("status") != "failed":
                    continue
                try:
                    at = _dt.datetime.fromtimestamp(int(st.get("timestamp")), _dt.timezone.utc).isoformat().replace("+00:00", "Z")
                except (TypeError, ValueError, OverflowError):
                    at = _now()
                for err in st.get("errors") or [{}]:
                    out.append({"code": err.get("code") if isinstance(err.get("code"), int) else "?",
                                "title": err.get("title") or err.get("message") or "Meta didn't deliver an answer", "at": at})
    return out


def note_failures(con: sqlite3.Connection, payload: Dict[str, Any]) -> int:
    fs = failures(payload)
    for f in fs:
        problem(con, f["code"], f["title"], f["at"])
    return len(fs)


def _digits(n: str) -> str:
    d = re.sub(r"\D", "", str(n or ""))
    if not 8 <= len(d) <= 15:
        raise ValueError("a WhatsApp number with its country code, like +91 98765 43210")
    return d


def settings(con: sqlite3.Connection) -> Dict[str, Any]:
    s = _meta(con)
    return {"phone_id": s.get("phone_id") or "", "has_token": bool(s.get("token")), "has_secret": bool(s.get("secret")),
            "verify": s.get("verify") or "", "on": bool(s.get("on") and s.get("token") and s.get("secret")),
            "has_waba": bool(s.get("waba_id")), "link": s.get("link") or None,
            "problems": [{**p, "hint": HINTS.get(p.get("code"), "")} for p in reversed(s.get("problems") or [])],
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
    if "waba_id" in body:
        w = str(body.get("waba_id") or "").strip()
        if w and not re.match(r"^\d{6,30}$", w):
            raise ValueError("the WhatsApp Business account id is the long number under API Setup (Messaging account)")
        s["waba_id"] = w
    if "on" in body:
        s["on"] = body.get("on") is True
    if body.get("forget_problems"):
        s["problems"] = []
    _put(con, s)
    return settings(con)


def wants_link(body: Dict[str, Any]) -> bool:
    """Saving these checks the link to Meta (check_link) afterwards."""
    return bool(body.get("token") or body.get("waba_id") or body.get("on") is True)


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
    except urllib.error.HTTPError as ex:      # Meta says why in a JSON body: {"error": {"code", "message"}}
        try:
            return ex.code, json.loads(ex.read() or b"null")
        except ValueError:
            return ex.code, None
    except (urllib.error.URLError, OSError) as ex:
        return 0, {"error": {"code": "network", "message": "couldn't reach Meta (%s)" % getattr(ex, "reason", ex)}}


def _error(st: int, body: Any) -> Tuple[Any, str]:
    e = body.get("error") if isinstance(body, dict) and isinstance(body.get("error"), dict) else {}
    return (e.get("code") if e.get("code") is not None else st), (e.get("message") or "Meta answered %s" % st)


class Meta:
    """Talking to the Graph API with the farm's token."""

    def __init__(self, con: sqlite3.Connection, send: Optional[Send] = None,
                 note: Optional[Callable[[Any, str], None]] = None):
        s = _meta(con)
        self.phone_id = s.get("phone_id") or ""
        self.waba_id = s.get("waba_id") or ""
        self.token = _controls._unseal(s["token"]) if s.get("token") else ""
        self.send = send or (lambda url, h, b: _http("POST" if b is not None else "GET", url, h, b))
        self.note = note           # told when Meta refuses a message we send (code, title)

    def _message(self, body: Dict[str, Any]) -> None:
        st, r = self.send("%s/%s/messages" % (GRAPH, self.phone_id), self._h(), json.dumps(body).encode())
        if st != 200 and self.note:
            self.note(*_error(st, r))

    def link(self) -> Dict[str, Any]:
        """Make sure Meta sends this WhatsApp account's messages to the farm's own app.

        The WhatsApp Business account (WABA) is the one the owner gave, or the one the token may manage that holds
        the phone number id (debug_token, then <waba>/phone_numbers). Its subscribed_apps must list our app (the
        token's); if not, POST subscribes it. Meta's dashboard sometimes links a new test account only to its own
        "WA DevX Webhook Events" app, and then no real message ever arrives. Returns {"ok", "text"}.
        """
        if not self.token or not self.phone_id:
            return {"ok": False, "text": "Save the phone number id and an access token first."}
        get = lambda path: self.send("%s/%s" % (GRAPH, path), self._h(False), None)   # noqa: E731
        st, dbg = get("debug_token?input_token=" + urllib.parse.quote(self.token))
        info = dbg.get("data") if st == 200 and isinstance(dbg, dict) and isinstance(dbg.get("data"), dict) else {}
        if info and info.get("is_valid") is False:
            return {"ok": False, "code": 190, "text": "Meta says the access token isn't valid (expired?)."}
        app_id = str(info.get("app_id") or "")
        waba = self.waba_id
        if not waba:
            ids = []
            for g in info.get("granular_scopes") or []:
                if str(g.get("scope") or "").startswith("whatsapp_business_"):
                    ids += [str(i) for i in g.get("target_ids") or [] if str(i) not in ids]
            for w in ids:
                st, nums = get("%s/phone_numbers?fields=id" % w)
                if st == 200 and isinstance(nums, dict) and any(str(n.get("id")) == self.phone_id for n in nums.get("data") or []):
                    waba = w
                    break
            if not waba:
                return {"ok": False, "code": "link", "text": "Couldn't find the WhatsApp Business account for this "
                        "phone number id with this token: add the Messaging account id (API Setup) below."}
        st, subs = get("%s/subscribed_apps" % waba)
        if st != 200:
            code, title = _error(st, subs)
            return {"ok": False, "code": code, "text": "Couldn't check the link to your Meta app: %s" % _plain(title)}
        apps = [str((a.get("whatsapp_business_api_data") or a).get("id") or "") for a in (subs or {}).get("data") or []]
        if app_id and app_id in apps:
            return {"ok": True, "text": "Linked to your Meta app."}
        st, r = self.send("%s/%s/subscribed_apps" % (GRAPH, waba), self._h(), b"{}")
        if st == 200 and isinstance(r, dict) and r.get("success") is True:
            return {"ok": True, "text": "Linked to your Meta app (Farm Stories just linked it)."}
        code, title = _error(st, r)
        return {"ok": False, "code": code, "text": "Couldn't link the WhatsApp account to your Meta app: %s" % _plain(title)}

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
        self._message({
            "messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "text",
            "text": {"preview_url": False, "body": body[:4096]}})

    def buttons(self, to: str, body: str, buttons: List[Tuple[str, str]]) -> None:
        self._message({
            "messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "interactive",
            "interactive": {"type": "button", "body": {"text": body[:1024]}, "action": {"buttons": [
                {"type": "reply", "reply": {"id": i[:256], "title": t[:20]}} for i, t in buttons[:3]]}}})


def record_link(con: sqlite3.Connection, r: Dict[str, Any]) -> Dict[str, Any]:
    s = _meta(con)
    s["link"] = {"ok": bool(r.get("ok")), "text": _plain(r.get("text")), "at": _now(),
                 **({"hint": HINTS[r["code"]]} if not r.get("ok") and r.get("code") in HINTS else {})}
    _put(con, s)
    return settings(con)


def check_link(con: sqlite3.Connection, send: Optional[Send] = None) -> Dict[str, Any]:
    """Check (and make) the link to Meta, and keep the result: settings() after."""
    return record_link(con, Meta(con, send).link())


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
            r = _talk.save(con, r["messages"][-1]["id"], which=sw, who=who, drop=True)
    last = r["messages"][-1]
    drafts = [d for d in last["drafts"] if d["state"] == "draft"]
    said = ('🎙️ "%s"\n\n' % text[:300]) if heard else ""
    if drafts:
        idx = last["id"]          # the message's own id: an old button never saves another message's drafts
        body = "%s%s\n\n%s" % (said, last["text"], "\n".join("• " + d["line"] for d in drafts))
        meta.buttons(sender, body, [("save:%d" % idx, "Save"), ("drop:%d" % idx, "Don't save")])
        return "drafted %d" % len(drafts)
    meta.text(sender, said + last["text"])
    return "answered"


def _answer_saved(con: sqlite3.Connection, meta: Meta, sender: str, who: str, by: str, idx: int, drop: bool,
                  can: Optional[str], lock: Any = None, trusted: bool = False) -> str:
    """Save or drop the drafts of the message with id `idx`. Buttons sent before messages had ids carry the message's
    place then; talk.named gives it that id while the place can't have moved, and otherwise nothing is found."""
    lock = lock or contextlib.nullcontext()
    from . import approvals as _approvals, talk as _talk
    held = None
    if can != "all" and not trusted and _approvals.settings(con)["on"]:     # waits for the owner's OK
        held = lambda d: _approvals.hold_draft(con, d, "wa:" + _digits(sender), by)   # noqa: E731
    try:
        with lock:
            at = next((i for i, m in enumerate(_talk.history(con, who)) if m["id"] == idx), None)
            if at is None:
                raise KeyError(idx)
            past = _talk.save(con, at, who=who, by=by, drop=drop, hold=held)["messages"]
    except KeyError:
        meta.text(sender, "That message is too old to save from its button, so nothing was saved. Please say it again.")
        return "gone"
    ds = next((m for m in past if m["id"] == idx), {}).get("drafts") or []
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
    try:
        payload = json.loads(raw)
    except ValueError:
        return 400
    if failures(payload):           # Meta refused an answer: kept for WhatsApp's settings
        sync.write(note_failures, payload)
    if not on:
        return 200

    def note(code: Any, title: str) -> None:
        try:
            sync.write(problem, code, title)
        except Exception as ex:  # noqa: BLE001 - noting a problem never stops the answer
            print("whatsapp: %s" % ex)

    def work() -> None:
        for m in messages(payload):
            try:
                c = sync._con()
                try:
                    did = handle(c, m, Meta(c, note=note), lock=sync.lock)   # the AI is asked without holding the farm's lock
                finally:
                    c.close()
                if did.startswith("saved"):
                    sync.read_waiting()      # a note saved here is a journal entry: read like any other
            except Exception as ex:  # noqa: BLE001 - one bad message never stops the others
                note("engine", "Farm Stories couldn't answer a message: %s" % ex)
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
            out = sync.write(save_settings, body)
            if wants_link(body) and out["has_token"]:     # Meta is asked without holding the farm's lock
                c = sync._con()
                try:
                    meta = Meta(c)
                finally:
                    c.close()
                out = sync.write(record_link, meta.link())
            h._send(200, out)
        elif body.get("remove"):
            h._send(200, sync.write(remove_person, str(body.get("number") or "")))
        else:
            h._send(200, sync.write(add_person, str(body.get("number") or ""), str(body.get("name") or ""),
                                    str(body.get("can") or "work"), body.get("trusted") is True))
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True
