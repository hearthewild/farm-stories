"""Email alerts from the farm, sent through the farmer's own email account (SMTP).

What is sent (each kind can be turned off):
- tasks: at the morning hour, a short list of what is due today and overdue (only when there is something);
- season: 14 and 3 days before the rains usually start, with what to get ready;
- weather: the forecast's warnings (heavy rain, heat, a long dry spell), at most one a day;
- certs: a certification running out in 30 and 7 days;
- guidelines: when an organic standard's rules change (from the guideline watcher).
Each alert is sent once (farm_meta "mail_sent" keeps the keys). Alerts go out only while `farmstories serve` runs.

The password is typed by the farmer in the app's Settings. It is kept encrypted (AES-256-GCM) in the farm file, and the
key lives in a private file in the farmer's home folder (~/.farmstories/mail.key, readable only by them; on Windows
mail.key in the Farm Stories folder under %APPDATA%), so a copy of
the farm file alone can't send mail. The password is never returned by the API."""
import datetime as dt
import json
import os
import secrets
import smtplib
import sqlite3
import ssl
from email.message import EmailMessage
from typing import Any, Callable, Dict, List, Optional

from . import places as _places

KINDS = {"tasks": "To-dos due today, each morning", "season": "Before the rains start", "weather": "Weather warnings",
         "certs": "Certifications running out", "guidelines": "Changes to organic rules",
         "inspection": "Something on the inspection checklist going wrong"}
DEFAULTS = {"host": "", "port": 465, "security": "ssl", "user": "", "sender": "", "to": [], "hour": 6,
            "kinds": {k: True for k in KINDS}, "on": False}
Factory = Callable[..., Any]


def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def _put(con: sqlite3.Connection, k: str, v: Any) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", (k, json.dumps(v)))


def _keyfile() -> str:
    d = os.environ.get("FARMSTORIES_KEYDIR") or _places.private_dir(".farmstories")  # %APPDATA%\\Farm Stories on Windows
    return os.path.join(d, "mail.key")


def _key() -> bytes:
    p = _keyfile()
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
        # O_BINARY: without it Windows writes the key's newline bytes as CRLF and the key is no longer 32 bytes
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(secrets.token_bytes(32))
    with open(p, "rb") as f:
        return f.read()


def _seal(pw: str) -> Dict[str, str]:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    n = secrets.token_bytes(12)
    return {"nonce": n.hex(), "ct": AESGCM(_key()).encrypt(n, pw.encode(), b"farmstories-mail").hex()}


def _open(sealed: Dict[str, str]) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.exceptions import InvalidTag
    try:
        return AESGCM(_key()).decrypt(bytes.fromhex(sealed["nonce"]), bytes.fromhex(sealed["ct"]), b"farmstories-mail").decode()
    except (InvalidTag, ValueError, KeyError) as ex:
        raise ValueError("the saved email password can't be read on this computer; type it again in Settings") from ex


def settings(con: sqlite3.Connection) -> Dict[str, Any]:
    s = dict(DEFAULTS, **json.loads(_meta(con, "mail") or "{}"))
    s["kinds"] = dict(DEFAULTS["kinds"], **s.get("kinds", {}))
    s["has_password"] = bool(_meta(con, "mail_pw"))
    s["kind_labels"] = KINDS
    s["last"] = json.loads(_meta(con, "mail_last") or "null")
    return s


def save_settings(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    s = {k: v for k, v in settings(con).items() if k in DEFAULTS}
    where = (s.get("host"), s.get("user"), s.get("port"), s.get("security"))
    for k in ("host", "user", "sender", "security"):
        if k in body:
            s[k] = str(body[k] or "").strip()[:200]
    if s["security"] not in ("ssl", "starttls"):
        raise ValueError("security is ssl or starttls")
    if "port" in body:
        s["port"] = int(body["port"])
    if "hour" in body:
        s["hour"] = max(0, min(23, int(body["hour"])))
    if "to" in body:
        to = body["to"] if isinstance(body["to"], list) else str(body["to"]).replace(";", ",").split(",")
        s["to"] = [t.strip() for t in to if "@" in str(t)][:10]
    if "kinds" in body:
        s["kinds"] = {k: bool(body["kinds"].get(k, s["kinds"].get(k, True))) for k in KINDS}
    if "on" in body:
        s["on"] = bool(body["on"])
    _put(con, "mail", s)
    # the saved password goes only to the mail server it was given for: a new server, user, port or security (any
    # device could send one) needs the password typed again
    if (s.get("host"), s.get("user"), s.get("port"), s.get("security")) != where and not body.get("password"):
        con.execute("DELETE FROM farm_meta WHERE key='mail_pw'")
    if body.get("password"):
        _put(con, "mail_pw", _seal(str(body["password"])))
    if body.get("forget_password"):
        con.execute("DELETE FROM farm_meta WHERE key='mail_pw'")
    con.commit()
    return settings(con)


def send(con: sqlite3.Connection, subject: str, text: str, factory: Optional[Factory] = None) -> None:
    s = settings(con)
    if not (s["host"] and s["to"] and s["has_password"]):
        raise ValueError("set the mail server, the address to send to and the password first")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = s["sender"] or s["user"]
    msg["To"] = ", ".join(s["to"])
    msg.set_content(text + "\n\n— Farm Stories. Change what is sent in Settings › Email alerts.")
    pw = _open(json.loads(_meta(con, "mail_pw") or "{}"))
    ctx = ssl.create_default_context()
    if factory is None:
        factory = smtplib.SMTP_SSL if s["security"] == "ssl" else smtplib.SMTP
    if s["security"] == "ssl":
        srv = factory(s["host"], s["port"], context=ctx, timeout=30)
    else:
        srv = factory(s["host"], s["port"], timeout=30)
        srv.starttls(context=ctx)
    try:
        srv.login(s["user"], pw)
        srv.send_message(msg)
    finally:
        try:
            srv.quit()
        except Exception:  # noqa: BLE001
            pass


def test(con: sqlite3.Connection, factory: Optional[Factory] = None) -> Dict[str, Any]:
    send(con, "Farm Stories: a test", "If you can read this, the farm can email you.", factory)
    return {"sent": True}


def alerts(con: sqlite3.Connection, now: Optional[dt.datetime] = None) -> List[Dict[str, str]]:
    """What should be sent now (not yet sent): [{key, kind, subject, text}]."""
    from . import seasons as _seasons, tasks as _tasks
    now = now or dt.datetime.now()
    today = now.date()
    s = settings(con)
    sent = set(json.loads(_meta(con, "mail_sent") or "[]"))
    out: List[Dict[str, str]] = []

    def put(key: str, kind: str, subject: str, text: str) -> None:
        if s["kinds"].get(kind) and key not in sent:
            out.append({"key": key, "kind": kind, "subject": subject, "text": text})

    if now.hour >= s["hour"]:
        b = _tasks.listing(con, today=today)
        due = [t for t in b["tasks"] if t["status"] == "open" and t["due"] and t["due"] <= today.isoformat()]
        if due:
            late = [t for t in due if t["due"] < today.isoformat()]
            put("tasks:%s" % today, "tasks", "Farm today: %d to do%s" % (len(due), ", %d overdue" % len(late) if late else ""),
                "\n".join("• %s%s" % (t["title"], " (from %s)" % t["due"] if t["due"] < today.isoformat() else "") for t in due[:30]))
        try:
            ins = _seasons.insight(con, today)
            if ins["usual_onset_doy"]:
                for y in (today.year, today.year + 1):
                    on = dt.date(y, 1, 1) + dt.timedelta(days=ins["usual_onset_doy"] - 1)
                    left = (on - today).days
                    for lead in (14, 3):
                        if left == lead or (lead == 14 and 4 <= left < 14 and "season:%d:14" % y not in sent):
                            put("season:%d:%d" % (y, lead), "season", "The rains usually start in %d days" % left,
                                "The rains usually start around %s here.\n\n%s\n\nGet pits dug and filled, saplings and "
                                "cuttings ready, and mulch at hand." % (ins["usual_onset_label"], "\n".join(ins["findings"])))
                            break
        except Exception:  # noqa: BLE001 - no weather yet
            pass
        fc = _meta(con, "wx_fc")
        if fc:
            try:
                from . import forecast as _fc
                warn = [a for a in _fc.advice(con, json.loads(fc), today) if a.get("tone") in ("rain", "heat", "wind")]
                if warn:
                    put("wx:%s" % today, "weather", "Weather: " + warn[0]["what"].rstrip("."),
                        "\n\n".join("%s\n%s" % (a["what"], a["do"]) for a in warn[:3]))
            except Exception:  # noqa: BLE001
                pass
        for uid, name, exp in con.execute("SELECT uid, name, expires_on FROM certifications WHERE deleted_at IS NULL AND expires_on IS NOT NULL"):
            try:
                left = (dt.date.fromisoformat(exp) - today).days
            except ValueError:
                continue
            for lead in (30, 7):
                if 0 <= left <= lead:
                    put("cert:%s:%s:%d" % (uid, exp, lead), "certs", "%s runs out in %d days" % (name, left),
                        "%s runs out on %s. Ask the certifier about renewal; the Certifications page has the checklist." % (name, exp))
                    break
        for g in json.loads(_meta(con, "guide_changes") or "[]"):
            if g.get("state") == "new":
                put("guide:%s:%s%s" % (g["std"], g["seen_on"], ":" + g["section"] if g.get("section") else ""), "guidelines",
                    ("The inspection form changed: %s" if g.get("section") else "Organic rules changed: %s") % g["title"],
                    "%s changed (seen %s).\n\n%s\n\nOpen Certifications to see what it may change on your checklist." % (
                        g["title"], g["seen_on"], g.get("summary", "")))
        for g in json.loads(_meta(con, "inspection_alerts") or "[]"):
            if g.get("state") == "new":
                put("insp:%s:%s:%s" % (g["year"], g["subject"], g["seen_on"]), "inspection",
                    "Inspection checklist: %s (%s fault)" % (g["title"].lower(), g["level"]),
                    "The %d inspection checklist (PGS-India Format-9) shows a %s fault under %d. %s:\n%s\n\n%s\n\nA plan to put it "
                    "right is in the Planner's Certification list. %s" % (
                        g["year"], g["level"], g["n"], g["title"], "\n".join("• " + f for f in g["faults"]),
                        "\n".join(g.get("evidence") or []),
                        "A major fault means no certificate is issued: fix it before the inspection." if g["level"] == "major"
                        else "A minor fault can lower PGS Green status."))
    return out


def run(con: sqlite3.Connection, now: Optional[dt.datetime] = None, factory: Optional[Factory] = None) -> List[str]:
    """Send what is due; returns the keys sent."""
    s = settings(con)
    if not (s["on"] and s["host"] and s["to"] and s["has_password"]):
        return []
    sent = json.loads(_meta(con, "mail_sent") or "[]")
    done = []
    for a in alerts(con, now):
        send(con, a["subject"], a["text"], factory)
        sent.append(a["key"])
        done.append(a["key"])
        _put(con, "mail_sent", sent[-1000:])
        _put(con, "mail_last", {"at": (now or dt.datetime.now()).isoformat(timespec="minutes"), "subject": a["subject"]})
        con.commit()
    return done
