"""Switches and sensors straight from an MQTT broker, without Home Assistant (docs/SWITCHES.md, "Without Home Assistant").

Relay boards flashed with ESPHome or Tasmota, and most sensor boards, talk to an MQTT broker (Mosquitto) on the farm's
network. When the farm's switches are set to an mqtt:// address, the farm's home keeps one connection to that broker
open (keep(), started by sync.watch_controls) and learns the devices from what they publish:

- Home Assistant discovery messages (`homeassistant/<kind>/<node>/<object>/config`, retained), which ESPHome, Tasmota,
  Zigbee2MQTT and many others send: they give each device's name, unit, state topic and command topic.
- ESPHome's own topics without discovery: `<node>/switch/<name>/state` (and light, fan, valve, sensor,
  binary_sensor), switched on `<node>/switch/<name>/command`.
- Tasmota's own topics: `stat/<device>/POWER<n>` (switched on `cmnd/<device>/POWER<n>`) and `tele/<device>/SENSOR`.

Each device gets a Home Assistant-like name (switch.pumphouse_relay_1, sensor.tank_level), so linking it to a place on
the map, the rules, timers, log and schedules work exactly as with Home Assistant: controls._call() asks call() here
instead of Home Assistant's REST API. Tasmota relays also get an off-timer on the board itself (PulseTime), so a valve
closes on time even if the farm's computer goes down; the ESPHome guide in docs/SWITCHES.md does the same on the board.

A device that says it is offline (its last-will message: `tele/<device>/LWT`, `<node>/status`, or the availability topic
in its discovery message) is "unavailable", as in Home Assistant, until it says it is online. A sensor with no such
message is "unavailable" after SILENT_S without a value: long, as many sensors only send when something changes.

A linked sensor's readings are kept every READING_EVERY_S seconds in the table sensor_readings (not a record the
farmer edits, so it is not in the undo history).

The client is MQTT 3.1.1 with the standard library only (QoS 0 out, QoS 0/1 in), optionally over TLS (mqtts://).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import socket
import ssl
import sqlite3
import struct
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import unquote, urlsplit

from . import plainjson as _plain

KEEPALIVE = 60
READING_EVERY_S = 300
SILENT_S = 24 * 3600                   # a sensor that never says whether it is online: not heard for this long is unknown
LOST_S = 120                           # without the broker this long, nothing is known (a short drop doesn't show)
DISCOVERY = "homeassistant"
SWITCHY = ("switch", "light", "fan", "valve")
KINDS = SWITCHY + ("sensor", "binary_sensor")
_ABBR = {"stat_t": "state_topic", "cmd_t": "command_topic", "unit_of_meas": "unit_of_measurement", "pl_on": "payload_on",
         "pl_off": "payload_off", "stat_on": "state_on", "stat_off": "state_off", "val_tpl": "value_template",
         "uniq_id": "unique_id", "obj_id": "object_id", "pl_open": "payload_open", "pl_cls": "payload_close",
         "stat_open": "state_open", "stat_clsd": "state_closed", "schema": "schema", "avty_t": "availability_topic", "avty": "availability"}


class MqttError(Exception):
    """The broker couldn't be reached or refused: the words say what to do."""


class NotSent(MqttError):
    """Nothing was sent, so no switch can have moved."""


# ------------------------------------------------------------------ the wire (MQTT 3.1.1)
def _str(s: str) -> bytes:
    b = s.encode()
    return struct.pack("!H", len(b)) + b


def _packet(kind: int, body: bytes) -> bytes:
    n, rem = len(body), b""
    while True:
        d, n = n % 128, n // 128
        rem += bytes([d | (0x80 if n else 0)])
        if not n:
            break
    return bytes([kind]) + rem + body


def connect_packet(client_id: str, user: Optional[str], password: Optional[str], keepalive: int = KEEPALIVE) -> bytes:
    flags = 0x02 | (0x80 if user else 0) | (0x40 if user and password else 0)       # clean session
    body = _str("MQTT") + bytes([4, flags]) + struct.pack("!H", keepalive) + _str(client_id)
    if user:
        body += _str(user)
        if password:
            body += _str(password)
    return _packet(0x10, body)


def subscribe_packet(pid: int, topics: List[str]) -> bytes:
    return _packet(0x82, struct.pack("!H", pid) + b"".join(_str(t) + b"\x00" for t in topics))


def publish_packet(topic: str, payload: str, retain: bool = False) -> bytes:
    return _packet(0x30 | (1 if retain else 0), _str(topic) + payload.encode())


def topic_matches(pattern: str, topic: str) -> bool:
    p, t = pattern.split("/"), topic.split("/")
    for i, x in enumerate(p):
        if x == "#":
            return True
        if i >= len(t) or (x != "+" and x != t[i]):
            return False
    return len(p) == len(t)


CONNACK = {1: "the broker doesn't speak MQTT 3.1.1", 2: "the broker refused this client's name",
           3: "the broker isn't taking connections now", 4: "the broker didn't accept the user name or password",
           5: "the broker says this user may not connect"}


class Client:
    """One connection to a broker. read() returns the next (topic, payload) or None after a quiet second."""

    def __init__(self, url: str, user: Optional[str] = None, password: Optional[str] = None,
                 client_id: str = "farmstories", timeout: float = 8.0) -> None:
        u = urlsplit(url)
        if u.scheme not in ("mqtt", "mqtts") or not u.hostname:
            raise MqttError("the address looks like mqtt://192.168.1.20:1883")
        self.host, self.port, self.tls = u.hostname, u.port or (8883 if u.scheme == "mqtts" else 1883), u.scheme == "mqtts"
        self.user = user or (unquote(u.username) if u.username else None)
        self.password = password or (unquote(u.password) if u.password else None)
        self.client_id, self.timeout = client_id, timeout
        self.sock: Optional[socket.socket] = None
        self.buf = b""
        self.pid = 0
        self.sent = self.heard = time.monotonic()
        self.lock = threading.Lock()

    def connect(self) -> None:
        try:
            s = socket.create_connection((self.host, self.port), timeout=self.timeout)
            if self.tls:
                s = ssl.create_default_context().wrap_socket(s, server_hostname=self.host)
        except (OSError, ssl.SSLError) as ex:
            raise MqttError("the MQTT broker can't be reached at %s:%d (%s)" % (self.host, self.port, getattr(ex, "strerror", None) or ex)) from ex
        self.sock = s
        self.heard = time.monotonic()
        self._send(connect_packet(self.client_id, self.user, self.password))
        kind, body = self._next(self.timeout)
        if kind != 0x20 or len(body) < 2:
            self.close()
            raise MqttError("that address answered, but not as an MQTT broker does")
        if body[1]:
            self.close()
            raise MqttError(CONNACK.get(body[1], "the broker refused (%d)" % body[1]))
        self.sock.settimeout(1.0)

    def _send(self, data: bytes) -> None:
        if not self.sock:
            raise MqttError("not connected to the broker")
        with self.lock:
            try:
                self.sock.sendall(data)
            except OSError as ex:
                raise MqttError("the broker went away (%s)" % ex) from ex
            self.sent = time.monotonic()

    def subscribe(self, topics: List[str]) -> None:
        self.pid = self.pid % 65535 + 1
        self._send(subscribe_packet(self.pid, topics))

    def publish(self, topic: str, payload: str, retain: bool = False) -> None:
        self._send(publish_packet(topic, payload, retain))

    def _fill(self, need: int, wait: float) -> bool:
        end = time.monotonic() + wait
        assert self.sock
        while len(self.buf) < need:
            try:
                got = self.sock.recv(65536)
            except socket.timeout:
                if time.monotonic() >= end:
                    return False
                continue
            except OSError as ex:
                raise MqttError("the broker went away (%s)" % ex) from ex
            if not got:
                raise MqttError("the broker closed the connection")
            self.buf += got
            self.heard = time.monotonic()
        return True

    def _next(self, wait: float) -> Tuple[Optional[int], bytes]:
        """The next packet (kind byte, body), or (None, b'') if none came within `wait` seconds."""
        if not self._fill(2, wait):
            return None, b""
        n, mult, i = 0, 1, 1
        while True:
            if not self._fill(i + 1, wait):
                return None, b""
            d = self.buf[i]
            n += (d & 0x7F) * mult
            mult *= 128
            i += 1
            if not d & 0x80:
                break
            if i > 4:
                raise MqttError("the broker sent something that isn't MQTT")
        if not self._fill(i + n, max(wait, 10)):
            raise MqttError("the broker stopped mid-message")
        kind, body = self.buf[0], self.buf[i:i + n]
        self.buf = self.buf[i + n:]
        return kind, body

    def read(self) -> Optional[Tuple[str, bytes]]:
        if time.monotonic() - self.heard > KEEPALIVE * 1.5:              # not even our pings are answered: a dead line
            raise MqttError("the broker stopped answering")
        if time.monotonic() - self.sent > KEEPALIVE / 2:
            self._send(b"\xc0\x00")                                     # PINGREQ
        kind, body = self._next(1.0)
        if kind is None or kind >> 4 != 3:
            return None
        qos = (kind >> 1) & 3
        tl = struct.unpack("!H", body[:2])[0]
        topic = body[2:2 + tl].decode("utf-8", "replace")
        rest = body[2 + tl:]
        if qos:
            pid, rest = rest[:2], rest[2:]
            if qos == 1:
                self._send(b"\x40\x02" + pid)                           # PUBACK
        return topic, rest

    def close(self) -> None:
        if self.sock:
            try:
                self.sock.sendall(b"\xe0\x00")                          # DISCONNECT
            except OSError:
                pass
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None


# ------------------------------------------------------------------ what devices say, as Home Assistant-like states
def _slug(s: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", s.lower())).strip("_")[:60] or "x"


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Devices:
    """Everything learnt from the broker: entity -> {state, attributes, last_changed, command, on, off}."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.ents: Dict[str, Dict[str, Any]] = {}
        self.by_topic: Dict[str, List[str]] = {}         # state topic -> entities (discovery)
        self.online: Dict[str, bool] = {}                # last-will topic -> is that board online

    def _ent(self, eid: str, name: str, **kw: Any) -> Dict[str, Any]:
        e = self.ents.get(eid)
        if not e:
            e = self.ents[eid] = {"state": None, "attributes": {"friendly_name": name}, "last_changed": None}
        for k, v in kw.items():
            if k == "unit":
                if v:
                    e["attributes"]["unit_of_measurement"] = v
            elif v is not None:
                e[k] = v
        return e

    def _set(self, eid: str, state: Optional[str]) -> None:
        e = self.ents.get(eid)
        if e is None or state is None:
            return
        e["heard"] = time.time()
        if state != e["state"]:
            e["state"], e["last_changed"] = state, _now_iso()

    def take(self, topic: str, payload: bytes) -> None:
        text = payload.decode("utf-8", "replace").strip()
        with self.lock:
            if topic.startswith(DISCOVERY + "/") and topic.endswith("/config"):
                self._discovery(topic, text)
                return
            if (re.fullmatch(r"tele/[^/]+/LWT|[^/]+/status", topic)
                    or any(topic in e.get("will", ()) for e in self.ents.values())):
                on = _online(text)
                if on is not None:
                    self.online[topic] = on
            for eid in self.by_topic.get(topic, []):
                if eid in self.ents:
                    self._set(eid, self._value(eid, self.ents[eid], text))
            m = re.fullmatch(r"([^/]+)/(%s)/([^/]+)/state" % "|".join(KINDS), topic)
            if m and not self.by_topic.get(topic):
                node, kind, name = m.groups()
                eid = "%s.%s_%s" % (kind, _slug(node), _slug(name))
                e = self._ent(eid, "%s %s" % (node, name.replace("_", " ")),
                              command="%s/%s/%s/command" % (node, kind, name) if kind in SWITCHY else None,
                              will=[node + "/status"])
                self._set(eid, self._value(eid, e, text))
                return
            m = re.fullmatch(r"stat/([^/]+)/POWER(\d*)", topic)
            if m:
                dev, n = m.groups()
                eid = "switch.%s_power%s" % (_slug(dev), n or "1")
                self._ent(eid, "%s relay %s" % (dev, n or "1"), command="cmnd/%s/POWER%s" % (dev, n), tasmota=dev,
                          relay=int(n or 1), will=["tele/%s/LWT" % dev])
                self._set(eid, "on" if text.upper() == "ON" else "off" if text.upper() == "OFF" else None)
                return
            m = re.fullmatch(r"(?:tele|stat)/([^/]+)/(SENSOR|STATUS10)", topic)
            if m:
                try:
                    data = json.loads(text)
                except ValueError:
                    return
                data = data.get("StatusSNS", data)
                for path, v in _numbers(data):
                    eid = "sensor.%s_%s" % (_slug(m.group(1)), _slug("_".join(path)))
                    self._ent(eid, "%s %s" % (m.group(1), " ".join(path)), will=["tele/%s/LWT" % m.group(1)])
                    self._set(eid, _num_text(v))

    def _discovery(self, topic: str, text: str) -> None:
        parts = topic.split("/")
        kind = parts[1] if len(parts) > 2 else ""
        if kind not in KINDS:
            return
        try:
            c = json.loads(text) if text else None
        except ValueError:
            return
        if not isinstance(c, dict):                     # an empty config: the device was removed
            return
        c = {_ABBR.get(k, k): v for k, v in c.items()}
        base = c.get("~", "")
        full_topic = lambda t: t.replace("~", base) if base and (t.startswith("~") or t.endswith("~")) else t   # noqa: E731
        for k in ("state_topic", "command_topic"):
            if isinstance(c.get(k), str):
                c[k] = full_topic(c[k])
        dev = c.get("device") or c.get("dev") or {}
        dev_name = (dev.get("name") if isinstance(dev, dict) else None) or (parts[2] if len(parts) > 3 else "")
        name = c.get("name") or c.get("object_id") or parts[-2]
        full = name if not dev_name or str(name).lower().startswith(dev_name.lower()) else "%s %s" % (dev_name, name)
        eid = "%s.%s" % (kind, _slug(c.get("object_id") or full))
        st = c.get("state_topic")
        wills = [c.get("availability_topic")] + [x.get("topic") or x.get("t") for x in c.get("availability") or []
                                                 if isinstance(x, dict)]
        will = [full_topic(t) for t in wills if isinstance(t, str) and t]
        if not will and isinstance(st, str) and st:     # it doesn't say: ESPHome's or Tasmota's own
            top = st.split("/")
            will = ["tele/%s/LWT" % top[1]] if top[0] in ("stat", "tele") and len(top) > 2 else [top[0] + "/status"]
        e = self._ent(eid, str(full), will=will, unit=c.get("unit_of_measurement"), command=c.get("command_topic"),
                      on=c.get("payload_on") or c.get("payload_open"), off=c.get("payload_off") or c.get("payload_close"),
                      on_state=c.get("state_on") or c.get("state_open"), off_state=c.get("state_off") or c.get("state_closed"),
                      template=c.get("value_template"), json_schema=c.get("schema") == "json")
        if isinstance(st, str) and st:
            # the raw ESPHome name of this topic now belongs to the discovered device
            raw = re.fullmatch(r"([^/]+)/(%s)/([^/]+)/state" % "|".join(KINDS), st)
            raw_eid = "%s.%s_%s" % (raw.group(2), _slug(raw.group(1)), _slug(raw.group(3))) if raw else None
            if raw_eid and raw_eid != eid:
                self.ents.pop(raw_eid, None)
            ids = self.by_topic.setdefault(st, [])
            if eid not in ids:
                ids.append(eid)
        return

    @staticmethod
    def _value(eid: str, e: Dict[str, Any], text: str) -> Optional[str]:
        tpl = e.get("template")
        val: Any = text
        if text.startswith("{"):
            try:
                data = json.loads(text)
            except ValueError:
                data = None
            if isinstance(data, dict):
                m = re.search(r"value_json\.([A-Za-z0-9_.]+)", tpl or "")
                key = m.group(1).split(".") if m else ["state"] if "state" in data else None
                val = data
                for k in key or []:
                    val = val.get(k) if isinstance(val, dict) else None
                if val is None:
                    return None
        s = str(val).strip()
        dom = eid.split(".", 1)[0]
        if dom == "sensor":
            return _num_text(s)
        if s in (e.get("on_state"), e.get("on")) or s.upper() in ("ON", "OPEN"):
            return "open" if dom == "valve" else "on"
        if s in (e.get("off_state"), e.get("off")) or s.upper() in ("OFF", "CLOSED", "CLOSE"):
            return "closed" if dom == "valve" else "off"
        return s.lower()

    def _now(self, eid: str, e: Dict[str, Any]) -> str:
        """The state as it can be trusted now: "unavailable" while its board is offline or a sensor has gone silent."""
        known = [self.online[t] for t in e.get("will", ()) if t in self.online]
        if not all(known):
            return "unavailable"
        if not known and eid.startswith("sensor.") and time.time() - e.get("heard", 0) > SILENT_S:
            return "unavailable"
        return e["state"]

    def speaks_on(self) -> set:
        """The topics found devices say their state and whether they are online on, that TOPICS may not cover."""
        with self.lock:
            ts = set(self.by_topic) | {t for e in self.ents.values() for t in e.get("will", ())}
        return {t for t in ts if not re.search(r"[+#]", t)}

    def states(self) -> List[Dict[str, Any]]:
        with self.lock:
            return [{"entity_id": k, "state": self._now(k, v), "attributes": dict(v["attributes"]),
                     "last_changed": v["last_changed"]} for k, v in sorted(self.ents.items()) if v["state"] is not None]

    def command(self, eid: str, on: bool, minutes: Optional[float] = None) -> List[Tuple[str, str]]:
        """What to publish to switch `eid` (topic, payload), in order."""
        with self.lock:
            e = self.ents.get(eid)
            if not e or not e.get("command"):
                raise NotSent("the broker hasn't heard of %s, or it can't be switched" % eid)
            out = []
            if e.get("tasmota") and on and minutes:
                # Tasmota keeps its own off-timer: PulseTime above 111 is seconds + 100 (up to 64900)
                out.append(("cmnd/%s/PulseTime%d" % (e["tasmota"], e["relay"]), str(min(64900, int(minutes * 60) + 100))))
            elif e.get("tasmota") and on:
                out.append(("cmnd/%s/PulseTime%d" % (e["tasmota"], e["relay"]), "0"))
            words = ("OPEN", "CLOSE") if eid.startswith("valve.") else ("ON", "OFF")      # what a valve listens to
            pay = (e.get("on") or words[0]) if on else (e.get("off") or words[1])
            if e.get("json_schema"):
                pay = json.dumps({"state": "ON" if on else "OFF"})
            out.append((e["command"], str(pay)))
            return out


def _online(text: str) -> Optional[bool]:
    """A last-will message: online, offline, or None for anything else."""
    if text.startswith("{"):
        try:
            text = str(json.loads(text).get("state") or "")
        except (ValueError, AttributeError):
            return None
    return {"online": True, "offline": False}.get(text.lower())


def _numbers(d: Any, path: Tuple[str, ...] = ()) -> List[Tuple[Tuple[str, ...], float]]:
    out: List[Tuple[Tuple[str, ...], float]] = []
    if isinstance(d, dict):
        for k, v in d.items():
            if k in ("Time", "TempUnit", "PressureUnit", "SpeedUnit"):
                continue
            out += _numbers(v, path + (str(k),))
    elif isinstance(d, (int, float)) and not isinstance(d, bool):
        out.append((path, float(d)))
    return out


def _num_text(v: Any) -> Optional[str]:
    try:
        return ("%.3f" % float(v)).rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return str(v) if v not in (None, "") else None


# ------------------------------------------------------------------ the connection the farm's home keeps
TOPICS = [DISCOVERY + "/+/+/config", DISCOVERY + "/+/+/+/config", "+/+/+/state", "stat/+/+", "tele/+/SENSOR",
          "tele/+/LWT", "+/status"]


class Hub:
    def __init__(self) -> None:
        self.devices = Devices()
        self.client: Optional[Client] = None
        self.key: Optional[Tuple[str, str, str]] = None
        self.error: Optional[str] = None
        self.connected = False
        self.lost = 0.0                                  # when the broker was last there (monotonic)
        self.thread: Optional[threading.Thread] = None
        self.done = threading.Event()
        self.saved: Dict[str, float] = {}

    def run(self, url: str, user: str, password: str, stopping: threading.Event) -> None:
        """Stay connected (trying again every 15 seconds) until stopping or told to stop for new settings."""
        done = self.done
        while not stopping.is_set() and not done.is_set():
            c = Client(url, user or None, password or None, client_id="farmstories-%d" % (int(time.time()) % 100000))
            try:
                c.connect()
                c.subscribe(TOPICS)
                asked: set = set()               # topics of their own that found devices speak on (Zigbee2MQTT and others)
                self.client, self.connected, self.error = c, True, None
                while not stopping.is_set() and not done.is_set():
                    got = c.read()
                    if got:
                        try:
                            self.devices.take(*got)
                        except Exception as ex:  # noqa: BLE001 - one odd message never drops the connection
                            print("mqtt: %s on %s" % (ex, got[0]))
                        new = self.devices.speaks_on() - asked if got[0].startswith(DISCOVERY + "/") else None
                        if new:
                            c.subscribe(sorted(new))
                            asked |= new
            except MqttError as ex:
                self.error = str(ex)
            finally:
                if self.connected:
                    self.lost = time.monotonic()
                self.connected = False
                self.client = None
                c.close()
            if stopping.wait(15) or done.is_set():
                break

    def keep(self, url: str, user: str, password: str, start: Callable[[Callable[[], None]], None],
             stopping: threading.Event) -> None:
        key = (url, user, password)
        if self.key == key and self.thread and self.thread.is_alive():
            return
        self.stop()
        self.key, self.done, self.devices, self.error = key, threading.Event(), Devices(), None
        holder: List[threading.Thread] = []

        def loop() -> None:
            holder.append(threading.current_thread())
            self.run(url, user, password, stopping)
        start(loop)
        for _ in range(20):
            if holder:
                break
            time.sleep(0.01)
        self.thread = holder[0] if holder else None

    def stop(self) -> None:
        self.done.set()
        self.key = None
        self.thread = None

    def publish(self, msgs: List[Tuple[str, str]]) -> None:
        c = self.client
        if not c or not self.connected:
            raise NotSent(self.error or "not connected to the MQTT broker yet: try again in a moment")
        for t, p in msgs:
            c.publish(t, p)


HUB = Hub()


def check(url: str, user: Optional[str], password: Optional[str]) -> None:
    """Connect once with these settings, or say why not (before saving them)."""
    c = Client(url, user, password, client_id="farmstories-check-%d" % (int(time.time()) % 100000))
    try:
        c.connect()
    finally:
        c.close()


def call(method: str, path: str, body: Any, hub: Optional[Hub] = None) -> Any:
    """Home Assistant's few answers Farm Stories uses, from the broker (controls._call)."""
    hub = hub or HUB
    if method == "GET" and path == "/api/":
        return {"message": "API running."}
    if method == "GET" and path == "/api/states":
        if not hub.connected and (not hub.devices.ents or time.monotonic() - hub.lost > LOST_S):
            raise MqttError(hub.error or "not connected to the MQTT broker yet: try again in a moment")
        return hub.devices.states()
    if method == "GET" and path.startswith("/api/states/"):
        if not hub.connected:      # asked to be sure of one switch: an old state is no answer
            raise MqttError(hub.error or "not connected to the MQTT broker yet: try again in a moment")
        eid = path[len("/api/states/"):]
        for s in hub.devices.states():
            if s["entity_id"] == eid:
                return s
        raise MqttError("the broker hasn't heard from %s yet" % eid)
    m = re.fullmatch(r"/api/services/([a-z_]+)/([a-z_]+)", path)
    if method == "POST" and m:
        on = m.group(2) in ("turn_on", "open_valve", "open_cover")
        hub.publish(hub.devices.command((body or {}).get("entity_id", ""), on, (body or {}).get("minutes")))
        return []
    raise MqttError("not something the MQTT driver does (%s)" % path)


# ------------------------------------------------------------------ sensor readings, kept
def save_readings(con: sqlite3.Connection, links: Dict[str, str], hub: Optional[Hub] = None,
                  now: Optional[float] = None) -> int:
    """Keep each linked sensor's value every READING_EVERY_S seconds in sensor_readings. Returns how many."""
    hub = hub or HUB
    now = now or time.time()
    by_e = {e: spot for spot, e in links.items() if e.split(".", 1)[0] in ("sensor", "binary_sensor")}
    if not by_e or not hub.connected:      # without the broker there is nothing new to keep
        return 0
    con.execute("CREATE TABLE IF NOT EXISTS sensor_readings (spot TEXT NOT NULL, entity TEXT NOT NULL, at TEXT NOT NULL, "
                "value REAL, unit TEXT)")
    con.execute("CREATE INDEX IF NOT EXISTS ix_sensor_readings ON sensor_readings(spot, at)")
    n = 0
    at = dt.datetime.fromtimestamp(now, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for s in hub.devices.states():
        spot = by_e.get(s["entity_id"])
        if not spot or now - hub.saved.get(s["entity_id"], 0) < READING_EVERY_S:
            continue
        try:
            v = _plain.number(s["state"])   # a loose wire says "nan": no reading
        except (TypeError, ValueError):
            v = 1.0 if s["state"] == "on" else 0.0 if s["state"] == "off" else None
        if v is None:
            continue
        con.execute("INSERT INTO sensor_readings (spot, entity, at, value, unit) VALUES (?,?,?,?,?)",
                    (spot, s["entity_id"], at, v, s["attributes"].get("unit_of_measurement")))
        hub.saved[s["entity_id"]] = now
        n += 1
    if n:
        con.commit()
    return n


def recent(con: sqlite3.Connection, spot: str, hours: float = 48) -> List[Dict[str, Any]]:
    """A linked sensor's kept readings over the last `hours`."""
    try:
        since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return [{"at": a, "value": v, "unit": u} for a, v, u in con.execute(
            "SELECT at, value, unit FROM sensor_readings WHERE spot=? AND at>=? ORDER BY at", (spot, since))]
    except sqlite3.OperationalError:
        return []
