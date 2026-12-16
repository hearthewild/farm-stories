"""Switching the farm's valves, motors and lights from the app, through Home Assistant (docs/studies/DEVICE-CONTROL.md).

The farm's home (the server or the farm's computer) talks to Home Assistant on the farm's own network with its REST
API and a long-lived token the farmer makes in Home Assistant (their profile › Security). Phones and other computers
never talk to Home Assistant themselves: they ask the farm, which checks, switches, keeps the timer and the log.

- farm_meta 'controls': {"url": "http://homeassistant.local:8123", "token": <sealed>} (the token is kept encrypted, the
  same way as the mail password, and never returned by the API).
- farm_meta 'control_links': {spot uid: "switch.borewell_motor"}: which Home Assistant switch each map spot is.
- farm_meta 'control_timers': {spot uid: {"until", "minutes", "by", "since", "entity"}}: what was switched on, and when
  it goes off. The engine checks every 15 seconds (tick()); after a restart, anything overdue is switched off at once.
  It is written before the switch is told to go on ("unsure" until an answer comes), so a lost answer can't leave a
  valve open without an end; and it stays until the switch itself says it is off ("off_at", "tries", "tried"): an off
  that isn't confirmed is sent again (_retry_due) and said on the Switches page.
- farm_meta 'control_log': the last LOG_KEEP starts and stops, with who did it. A valve's run also goes into the
  watering register (irrigation_runs) when it stops, so the water it gave is counted.

Pretend switches: a demo farm's 'controls' says {"url": "pretend:"}. Then nothing goes to Home Assistant: _pretend()
answers in its place from farm_meta 'pretend_states', so the demo shows valves, the motor, a light and sensors working
(with the same rules, timers, log and watering register) without any hardware. The header tank's level falls while
valves are open and rises while the motor runs; soil moisture goes up while its zone is watered and dries slowly.

Watering schedules: farm_meta 'control_schedules' [{uid, spot, at "06:00", minutes (None for a valve: as the
watering plan says for its zone, for this schedule's own days), every_days, skip_rain, on}], and the day each last ran
in 'control_schedule_runs' (with "<uid>:skip", a day whose time had passed when the schedule was made, and
"<uid>:tried", the last try that got no answer: tried again each minute within LATE_H). tick() starts each one once on its day, at its
time by the farm's clock (not more than LATE_H hours late: after a long power cut it is noted as missed, not run in
the heat of the day), valves before the motor; after RAIN_SKIP_MM of rain in two days it is noted as skipped.

Rules: a valve or a motor (borewell) is only ever switched on for a number of minutes (1..MAX_MINUTES); a motor is
refused while every linked valve is closed; closing the last open valve stops a running motor first. The app shows
the state Home Assistant reports, not the one asked for.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import mail as _mail
from . import plainjson as _plain

MAX_MINUTES = 240
LOG_KEEP = 200
TIMED = ("valve", "borewell")          # map kinds that are only ever switched on for a while
DOMAINS = ("switch", "light", "valve", "fan", "input_boolean", "cover")   # what can be switched
READ_ONLY = ("sensor", "binary_sensor")                                   # shown, not switched
SERVICES = {"valve": ("open_valve", "close_valve"), "cover": ("open_cover", "close_cover")}
LINKABLE = ("valve", "borewell", "switch", "sensor", "tank", "equipment", "gate")   # map kinds a switch can be
ON_STATES = ("on", "open", "opening")
OFF_STATES = ("off", "closed")         # only these confirm an off: not "closing", "unavailable" or no answer
NO_STATES = (None, "unavailable", "unknown")
SETTLE_S = 60                          # a switch may take this long to report what it was told
CONFIRM_TRIES = 6                      # half-second looks for an off before a switch is disconnected
QUICK_TRIES = 4                        # see _retry_due
GIVE_UP_H = 1                          # after this long without a confirmed off, a dead switch may be disconnected
PRETEND = "pretend:"
MQTT = ("mqtt://", "mqtts://")         # straight to an MQTT broker, without Home Assistant (mqtt.py)
LATE_H = 2                             # a schedule more than this many hours late is missed, not run
_ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]{1,120}$")
_AAD = b"farmstories-home-assistant"

# fetch(method, url, headers, body bytes or None) -> (status, parsed JSON or None); tests pass a fake Home Assistant
Fetch = Callable[[str, str, Dict[str, str], Optional[bytes]], Tuple[int, Any]]


class Unreachable(Exception):
    """Home Assistant couldn't be reached or refused: the words say what to do."""


class Refused(Unreachable):
    """It answered no, or nothing was sent: the switch certainly didn't move. (A plain Unreachable may be a lost
    answer: the switch may have moved all the same.)"""


class NoOpenValve(ValueError):
    """A motor asked to run against closed pipes."""


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def _iso(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _meta(con: sqlite3.Connection, k: str, default: Any) -> Any:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    try:
        return json.loads(r[0]) if r else default
    except ValueError:
        return default


def _put(con: sqlite3.Connection, k: str, v: Any) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", (k, json.dumps(v, ensure_ascii=False)))


def _seal(text: str) -> Dict[str, str]:
    import secrets
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    n = secrets.token_bytes(12)
    return {"nonce": n.hex(), "ct": AESGCM(_mail._key()).encrypt(n, text.encode(), _AAD).hex()}


def _unseal(sealed: Dict[str, str]) -> str:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        return AESGCM(_mail._key()).decrypt(bytes.fromhex(sealed["nonce"]), bytes.fromhex(sealed["ct"]), _AAD).decode()
    except (InvalidTag, ValueError, KeyError, TypeError) as ex:
        raise Refused("the saved Home Assistant token can't be read on this computer; paste it again in Settings") from ex


def _http(method: str, url: str, headers: Dict[str, str], body: Optional[bytes]) -> Tuple[int, Any]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as ex:
        return ex.code, None
    except (OSError, ValueError) as ex:
        raise Unreachable("Home Assistant can't be reached at that address (%s)" % getattr(ex, "reason", ex)) from ex


# ------------------------------------------------------------------ settings
def settings(con: sqlite3.Connection) -> Dict[str, Any]:
    s = _meta(con, "controls", {})
    if s.get("url") == PRETEND:
        return {"url": "", "has_token": False, "on": True, "pretend": True}
    if str(s.get("url") or "").startswith(MQTT):
        from . import mqtt as _mqtt
        return {"url": s["url"], "has_token": bool(s.get("token")), "on": True, "pretend": False, "mqtt": True,
                "user": s.get("user") or "", "connected": _mqtt.HUB.connected, "broker_error": _mqtt.HUB.error}
    return {"url": s.get("url") or "", "has_token": bool(s.get("token")), "on": bool(s.get("url") and s.get("token")),
            "pretend": False}


# ------------------------------------------------------------------ pretend switches (demo farms)
def _pretend(con: sqlite3.Connection, method: str, path: str, body: Any) -> Any:
    """Home Assistant's few answers Farm Stories uses, from the farm's own pretend states (see the module's notes)."""
    st = _meta(con, "pretend_states", {})
    now = _now()
    # sensors move with what is running, since they were last worked out
    last = st.get("_at")
    mins = 0.0
    if last:
        try:
            mins = max(0.0, (now - dt.datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
                             ).total_seconds() / 60)
        except ValueError:
            mins = 0.0
    on = lambda e: (st.get(e) or {}).get("state") in ON_STATES   # noqa: E731
    valves = [e for e in st if e.startswith("valve.") and on(e)]
    for e, v in st.items():
        if not isinstance(v, dict) or not e.startswith("sensor."):
            continue
        a = v.get("attributes") or {}
        x = float(v.get("state") or 0)
        if a.get("kind") == "tank":
            x += mins * (0.9 * on(a.get("filled_by", "")) - 0.35 * len(valves))
            x = min(100.0, max(4.0, x))
        elif a.get("kind") == "soil":
            x += mins * (0.25 if a.get("watered_by") in valves else -0.004)
            x = min(42.0, max(9.0, x))
        v["state"] = "%.1f" % x
    st["_at"] = _iso(now)
    if method == "GET" and path == "/api/":
        return {"message": "API running."}
    if method == "GET" and path == "/api/states":   # read only: asked without the farm's lock
        return [{"entity_id": e, **v} for e, v in st.items() if isinstance(v, dict)]
    if method == "GET" and path.startswith("/api/states/"):
        e = path[len("/api/states/"):]
        if e not in st:
            raise Refused("Home Assistant doesn't know that (%s)" % path)
        return {"entity_id": e, **st[e]}
    m = re.fullmatch(r"/api/services/([a-z_]+)/([a-z_]+)", path)
    if method == "POST" and m:
        e = (body or {}).get("entity_id")
        if e not in st:
            raise Refused("Home Assistant doesn't know that (%s)" % e)
        svc = m.group(2)
        st[e]["state"] = ("open" if e.startswith("valve.") else "on") if svc in ("turn_on", "open_valve", "open_cover") else (
            "closed" if e.startswith("valve.") else "off")
        st[e]["last_changed"] = _iso(now)
        _put(con, "pretend_states", st)
        return []
    raise Refused("Home Assistant doesn't know that (%s)" % path)


def pretend(con: sqlite3.Connection, devices: List[Tuple[str, str, str, Dict[str, Any]]]) -> None:
    """Turn on pretend switches for a demo farm: devices are (spot uid, entity, friendly name, extra attributes).
    Switches start off; a sensor's extra attributes carry its starting value as 'value'."""
    st: Dict[str, Any] = {}
    links = {}
    for spot, eid, name, extra in devices:
        extra = dict(extra)
        value = extra.pop("value", None)
        dom = eid.split(".", 1)[0]
        state = ("%.1f" % value) if dom == "sensor" else ("closed" if dom == "valve" else "off")
        st[eid] = {"state": state, "attributes": {"friendly_name": name, **extra}, "last_changed": _iso(_now())}
        if spot:
            links[spot] = eid
    st["_at"] = _iso(_now())
    _put(con, "controls", {"url": PRETEND})
    _put(con, "pretend_states", st)
    _put(con, "control_links", links)


def _call(con: sqlite3.Connection, method: str, path: str, body: Any = None, fetch: Optional[Fetch] = None,
          url: Optional[str] = None, token: Optional[str] = None) -> Any:
    s = _meta(con, "controls", {})
    if not url and s.get("url") == PRETEND:
        return _pretend(con, method, path, body)
    if not url and str(s.get("url") or "").startswith(MQTT):
        from . import mqtt as _mqtt
        try:
            return _mqtt.call(method, path, body)
        except _mqtt.NotSent as ex:
            raise Refused(str(ex)) from ex
        except _mqtt.MqttError as ex:
            raise Unreachable(str(ex)) from ex
    url = (url or s.get("url") or "").rstrip("/")
    if not url or not (token or s.get("token")):
        raise Refused("Home Assistant isn't set up: add its address and a token in Settings › Switches")
    token = token or _unseal(s["token"])
    st, out = (fetch or _http)(method, url + path, {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
                               json.dumps(body).encode() if body is not None else None)
    if st == 401:
        raise Refused("Home Assistant didn't accept the token: make a new long-lived token in Home Assistant "
                          "(your profile › Security) and paste it in Settings")
    if st == 404:
        raise Refused("Home Assistant doesn't know that (%s)" % path)
    if st >= 400:
        raise Unreachable("Home Assistant had a problem (%d)" % st)
    return out


def save_settings(con: sqlite3.Connection, body: Dict[str, Any], fetch: Optional[Fetch] = None) -> Dict[str, Any]:
    """Save the address and token after checking that Home Assistant answers with them. An empty address turns it off."""
    url = str(body.get("url") or "").strip().rstrip("/")
    if not url:
        _off_first(con, list(_meta(con, "control_timers", {})), fetch)   # nothing could switch them off afterwards
        con.execute("DELETE FROM farm_meta WHERE key IN ('controls')")
        con.commit()
        return settings(con)
    if url.startswith(MQTT):
        return _save_mqtt(con, url, body)
    if not re.match(r"^https?://[^\s/]+(:\d+)?(/[^\s]*)?$", url):
        raise ValueError("the address looks like http://homeassistant.local:8123")
    old = _meta(con, "controls", {})
    token = str(body.get("token") or "").strip()
    if not token:
        if not old.get("token") or old.get("url") != url:
            raise ValueError("paste a long-lived token from Home Assistant (your profile › Security)")
        token = _unseal(old["token"])
    if len(token) > 2000 or re.search(r"\s", token):
        raise ValueError("that doesn't look like a Home Assistant token")
    out = _call(con, "GET", "/api/", fetch=fetch, url=url, token=token)
    if not isinstance(out, dict) or "message" not in out:
        raise Unreachable("that address answered, but not as Home Assistant does")
    if not str(old.get("url") or "").startswith("http"):   # from a broker or pretend switches: other names over there
        _off_first(con, list(_meta(con, "control_timers", {})), fetch)
    _put(con, "controls", {"url": url, "token": _seal(token)})
    con.commit()
    return settings(con)


def _save_mqtt(con: sqlite3.Connection, url: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """An MQTT broker's address, with a user name and password if it asks for them (the password kept sealed)."""
    from . import mqtt as _mqtt
    if not re.match(r"^mqtts?://[^\s/@]+(:\d+)?/?$", url):
        raise ValueError("the address looks like mqtt://192.168.1.20:1883 (put the user name and password in their boxes)")
    old = _meta(con, "controls", {})
    user = str(body.get("user") or "").strip()
    pw = str(body.get("token") or body.get("password") or "")
    if not pw and old.get("token") and old.get("url") == url and old.get("user", "") == user:
        pw = _unseal(old["token"])
    if pw and not user:
        raise ValueError("a broker password goes with a user name")
    try:
        _mqtt.check(url, user or None, pw or None)
    except _mqtt.MqttError as ex:
        raise Unreachable(str(ex)) from ex
    if not str(old.get("url") or "").startswith(MQTT):
        _off_first(con, list(_meta(con, "control_timers", {})))
    row: Dict[str, Any] = {"url": url, "user": user}
    if pw:
        row["token"] = _seal(pw)
    _put(con, "controls", row)
    con.commit()
    return settings(con)


def broker(con: sqlite3.Connection) -> Optional[Tuple[str, str, str]]:
    """The MQTT broker's address, user and password when the farm's switches go straight to one, else None."""
    s = _meta(con, "controls", {})
    if not str(s.get("url") or "").startswith(MQTT):
        return None
    return s["url"], s.get("user") or "", _unseal(s["token"]) if s.get("token") else ""


# ------------------------------------------------------------------ what there is
def _states(con: sqlite3.Connection, fetch: Optional[Fetch] = None) -> Dict[str, Dict[str, Any]]:
    out = _call(con, "GET", "/api/states", fetch=fetch) or []
    return {s["entity_id"]: s for s in out if isinstance(s, dict) and s.get("entity_id")}


def entities(con: sqlite3.Connection, fetch: Optional[Fetch] = None) -> Dict[str, Any]:
    """Home Assistant's switches, lights, valves and sensors, for linking to the map."""
    xs = []
    for eid, s in sorted(_states(con, fetch).items()):
        dom = eid.split(".", 1)[0]
        if dom in DOMAINS or dom in READ_ONLY:
            a = s.get("attributes") or {}
            xs.append({"entity": eid, "name": a.get("friendly_name") or eid, "state": s.get("state"), "domain": dom,
                       "unit": a.get("unit_of_measurement"), "can_switch": dom in DOMAINS})
    return {"entities": xs}


def _spots(con: sqlite3.Connection, uids: List[str], gone: bool = False) -> Dict[str, Dict[str, Any]]:
    """The map's places by uid; with `gone`, also those removed from the map (to switch one off)."""
    if not uids:
        return {}
    q = "SELECT uid, name, layer, attrs FROM spots WHERE %suid IN (%s)" % ("" if gone else "deleted_at IS NULL AND ",
                                                                                ",".join("?" * len(uids)))
    return {u: {"name": n or l, "layer": l, "attrs": json.loads(a or "{}")} for u, n, l, a in con.execute(q, uids)}


def overview(con: sqlite3.Connection, fetch: Optional[Fetch] = None) -> Dict[str, Any]:
    """Each linked map spot with what Home Assistant says it is doing now, the timers, and the recent log."""
    links = _meta(con, "control_links", {})
    timers = _meta(con, "control_timers", {})
    spots = _spots(con, list(links))
    out: Dict[str, Any] = {**settings(con), "devices": [], "log": _meta(con, "control_log", [])[-30:][::-1], "error": None}
    states: Dict[str, Dict[str, Any]] = {}
    if out["on"] and links:
        try:
            states = _states(con, fetch)
        except Unreachable as ex:
            out["error"] = str(ex)
    for uid, eid in links.items():
        sp = spots.get(uid)
        if not sp:
            continue
        s = states.get(eid)
        a = (s or {}).get("attributes") or {}
        dom = eid.split(".", 1)[0]
        out["devices"].append({
            "uid": uid, "name": sp["name"], "layer": sp["layer"], "entity": eid, "domain": dom,
            "can_switch": dom in DOMAINS, "timed": sp["layer"] in TIMED,
            "state": s.get("state") if s and s.get("state") not in NO_STATES else None, "on": bool(s and s.get("state") in ON_STATES),
            "unit": a.get("unit_of_measurement"), "since": s.get("last_changed") if s else None,
            "timer": timers.get(uid), "fills": _fills(con, uid) if sp["layer"] == "borewell" else None})
    out["places"] = [{"uid": u, "name": n or l, "layer": l} for u, n, l in con.execute(
        "SELECT uid, name, layer FROM spots WHERE deleted_at IS NULL AND layer IN (%s) ORDER BY layer, name"
        % ",".join("?" * len(LINKABLE)), LINKABLE) if u not in links]
    out["schedules"] = schedules(con)
    out["tanks"] = [{"uid": u, "name": n or "Tank"} for u, n in con.execute(
        "SELECT uid, name FROM spots WHERE layer='tank' AND deleted_at IS NULL UNION ALL "
        "SELECT uid, name FROM areas WHERE layer='tank' AND deleted_at IS NULL ORDER BY 2")]
    out["notes"] = _timer_notes(con, timers, states)
    for _u, n, v in _tanks(con, states):
        if v >= FULL_PCT:
            out["notes"].append("%s is full (%.0f %%)." % (n, v))
        elif v < LOW_PCT:
            out["notes"].append("%s is nearly empty (%.0f %%): the plants' water may run short." % (n, v))
    out["devices"].sort(key=lambda d: (d["layer"] != "borewell", d["layer"] != "valve", d["name"].lower()))
    return out


def _clock(con: sqlite3.Connection, iso: str) -> str:
    from . import counts as _counts
    return _when(iso).astimezone(_counts.farm_tz(con)).strftime("%H:%M")


def _timer_notes(con: sqlite3.Connection, timers: Dict[str, Any], states: Dict[str, Dict[str, Any]]) -> List[str]:
    """What a person should go and look at: an off that isn't confirmed, an on that got no answer."""
    out = []
    spots = _spots(con, list(timers), gone=True)
    for u, t in timers.items():
        name = (spots.get(u) or {}).get("name") or t.get("entity") or "A switch"
        if t.get("off_at") and (t.get("failed") or (t.get("tries") or 0) > 1):
            out.append("%s was told to switch off at %s but hasn't said that it is off. Farm Stories keeps trying: look at "
                       "it on the farm, and switch it off by hand if it is still on." % (name, _clock(con, t["off_at"])))
        elif t.get("unsure") and t.get("until") and (states.get(t.get("entity") or "") or {}).get("state") in NO_STATES:
            out.append("%s was told to switch on but didn't answer: it may be on. Farm Stories switches it off at %s."
                       % (name, _clock(con, t["until"])))
    return out


def _off_first(con: sqlite3.Connection, spots: List[str], fetch: Optional[Fetch] = None,
               now: Optional[dt.datetime] = None) -> None:
    """Before a switch is disconnected: switch off what Farm Stories left running there, and refuse if it doesn't say
    it is off, as nothing could switch it off afterwards. A switch that is gone for good can be let go GIVE_UP_H
    after the first try (the Switches page has said so all that time)."""
    for spot in spots:
        t = _meta(con, "control_timers", {}).get(spot)
        if not t:
            continue
        if t.get("until") or t.get("off_at"):          # a light that stays on is just let go
            try:
                switch(con, spot, False, by="Farm Stories (disconnecting)", fetch=fetch, now=now)
                for _ in range(CONFIRM_TRIES):
                    if spot not in _meta(con, "control_timers", {}):
                        break
                    time.sleep(0.5)                    # it may take a moment to report
                    if _reported(con, t.get("entity") or "", fetch) in OFF_STATES:
                        switch(con, spot, False, fetch=fetch, now=now)
            except (Unreachable, KeyError) as ex:
                why = str(ex).strip("'\"")
            else:
                why = "it hasn't said that it is off"
            t = _meta(con, "control_timers", {}).get(spot)
            if t and t.get("off_at") and (now or _now()) - _when(t["off_at"]) < dt.timedelta(hours=GIVE_UP_H):
                raise ValueError("It may still be running, so it stays connected until it is switched off (%s). If the "
                                 "switch is gone for good, see to the valve or motor by hand: it can be disconnected "
                                 "an hour after the first try." % why)
        ts = _meta(con, "control_timers", {})
        if ts.pop(spot, None) is not None:
            _put(con, "control_timers", ts)
            con.commit()


def link(con: sqlite3.Connection, spot: str, entity: Optional[str], fetch: Optional[Fetch] = None,
         now: Optional[dt.datetime] = None) -> Dict[str, Any]:
    """Say which Home Assistant switch a map spot is (or none). What is running there is switched off first."""
    if not _spots(con, [spot]):
        raise KeyError("no such place on the map")
    links = _meta(con, "control_links", {})
    if entity:
        if not _ENTITY.match(entity):
            raise ValueError("a Home Assistant name looks like switch.borewell_motor")
    if links.get(spot) != entity:
        _off_first(con, [spot], fetch, now)
    if entity:
        links[spot] = entity
    else:
        links.pop(spot, None)
    _put(con, "control_links", links)
    con.commit()
    return {"links": links}


# ------------------------------------------------------------------ switching
def _log(con: sqlite3.Connection, what: str, spot: str, name: str, by: str, ok: bool = True, words: str = "") -> None:
    log = _meta(con, "control_log", [])
    log.append({"at": _iso(_now()), "what": what, "spot": spot, "name": name, "by": by[:80], "ok": ok, "words": words[:300]})
    _put(con, "control_log", log[-LOG_KEEP:])


def _service(eid: str, on: bool) -> str:
    dom = eid.split(".", 1)[0]
    on_s, off_s = SERVICES.get(dom, ("turn_on", "turn_off"))
    return "/api/services/%s/%s" % (dom, on_s if on else off_s)


def _when(iso: str) -> dt.datetime:
    return dt.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def _reported(con: sqlite3.Connection, eid: str, fetch: Optional[Fetch] = None) -> Optional[str]:
    """What the switch says it is now, or None when that can't be read."""
    try:
        return (_call(con, "GET", "/api/states/" + eid, fetch=fetch) or {}).get("state")
    except Unreachable:
        return None


def _running(state: Optional[str], t: Optional[Dict[str, Any]], now: dt.datetime) -> bool:
    """Is it on: as it reports, or, while its report can't have come yet (or it gives none), by its running timer."""
    if state in ON_STATES:
        return True
    if not t or not t.get("until") or t["until"] <= _iso(now) or t.get("off_at"):
        return False
    return state in NO_STATES or now - _when(t.get("asked") or t["since"]) < dt.timedelta(seconds=SETTLE_S)


def _record_run(con: sqlite3.Connection, spot: str, sp: Dict[str, Any], timer: Dict[str, Any], end: dt.datetime) -> None:
    """A valve that ran goes into the watering register, so the water it gave is counted."""
    if sp["layer"] != "valve":
        return
    try:
        start = _when(timer["since"])
    except (KeyError, ValueError, TypeError):
        return
    minutes = round((end - start).total_seconds() / 60, 1)
    if minutes < 0.5:
        return
    from . import book as _book
    from . import counts as _counts
    local = start.astimezone(_counts.farm_tz(con))      # the farm's clock: a server's is UTC
    zone = sp["attrs"].get("zone")
    try:
        _book.add(con, "irrigation_runs", {"day": local.date().isoformat(), "start": local.strftime("%H:%M"),
                                           "minutes": minutes, "zone_uid": zone if isinstance(zone, str) else None,
                                           "notes": "%s, switched from Farm Stories by %s." % (sp["name"], timer.get("by") or "someone")})
    except Exception:  # noqa: BLE001 - the log line is already kept; the register is a convenience
        pass


def switch(con: sqlite3.Connection, spot: str, on: bool, minutes: Optional[float] = None, by: str = "someone",
           fetch: Optional[Fetch] = None, now: Optional[dt.datetime] = None) -> Dict[str, Any]:
    now = now or _now()
    links = _meta(con, "control_links", {})
    timers = _meta(con, "control_timers", {})
    # an off goes to what was switched on, even if the place was unlinked or removed from the map since
    eid = (not on and (timers.get(spot) or {}).get("entity")) or links.get(spot)
    if not eid:
        raise KeyError("this place isn't linked to a Home Assistant switch")
    if eid.split(".", 1)[0] not in DOMAINS:
        raise ValueError("this is a sensor: it can be read, not switched")
    sp = _spots(con, [spot], gone=not on).get(spot)
    if not sp and not on and spot in timers:
        sp = {"name": eid, "layer": "", "attrs": {}}
    if not sp:
        raise KeyError("no such place on the map")
    if not on:
        return _switch_off(con, spot, sp, eid, by, fetch, now)
    if minutes in (None, "", 0) and sp["layer"] in TIMED:
        raise ValueError("say for how many minutes: a valve or a motor is never left on without an end")
    if minutes not in (None, "", 0):
        try:
            minutes = float(minutes)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            raise ValueError("minutes is a number")
        if not 1 <= minutes <= MAX_MINUTES:
            raise ValueError("between 1 and %d minutes" % MAX_MINUTES)
    if sp["layer"] == "borewell" and not _fills(con, spot):
        valves = [u for u, s in _spots(con, list(links)).items() if s["layer"] == "valve"]
        if valves:
            st = _states(con, fetch)
            # a valve just opened may not have reported yet; one that never answered doesn't count as open
            if not any(_running((st.get(links[u]) or {}).get("state"),
                                None if (timers.get(u) or {}).get("unsure") else timers.get(u), now) for u in valves):
                raise NoOpenValve("open a valve first: the motor would run against closed pipes")
    old = timers.get(spot)
    t: Dict[str, Any] = {"since": _iso(now), "by": by[:80], "minutes": minutes or None, "entity": eid, "asked": _iso(now),
                         "until": _iso(now + dt.timedelta(minutes=float(minutes))) if minutes else None}
    unsure = {"unsure": True}                            # until an answer comes
    if old and not old.get("off_at") and _running(_reported(con, eid, fetch), old, now):
        # already on: it started when it started, and whichever end is later stands
        t["since"] = old.get("since") or t["since"]
        unsure = {"unsure": True} if old.get("unsure") else {}
        if not old.get("until") or (t["until"] and old["until"] > t["until"]):
            t["until"], t["minutes"] = old.get("until"), old.get("minutes")
    # The end is written down before the switch is told: if the answer is lost, or this computer stops here, it
    # still goes off on time.
    if t["until"]:
        _put(con, "control_timers", dict(timers, **{spot: dict(t, **unsure)}))
        con.commit()
    body: Dict[str, Any] = {"entity_id": eid}
    if t["until"] and str(_meta(con, "controls", {}).get("url") or "").startswith(MQTT):
        body["minutes"] = (_when(t["until"]) - now).total_seconds() / 60      # for the board's own off-timer
    try:
        _call(con, "POST", _service(eid, True), body, fetch=fetch)
    except Unreachable as ex:
        words = str(ex)
        if isinstance(ex, Refused):                    # it certainly didn't go on: as it was before
            _put(con, "control_timers", timers)
        elif t["until"]:
            words += ". It may have gone on all the same: Farm Stories switches it off at %s" % _clock(con, t["until"])
        _log(con, "on", spot, sp["name"], by, ok=False, words=words)
        con.commit()
        raise type(ex)(words) from ex
    timers[spot] = t
    _put(con, "control_timers", timers)
    _log(con, "on", spot, sp["name"], by, words=("for %g minutes" % minutes) if minutes else "")
    con.commit()
    s = _reported(con, eid, fetch)      # it may take a moment to report
    return {"uid": spot, "state": s, "on": s in ON_STATES, "timer": t}


def _switch_off(con: sqlite3.Connection, spot: str, sp: Dict[str, Any], eid: str, by: str, fetch: Optional[Fetch],
                now: dt.datetime) -> Dict[str, Any]:
    """Switch off, and keep the timer until the switch itself says it is off (tick() sends it again)."""
    timers = _meta(con, "control_timers", {})
    t = timers.get(spot) or {"since": None, "by": by[:80], "minutes": None, "until": None, "entity": eid}
    again = bool(t.get("off_at"))
    end = now
    said = _reported(con, eid, fetch) if again or t.get("unsure") else None
    went_on = said in ON_STATES and bool(t.pop("unsure", None))     # so it did go on: the water counts
    if went_on or not by.startswith("Farm Stories"):
        _no_second_start(con, spot, now)
    if not (again and said in OFF_STATES):
        t.update(off_at=t.get("off_at") or _iso(now), off_by=t.get("off_by") or by[:80], tried=_iso(now),
                 tries=(t.get("tries") or 0) + 1)
        try:
            if sp["layer"] == "valve":
                _motor_first(con, spot, fetch, now)
            _call(con, "POST", _service(eid, False), {"entity_id": eid}, fetch=fetch)
        except Unreachable as ex:
            if not t.get("failed"):                     # said once, not at every try
                _log(con, "off", spot, sp["name"], by, ok=False, words=str(ex))
            t["failed"] = True
            _put(con, "control_timers", dict(_meta(con, "control_timers", {}), **{spot: t}))
            con.commit()
            raise
        t["sent"] = _iso(now)
        said = _reported(con, eid, fetch)
    else:                                               # it went off since the last try
        end = min(now, _when(t.get("sent") or t.get("until") or _iso(now)))
    timers = _meta(con, "control_timers", {})           # read again: the motor's may have gone
    if said in OFF_STATES:
        timers.pop(spot, None)
        if t.get("since") and not t.get("unsure"):
            _record_run(con, spot, sp, t, end)
    else:
        timers[spot] = t
    _put(con, "control_timers", timers)
    if not again or (said in OFF_STATES and t.get("failed")):
        _log(con, "off", spot, sp["name"], t.get("off_by") or by)
    elif t["tries"] == QUICK_TRIES and not t.get("failed"):
        _log(con, "off", spot, sp["name"], by, ok=False, words="it hasn't said that it is off: look at it on the farm")
        t["failed"] = True
        _put(con, "control_timers", timers)
    con.commit()
    return {"uid": spot, "state": said, "on": said in ON_STATES, "timer": timers.get(spot)}


def _motor_first(con: sqlite3.Connection, valve: str, fetch: Optional[Fetch], now: dt.datetime) -> None:
    """Closing the last open valve: a running motor is stopped before it."""
    links, timers = _meta(con, "control_links", {}), _meta(con, "control_timers", {})
    others = {u: s for u, s in _spots(con, list(links)).items() if u != valve}
    motors = [u for u, s in others.items() if s["layer"] == "borewell" and not _fills(con, u)]
    if not motors:
        return
    try:
        st = _states(con, fetch)
    except Unreachable:
        st = {}                                         # go by the timers
    said = lambda u: (st.get(links[u]) or {}).get("state")   # noqa: E731
    if any(s["layer"] == "valve" and _running(said(u), None if (timers.get(u) or {}).get("unsure") else timers.get(u), now)
           for u, s in others.items()):
        return
    for u in motors:
        if _running(said(u), timers.get(u), now):
            switch(con, u, False, by="Farm Stories (last valve closing)", fetch=fetch, now=now)


def _no_second_start(con: sqlite3.Connection, spot: str, now: dt.datetime) -> None:
    """A schedule's start that got no answer isn't tried again today once the switch ran, or a person switched it off."""
    from . import counts as _counts
    runs = _meta(con, "control_schedule_runs", {})
    day = now.astimezone(_counts.farm_tz(con)).date().isoformat()
    waiting = [x["uid"] for x in _meta(con, "control_schedules", [])
               if x["spot"] == spot and runs.pop(x["uid"] + ":tried", None)]
    for u in waiting:
        runs[u + ":skip"] = day
    if waiting:
        _put(con, "control_schedule_runs", runs)


def _retry_due(t: Dict[str, Any], now: dt.datetime) -> bool:
    """An unconfirmed off is sent again at each check (15 seconds) QUICK_TRIES times, then once a minute for an hour,
    then every five minutes until the switch says it is off."""
    if (t.get("tries") or 0) < QUICK_TRIES:
        return True
    gap = 60 if now - _when(t["off_at"]) < dt.timedelta(hours=1) else 300
    return (now - _when(t["tried"])).total_seconds() >= gap


# ------------------------------------------------------------------ watering advice and schedules
def _zone_valves(con: sqlite3.Connection) -> Dict[str, str]:
    """Valve name on the map -> its spot uid."""
    return {n: u for u, n in con.execute("SELECT uid, name FROM spots WHERE layer='valve' AND deleted_at IS NULL")}


WET_PCT = 30.0       # a soil probe at or above this (% water by volume) says the zone needs no water yet
FULL_PCT = 98.0      # a tank at or above this is full
LOW_PCT = 15.0       # a tank under this is nearly empty


def _sensor_value(st: Dict[str, Dict[str, Any]], eid: str) -> Optional[float]:
    try:
        return _plain.number((st.get(eid) or {}).get("state"))
    except (TypeError, ValueError):
        return None


def _soil_probes(con: sqlite3.Connection) -> List[Tuple[str, str, float, float, Dict[str, Any]]]:
    """Linked soil moisture sensors on the map: (spot, entity, x, y, spot attrs)."""
    from .gpkg import blob_to_geojson
    links = _meta(con, "control_links", {})
    out = []
    for uid, name, geom, attrs in con.execute("SELECT uid, COALESCE(name,''), geom, attrs FROM spots WHERE deleted_at IS NULL "
                                              "AND layer='sensor'"):
        eid = links.get(uid) or ""
        if not eid.startswith("sensor.") or not re.search(r"soil|moist", (eid + " " + name).lower()):
            continue
        g = blob_to_geojson(geom) if geom else None
        if g and g.get("type") == "Point":
            out.append((uid, eid, g["coordinates"][0], g["coordinates"][1], json.loads(attrs or "{}")))
    return out


def watering(con: sqlite3.Connection, today: Optional[dt.date] = None, fetch: Optional[Fetch] = None) -> Dict[str, Any]:
    """Each drip zone's minutes for the next watering (water.zone_runs), with its valve on the map and whether the
    valve is connected, so the app can offer "Water now". A soil probe inside a zone that says the soil is still wet
    (WET_PCT, or the probe's own 'wet_pct') skips that zone."""
    from . import counts as _counts
    from . import water as _water
    from .gpkg import blob_to_geojson, polygon_contains
    out = _water.zone_runs(con, today or _counts.today(con))
    valves, links = _zone_valves(con), _meta(con, "control_links", {})
    probes = _soil_probes(con) if settings(con)["on"] else []
    st: Dict[str, Dict[str, Any]] = {}
    if probes:
        try:
            st = _states(con, fetch)
        except Unreachable:
            st = {}
    for z in out["zones"]:
        z["spot"] = valves.get(z.get("valve") or "")
        z["linked"] = bool(z["spot"] and z["spot"] in links)
        z["soil_pct"], z["skip"], z["why"] = None, False, None
        if not probes:
            continue
        row = con.execute("SELECT geom FROM areas WHERE uid=?", (z["uid"],)).fetchone()
        g = blob_to_geojson(row[0]) if row and row[0] else None
        for _spot, eid, x, y, attrs in probes:
            v = _sensor_value(st, eid)
            if v is None or not g or not polygon_contains(g, x, y):
                continue
            z["soil_pct"] = v
            wet = float(attrs.get("wet_pct") or WET_PCT)
            if v >= wet:
                z["skip"], z["why"] = True, "the soil is still wet (%.0f %%, wet from %.0f %%)" % (v, wet)
    return out


def _plan_zone(con: sqlite3.Connection, spot: str, today: dt.date, fetch: Optional[Fetch] = None) -> Optional[Dict[str, Any]]:
    for z in watering(con, today, fetch)["zones"]:
        if z["spot"] == spot:
            return z
    return None




def schedules(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    spots = _spots(con, [x["spot"] for x in _meta(con, "control_schedules", [])])
    runs = _meta(con, "control_schedule_runs", {})       # the day each last ran (kept apart: not an edit to undo)
    out = []
    for x in _meta(con, "control_schedules", []):
        sp = spots.get(x["spot"])
        out.append(dict(x, last=runs.get(x["uid"]), name=sp["name"] if sp else "(removed from the map)",
                        layer=sp["layer"] if sp else None))
    return sorted(out, key=lambda x: (x["at"], x.get("layer") == "borewell", x["name"]))


def save_schedule(con: sqlite3.Connection, body: Dict[str, Any], now: Optional[dt.datetime] = None) -> Dict[str, Any]:
    """Add or change a schedule; {"uid", "delete": true} removes it."""
    from . import counts as _counts
    xs = _meta(con, "control_schedules", [])
    uid = str(body.get("uid") or "")
    if body.get("delete"):
        xs = [x for x in xs if x["uid"] != uid]
        _put(con, "control_schedules", xs)
        con.commit()
        return {"schedules": schedules(con)}
    spot = str(body.get("spot") or "")
    links = _meta(con, "control_links", {})
    if spot not in links:
        raise ValueError("pick a place that is connected to a switch")
    sp = _spots(con, [spot]).get(spot)
    if not sp:
        raise KeyError("no such place on the map")
    if links[spot].split(".", 1)[0] not in DOMAINS:
        raise ValueError("this is a sensor: it can be read, not switched")
    at = str(body.get("at") or "")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
        raise ValueError("the time looks like 06:00")
    minutes = body.get("minutes")
    if minutes in (None, "", 0):
        minutes = None
        if sp["layer"] != "valve":
            raise ValueError("say for how many minutes (only a valve can go by the watering plan)")
    else:
        try:
            minutes = float(minutes)
        except (TypeError, ValueError):
            raise ValueError("minutes is a number")
        if not 1 <= minutes <= MAX_MINUTES:
            raise ValueError("between 1 and %d minutes" % MAX_MINUTES)
    try:
        every = int(body.get("every_days") or 1)
    except (TypeError, ValueError):
        raise ValueError("every how many days is a number")
    if not 1 <= every <= 30:
        raise ValueError("every 1 to 30 days")
    from . import ids as _ids
    row = {"uid": uid or _ids.uuid4().hex, "spot": spot, "at": at, "minutes": minutes, "every_days": every,
           "skip_rain": body.get("skip_rain") is not False, "on": body.get("on") is not False}
    old = next((x for x in xs if x["uid"] == row["uid"]), None)
    if old:
        xs = [row if x["uid"] == row["uid"] else x for x in xs]
    else:
        xs.append(row)
    _put(con, "control_schedules", xs)
    # Made, resumed or moved after its time today: it starts at its next time, not now.
    now = now or _now()
    local = now.astimezone(_counts.farm_tz(con))
    if row["on"] and not (old and old.get("on") and old["at"] == at):
        runs = _meta(con, "control_schedule_runs", {})
        runs.pop(row["uid"] + ":tried", None)
        runs.pop(row["uid"] + ":skip", None)
        if at < local.strftime("%H:%M"):
            runs[row["uid"] + ":skip"] = local.date().isoformat()
        _put(con, "control_schedule_runs", runs)
    con.commit()
    return {"schedules": schedules(con)}


def _plan_minutes(zone: Optional[Dict[str, Any]], every: int) -> Optional[int]:
    """The plan's minutes are for the plan's own days between waterings: a schedule with other days gets its share."""
    if not zone or not zone.get("minutes"):
        return None
    return int(min(MAX_MINUTES, max(1, round(zone["minutes"] * every / (zone.get("every_days") or 1)))))


def _went_on(con: sqlite3.Connection, spot: str, by: str, fetch: Optional[Fetch]) -> bool:
    """After a start whose answer was lost: did it go on all the same? Raises Unreachable while that can't be told."""
    timers = _meta(con, "control_timers", {})
    t = timers.get(spot) or {}
    if not t.get("unsure") or t.get("by") != by:
        return False
    s = (_call(con, "GET", "/api/states/" + t["entity"], fetch=fetch) or {}).get("state")
    if s in NO_STATES:
        raise Unreachable("the switch doesn't say whether it is on")
    if s not in ON_STATES:
        return False
    t.pop("unsure")
    _put(con, "control_timers", timers)
    return True


def run_schedules(con: sqlite3.Connection, fetch: Optional[Fetch] = None, now: Optional[dt.datetime] = None) -> List[str]:
    """Start what is due now (see the module's notes). Returns the schedules acted on (run, skipped or missed)."""
    from . import counts as _counts
    from . import water as _water
    now = now or _now()
    local = now.astimezone(_counts.farm_tz(con))
    day, hm = local.date(), local.strftime("%H:%M")
    done = []
    rain = None
    waiting = down = False                               # something due got no answer yet; nothing answers just now
    for x in schedules(con):
        runs = _meta(con, "control_schedule_runs", {})
        if (not x.get("on") or not x.get("layer") or x["at"] > hm or x.get("last") == day.isoformat()
                or runs.get(x["uid"] + ":skip") == day.isoformat()):
            continue
        if x.get("last"):
            try:
                if (day - dt.date.fromisoformat(x["last"])).days < int(x.get("every_days") or 1):
                    continue
            except ValueError:
                pass
        due = dt.datetime.combine(day, dt.time(*map(int, x["at"].split(":"))), tzinfo=local.tzinfo)
        what = "%s at %s" % (x["name"], x["at"])
        by = "Schedule (%s)" % x["at"]
        tried = runs.get(x["uid"] + ":tried")            # the last try that got no answer
        tried = _when(tried) if tried and _when(tried) >= due else None
        if (local - due).total_seconds() > LATE_H * 3600:
            _log(con, "on", x["spot"], x["name"], by, ok=False,
                 words="missed: the switch didn't answer for %d hours" % LATE_H if tried
                 else "missed: the farm's computer was off at %s" % x["at"])
        elif down or (tried and (now - tried).total_seconds() < 60):
            waiting = True
            continue
        else:
            if x.get("skip_rain"):
                rain = _water.recent_rain(con, day) if rain is None else rain
            zone = _plan_zone(con, x["spot"], day, fetch) if x.get("layer") == "valve" else None
            if x.get("skip_rain") and rain is not None and rain >= _water.RAIN_SKIP_MM:
                _log(con, "on", x["spot"], x["name"], by, ok=True, words="skipped: %.0f mm of rain in two days" % rain)
            elif zone and zone.get("skip"):
                _log(con, "on", x["spot"], x["name"], by, ok=True, words="skipped: %s" % zone["why"])
            else:
                minutes = x.get("minutes") or _plan_minutes(zone, int(x.get("every_days") or 1))
                log = _meta(con, "control_log", [])
                try:
                    if not minutes:
                        raise ValueError("the watering plan has no minutes for this zone")
                    if not (tried and _went_on(con, x["spot"], by, fetch)):      # never told twice
                        switch(con, x["spot"], True, minutes, by=by, fetch=fetch, now=now)
                except (Unreachable, NoOpenValve) as ex:
                    if isinstance(ex, Unreachable) or waiting:     # the valve this motor waits for may still answer
                        waiting = True
                        down = isinstance(ex, Unreachable) and not isinstance(ex, Refused)
                        if tried:                       # said once, not at every try
                            _put(con, "control_log", log)
                        elif len(_meta(con, "control_log", [])) == len(log) < LOG_KEEP:    # not logged by switch()
                            _log(con, "on", x["spot"], x["name"], by, ok=False, words=str(ex))
                        runs = _meta(con, "control_schedule_runs", {})
                        runs[x["uid"] + ":tried"] = _iso(now)
                        _put(con, "control_schedule_runs", runs)
                        con.commit()
                        continue
                    _log(con, "on", x["spot"], x["name"], by, ok=False, words=str(ex))
                except (ValueError, KeyError) as ex:
                    _log(con, "on", x["spot"], x["name"], by, ok=False, words=str(ex).strip("'\""))
        runs = _meta(con, "control_schedule_runs", {})
        runs.pop(x["uid"] + ":tried", None)
        runs.pop(x["uid"] + ":skip", None)
        runs[x["uid"]] = day.isoformat()
        _put(con, "control_schedule_runs", runs)
        con.commit()
        done.append(what)
    return done


def _drop_timer(con: sqlite3.Connection, spot: str) -> None:
    ts = _meta(con, "control_timers", {})
    ts.pop(spot, None)
    _put(con, "control_timers", ts)
    con.commit()


def tick(con: sqlite3.Connection, fetch: Optional[Fetch] = None, now: Optional[dt.datetime] = None) -> List[str]:
    """Switch off whatever's time is up. Returns the spots that say they are off (the others are tried again)."""
    now = now or _now()
    done = []
    for spot, t in list(_meta(con, "control_timers", {}).items()):
        until = t.get("until")
        sp = _spots(con, [spot], gone=True).get(spot) or {}
        if t.get("off_at"):
            if not _retry_due(t, now):
                continue
            if sp.get("layer") not in TIMED and not until and now - _when(t["off_at"]) > dt.timedelta(hours=GIVE_UP_H):
                _drop_timer(con, spot)     # a light nobody timed: not fought over for ever
                continue
        elif not until or until > _iso(now):
            continue
        try:
            r = switch(con, spot, False, by="Farm Stories (time up)", fetch=fetch, now=now)
            if not r["timer"]:
                done.append(spot)
        except KeyError:  # an old timer that doesn't say which switch it was, for a place that is gone
            _drop_timer(con, spot)
        except (Unreachable, ValueError):
            pass   # logged by switch(); tried again (_retry_due)
    if _meta(con, "control_schedules", []) and settings(con)["on"]:
        run_schedules(con, fetch=fetch, now=now)
    done += _tank_full(con, fetch=fetch, now=now)
    return done


def _tanks(con: sqlite3.Connection, st: Dict[str, Dict[str, Any]]) -> List[Tuple[str, str, float]]:
    """Linked tank levels in %: (spot, name, value)."""
    links = _meta(con, "control_links", {})
    out = []
    for uid, sp in _spots(con, list(links)).items():
        a = (st.get(links[uid]) or {}).get("attributes") or {}
        v = _sensor_value(st, links[uid])
        if sp["layer"] == "tank" and v is not None and a.get("unit_of_measurement", "%") == "%":
            out.append((uid, sp["name"], v))
    return out


def _fills(con: sqlite3.Connection, motor: str) -> List[str]:
    """The tanks a motor fills: water links on the map from the motor to a tank. Such a motor may run with every
    valve closed (it is filling the tank, as for gravity drip), and stops when the tank says it is full."""
    return [u for (u,) in con.execute(
        "SELECT l.to_uid FROM water_links l WHERE l.from_uid=? AND l.deleted_at IS NULL AND "
        "(EXISTS (SELECT 1 FROM spots t WHERE t.uid=l.to_uid AND t.layer='tank' AND t.deleted_at IS NULL) OR "
        " EXISTS (SELECT 1 FROM areas t WHERE t.uid=l.to_uid AND t.layer='tank' AND t.deleted_at IS NULL))", (motor,))]


def set_fills(con: sqlite3.Connection, motor: str, tank: Optional[str]) -> Dict[str, Any]:
    """Say which tank a motor fills (a water link on the map), or none."""
    from . import book as _book
    sp = _spots(con, [motor]).get(motor)
    if not sp or sp["layer"] != "borewell":
        raise KeyError("no such motor on the map")
    if tank and not con.execute("SELECT 1 FROM spots WHERE uid=? AND layer='tank' AND deleted_at IS NULL UNION "
                                "SELECT 1 FROM areas WHERE uid=? AND layer='tank' AND deleted_at IS NULL", (tank, tank)).fetchone():
        raise KeyError("no such tank on the map")
    for (u,) in con.execute("SELECT uid FROM water_links WHERE from_uid=? AND deleted_at IS NULL", (motor,)).fetchall():
        if u and con.execute("SELECT 1 FROM water_links w WHERE w.uid=? AND w.to_uid IN (SELECT uid FROM spots WHERE "
                             "layer='tank' UNION SELECT uid FROM areas WHERE layer='tank')", (u,)).fetchone():
            _book.remove(con, "water_links", u)
    if tank:
        _book.add(con, "water_links", {"from_uid": motor, "to_uid": tank, "carries": "water"})
    con.commit()
    return {"fills": _fills(con, motor)}


def _tank_full(con: sqlite3.Connection, fetch: Optional[Fetch] = None, now: Optional[dt.datetime] = None) -> List[str]:
    """Stop a running motor whose tank says it is full (FULL_PCT, or the tank's own 'full_pct')."""
    links = _meta(con, "control_links", {})
    timers = _meta(con, "control_timers", {})
    spots = _spots(con, list(links))
    motors = [(u, t) for u in timers if not timers[u].get("off_at") and (spots.get(u) or {}).get("layer") == "borewell"
              for t in _fills(con, u) if t in links]
    if not motors:
        return []
    try:
        st = _states(con, fetch)
    except Unreachable:
        return []
    done = []
    for u, tank in motors:
        v = _sensor_value(st, links[tank])
        full = float((spots.get(tank) or {}).get("attrs", {}).get("full_pct") or FULL_PCT)
        if u in done or v is None or v < full or (st.get(links[u]) or {}).get("state") not in ON_STATES:
            continue
        try:
            switch(con, u, False, by="Farm Stories (%s is full, %.0f %%)" % (spots[tank]["name"], v), fetch=fetch, now=now)
            done.append(spots[u]["name"])
        except (Unreachable, ValueError, KeyError):
            pass
    return done


# ------------------------------------------------------------------ routes
def handle_get(sync: Any, h: Any, path: str) -> bool:
    if path not in ("/controls", "/controls/entities", "/controls/watering") and not path.startswith("/controls/readings/"):
        return False
    con = sync._con()      # Home Assistant is asked without holding the farm's lock
    try:
        if path == "/controls":
            h._send(200, overview(con))
        elif path == "/controls/watering":
            h._send(200, watering(con))
        elif path.startswith("/controls/readings/"):
            from . import mqtt as _mqtt
            h._send(200, {"readings": _mqtt.recent(con, path.rsplit("/", 1)[1])})
        else:
            h._send(200, entities(con))
    except Unreachable as ex:
        h._send(502, {"error": str(ex)})
    finally:
        con.close()
    return True


def handle_post(sync: Any, h: Any, path: str, copy: bool) -> bool:
    if path not in ("/controls/settings", "/controls/link", "/controls/switch", "/controls/schedule", "/controls/fills"):
        return False
    if copy:
        h._send(409, {"error": "Your farm can't be reached just now: switches work when it can."})
        return True
    body = h._json()
    if body is None:
        return True
    try:
        if path == "/controls/settings":
            out = sync.write(save_settings, body)
            con = sync._con()
            try:
                b = broker(con)
            finally:
                con.close()
            if b:   # connect now, not at the next 15-second check
                from . import mqtt as _mqtt
                _mqtt.HUB.keep(*b, start=sync._watch, stopping=sync.stopping)
            h._send(200, out)
        elif path == "/controls/schedule":
            h._send(200, sync.write(save_schedule, body))
        elif path == "/controls/fills":
            h._send(200, sync.write(set_fills, str(body.get("motor") or ""), body.get("tank") or None))
        elif path == "/controls/link":
            h._send(200, sync.write(link, str(body.get("spot") or ""), body.get("entity") or None))
        else:
            from urllib.parse import unquote
            by = unquote(str(h.headers.get("X-Device-Name") or "")) or str(h.headers.get("X-Device") or "someone")
            h._send(200, sync.write(switch, str(body.get("spot") or ""), body.get("on") is True, body.get("minutes"), by))
    except KeyError as ex:
        h._send(404, {"error": str(ex).strip("'\"")})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    except Unreachable as ex:
        h._send(502, {"error": str(ex)})
    return True
