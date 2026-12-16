"""The direct MQTT driver (farmstories/mqtt.py) against a small stand-in broker, with stand-in ESPHome and Tasmota
boards that answer their command topics as the real ones do."""
import json
import os
import socket
import sqlite3
import struct
import tempfile
import threading
import time
import unittest

from farmstories import controls, mqtt, schema


def _rd(sock, n):
    b = b""
    while len(b) < n:
        got = sock.recv(n - len(b))
        if not got:
            raise OSError("closed")
        b += got
    return b


def _read_packet(sock):
    kind = _rd(sock, 1)[0]
    n, mult = 0, 1
    while True:
        d = _rd(sock, 1)[0]
        n += (d & 0x7F) * mult
        mult *= 128
        if not d & 0x80:
            break
    return kind, _rd(sock, n)


class FakeBroker:
    """Enough of an MQTT broker: CONNECT (with a password if set), SUBSCRIBE with retained messages, PUBLISH, PING.
    `boards` answer command topics the way ESPHome and Tasmota do (publishing their new state)."""

    def __init__(self, password=None):
        self.password = password
        self.retained = {}
        self.subs = []              # (socket, filter)
        self.got = []               # what clients published: (topic, payload)
        self.lock = threading.Lock()
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(5)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def url(self):
        return "mqtt://127.0.0.1:%d" % self.port

    def _accept(self):
        while True:
            try:
                s, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(s,), daemon=True).start()

    def _serve(self, s):
        try:
            kind, body = _read_packet(s)
            flags = body[7]
            i = 10
            cid_len = struct.unpack("!H", body[i:i + 2])[0]
            i += 2 + cid_len
            pw = None
            if flags & 0x80:
                ul = struct.unpack("!H", body[i:i + 2])[0]
                i += 2 + ul
            if flags & 0x40:
                pl = struct.unpack("!H", body[i:i + 2])[0]
                pw = body[i + 2:i + 2 + pl].decode()
            if self.password and pw != self.password:
                s.sendall(b"\x20\x02\x00\x04")
                s.close()
                return
            s.sendall(b"\x20\x02\x00\x00")
            while True:
                kind, body = _read_packet(s)
                k = kind >> 4
                if k == 8:          # SUBSCRIBE
                    pid, rest, filters = body[:2], body[2:], []
                    while rest:
                        n = struct.unpack("!H", rest[:2])[0]
                        filters.append(rest[2:2 + n].decode())
                        rest = rest[3 + n:]
                    s.sendall(b"\x90" + bytes([2 + len(filters)]) + pid + b"\x00" * len(filters))
                    with self.lock:
                        self.subs += [(s, f) for f in filters]
                        retained = list(self.retained.items())
                    for t, p in retained:
                        if any(mqtt.topic_matches(f, t) for f in filters):
                            s.sendall(mqtt.publish_packet(t, p, True))
                elif k == 3:        # PUBLISH
                    tl = struct.unpack("!H", body[:2])[0]
                    t, p = body[2:2 + tl].decode(), body[2 + tl:].decode()
                    with self.lock:
                        self.got.append((t, p))
                    self.board(t, p)
                elif k == 12:       # PINGREQ
                    s.sendall(b"\xd0\x00")
                elif k == 14:
                    s.close()
                    return
        except OSError:
            pass

    def send(self, topic, payload, retain=False):
        if retain:
            self.retained[topic] = payload
        with self.lock:
            subs = list(self.subs)
        sent = set()
        for s, f in subs:
            if id(s) not in sent and mqtt.topic_matches(f, topic):
                sent.add(id(s))
                try:
                    s.sendall(mqtt.publish_packet(topic, payload, retain))
                except OSError:
                    pass

    def board(self, topic, payload):
        """Stand-in boards: ESPHome relays echo their state; Tasmota answers on stat/<dev>/POWER<n>."""
        if topic.endswith("/command"):
            self.send(topic[:-len("/command")] + "/state", payload, retain=True)
        elif topic.startswith("cmnd/") and "/POWER" in topic:
            dev, n = topic.split("/")[1], topic.split("POWER")[1]
            self.send("stat/%s/POWER%s" % (dev, n), payload)

    def close(self):
        self.srv.close()


def wait_for(cond, t=3.0):
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


class WireTest(unittest.TestCase):
    def test_topic_filters(self):
        self.assertTrue(mqtt.topic_matches("+/switch/+/state", "pumphouse/switch/relay_1/state"))
        self.assertTrue(mqtt.topic_matches("homeassistant/#", "homeassistant/switch/a/b/config"))
        self.assertFalse(mqtt.topic_matches("stat/+/+", "stat/a/b/c"))

    def test_wrong_password_is_said_plainly(self):
        b = FakeBroker(password="right")
        try:
            with self.assertRaises(mqtt.MqttError) as ex:
                mqtt.check(b.url(), "farm", "wrong")
            self.assertIn("user name or password", str(ex.exception))
            mqtt.check(b.url(), "farm", "right")
        finally:
            b.close()

    def test_nobody_there(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        with self.assertRaises(mqtt.MqttError) as ex:
            mqtt.check("mqtt://127.0.0.1:%d" % port, None, None)
        self.assertIn("can't be reached", str(ex.exception))


class DevicesTest(unittest.TestCase):
    """What boards publish, read into Home Assistant-like states."""

    def test_esphome_discovery_with_short_keys(self):
        d = mqtt.Devices()
        d.take("homeassistant/switch/pumphouse/relay_1/config", json.dumps(
            {"name": "Relay 1", "~": "pumphouse/switch/relay_1", "stat_t": "~/state", "cmd_t": "~/command",
             "dev": {"name": "pumphouse"}}).encode())
        d.take("homeassistant/sensor/pumphouse/tank/config", json.dumps(
            {"name": "Tank level", "stat_t": "pumphouse/sensor/tank/state", "unit_of_meas": "%",
             "dev": {"name": "pumphouse"}}).encode())
        d.take("pumphouse/switch/relay_1/state", b"OFF")
        d.take("pumphouse/sensor/tank/state", b"63.40")
        st = {s["entity_id"]: s for s in d.states()}
        self.assertEqual(st["switch.pumphouse_relay_1"]["state"], "off")
        self.assertEqual((st["sensor.pumphouse_tank_level"]["state"],
                          st["sensor.pumphouse_tank_level"]["attributes"]["unit_of_measurement"]), ("63.4", "%"))
        self.assertEqual(d.command("switch.pumphouse_relay_1", True), [("pumphouse/switch/relay_1/command", "ON")])

    def test_esphome_without_discovery_and_json_values(self):
        d = mqtt.Devices()
        d.take("field1/valve/zone_b/state", b"OPEN")
        d.take("field1/sensor/soil_moisture/state", b"23.5")
        d.take("homeassistant/sensor/field1/flow/config", json.dumps(
            {"name": "Flow", "stat_t": "field1/flow", "val_tpl": "{{ value_json.lpm }}", "unit_of_meas": "L/min"}).encode())
        d.take("field1/flow", b'{"lpm": 12.25, "total": 300}')
        st = {s["entity_id"]: s["state"] for s in d.states()}
        self.assertEqual(st, {"valve.field1_zone_b": "open", "sensor.field1_soil_moisture": "23.5", "sensor.field1_flow": "12.25"})
        self.assertEqual(d.command("valve.field1_zone_b", False), [("field1/valve/zone_b/command", "CLOSE")])

    def test_tasmota_relays_keep_their_own_off_timer(self):
        d = mqtt.Devices()
        d.take("stat/motor_starter/POWER", b"OFF")
        d.take("tele/tank_sensor/SENSOR", json.dumps({"Time": "2026-12-13T06:00:00", "SR04": {"Distance": 81.2}}).encode())
        st = {s["entity_id"]: s["state"] for s in d.states()}
        self.assertEqual(st, {"switch.motor_starter_power1": "off", "sensor.tank_sensor_sr04_distance": "81.2"})
        self.assertEqual(d.command("switch.motor_starter_power1", True, 30),
                         [("cmnd/motor_starter/PulseTime1", "1900"), ("cmnd/motor_starter/POWER", "ON")])
        self.assertEqual(d.command("switch.motor_starter_power1", True)[0], ("cmnd/motor_starter/PulseTime1", "0"))


    def test_valves_are_told_open_and_close(self):
        d = mqtt.Devices()
        d.take("field1/valve/zone_b/state", b"CLOSED")
        self.assertEqual(d.command("valve.field1_zone_b", True), [("field1/valve/zone_b/command", "OPEN")])
        d.take("homeassistant/valve/field2/zone_c/config", json.dumps(
            {"name": "Zone C", "stat_t": "field2/c", "cmd_t": "field2/c/set", "pl_open": "1", "pl_cls": "0"}).encode())
        self.assertEqual(d.command("valve.field2_zone_c", True), [("field2/c/set", "1")])       # its own words win

    def state(self, d, eid):
        return {s["entity_id"]: s["state"] for s in d.states()}.get(eid)

    def test_an_offline_board_is_unknown_until_it_is_back(self):
        d = mqtt.Devices()
        d.take("pumphouse/sensor/tank/state", b"45")
        d.take("stat/starter/POWER", b"ON")
        d.take("homeassistant/sensor/well/level/config", json.dumps(
            {"name": "Level", "~": "well1", "stat_t": "~/level", "avty": [{"t": "~/up"}]}).encode())
        d.take("well1/level", b"3.2")
        for topic, eid, value in (("pumphouse/status", "sensor.pumphouse_tank", "45"),
                                  ("tele/starter/LWT", "switch.starter_power1", "on"),
                                  ("well1/up", "sensor.well_level", "3.2")):
            self.assertEqual(self.state(d, eid), value)
            d.take(topic, b"Offline")
            self.assertEqual(self.state(d, eid), "unavailable", eid)
            d.take(topic, b"Online")
            self.assertEqual(self.state(d, eid), value)
        d.take("pumphouse/status", b"{\"uptime\": 5}")                 # not a last will: nothing to go by
        self.assertEqual(self.state(d, "sensor.pumphouse_tank"), "45")

    def test_a_silent_sensor_is_unknown_only_after_a_long_time(self):
        d = mqtt.Devices()
        d.take("pumphouse/sensor/tank/state", b"45")
        d.take("field1/sensor/soil/state", b"20")
        d.take("field1/status", b"online")
        d.take("field1/valve/zone_b/state", b"CLOSED")
        d.take("field2/valve/zone_c/state", b"CLOSED")
        real = time.time
        try:
            mqtt.time.time = lambda: real() + 12 * 3600
            self.assertEqual(self.state(d, "sensor.pumphouse_tank"), "45")           # it only sends on change
            mqtt.time.time = lambda: real() + 25 * 3600
            self.assertEqual(self.state(d, "sensor.pumphouse_tank"), "unavailable")
            self.assertEqual(self.state(d, "sensor.field1_soil"), "20")              # its board says it is online
            self.assertEqual(self.state(d, "valve.field2_zone_c"), "closed")         # a valve has nothing to say
            d.take("pumphouse/sensor/tank/state", b"45")
            self.assertEqual(self.state(d, "sensor.pumphouse_tank"), "45")
        finally:
            mqtt.time.time = real


class LostBrokerTest(unittest.TestCase):
    """The broker is gone: its last values are not told as if they were now."""

    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)
        self.hub = mqtt.Hub()
        self.hub.connected = True
        self.hub.devices.take("pumphouse/sensor/tank/state", b"45")

    def test_no_readings_and_no_states(self):
        links = {"tank": "sensor.pumphouse_tank"}
        self.assertEqual(mqtt.save_readings(self.con, links, hub=self.hub), 1)
        self.hub.connected, self.hub.lost = False, time.monotonic()
        self.assertEqual(mqtt.save_readings(self.con, links, hub=self.hub, now=time.time() + 3 * 86400), 0)
        self.assertEqual(len(mqtt.call("GET", "/api/states", None, self.hub)), 1)     # a short drop doesn't show
        with self.assertRaises(mqtt.MqttError):           # but no switch is taken to be off by an old word
            mqtt.call("GET", "/api/states/sensor.pumphouse_tank", None, self.hub)
        self.hub.lost = time.monotonic() - 600
        with self.assertRaises(mqtt.MqttError):
            mqtt.call("GET", "/api/states", None, self.hub)

    def test_a_line_that_answers_nothing_is_dropped(self):
        a, b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        c = mqtt.Client("mqtt://127.0.0.1:1")
        c.sock = a
        a.settimeout(0.05)
        c.heard = time.monotonic() - 2 * mqtt.KEEPALIVE
        with self.assertRaises(mqtt.MqttError):
            c.read()


class FarmTest(unittest.TestCase):
    """A farm switched straight through a broker: settings, linking, the rules, timers and sensor readings."""

    def setUp(self):
        d = tempfile.mkdtemp()
        os.environ["FARMSTORIES_KEYDIR"] = d
        self.con = sqlite3.connect(os.path.join(d, "farm.gpkg"), check_same_thread=False)
        schema.create_farm_file(self.con, "Demo", "d", "2026-12-13T00:00:00Z")
        for uid, layer in (("pump", "borewell"), ("va", "valve"), ("tank", "tank")):
            self.con.execute("INSERT INTO spots (uid, name, layer, attrs, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                             (uid, uid, layer, "{}", "2026-12-13T00:00:00Z", "2026-12-13T00:00:00Z"))
        self.con.commit()
        self.b = FakeBroker(password="pw")
        self.b.send("homeassistant/valve/field1/zone_a/config", json.dumps(
            {"name": "Zone A", "stat_t": "field1/valve/zone_a/state", "cmd_t": "field1/valve/zone_a/command",
             "dev": {"name": "field1"}}), retain=True)
        self.b.send("field1/valve/zone_a/state", "CLOSED", retain=True)
        self.b.send("stat/starter/POWER", "OFF", retain=True)
        self.b.send("pumphouse/sensor/tank/state", "55", retain=True)
        self.stopping = threading.Event()
        self.old = mqtt.HUB
        mqtt.HUB = mqtt.Hub()

    def tearDown(self):
        self.stopping.set()
        mqtt.HUB.stop()
        mqtt.HUB = self.old
        self.b.close()

    def start(self, loop):
        threading.Thread(target=loop, daemon=True).start()

    def test_switch_through_the_broker(self):
        with self.assertRaises(controls.Unreachable):
            controls.save_settings(self.con, {"url": self.b.url(), "user": "farm", "token": "nope"})
        s = controls.save_settings(self.con, {"url": self.b.url(), "user": "farm", "token": "pw"})
        self.assertEqual((s["on"], s["mqtt"], s["user"]), (True, True, "farm"))
        self.assertNotIn("pw", json.dumps(controls._meta(self.con, "controls", {})))     # kept sealed
        mqtt.HUB.keep(*controls.broker(self.con), start=self.start, stopping=self.stopping)
        self.assertTrue(wait_for(lambda: len(mqtt.HUB.devices.states()) >= 3), (mqtt.HUB.error, mqtt.HUB.connected, mqtt.HUB.devices.states()))
        names = {e["entity"] for e in controls.entities(self.con)["entities"]}
        self.assertEqual(names, {"valve.field1_zone_a", "switch.starter_power1", "sensor.pumphouse_tank"})
        controls.link(self.con, "va", "valve.field1_zone_a")
        controls.link(self.con, "pump", "switch.starter_power1")
        controls.link(self.con, "tank", "sensor.pumphouse_tank")
        with self.assertRaises(ValueError):                   # the same rule: no motor against closed valves
            controls.switch(self.con, "pump", True, 10, by="t")
        controls.switch(self.con, "va", True, 20, by="t")
        self.assertTrue(wait_for(lambda: controls.overview(self.con)["devices"][1]["state"] == "open"))
        controls.switch(self.con, "pump", True, 20, by="t")
        self.assertIn(("cmnd/starter/PulseTime1", "1300"), self.b.got)      # the starter's own off-timer
        self.assertTrue(wait_for(lambda: {d["uid"]: d["on"] for d in controls.overview(self.con)["devices"]}["pump"]))
        controls.switch(self.con, "va", False, by="t")         # the last valve: the motor stops first
        self.assertLess(self.b.got.index(("cmnd/starter/POWER", "OFF")), self.b.got.index(("field1/valve/zone_a/command", "CLOSE")))
        self.assertEqual(mqtt.save_readings(self.con, controls._meta(self.con, "control_links", {})), 1)
        self.assertEqual(mqtt.save_readings(self.con, controls._meta(self.con, "control_links", {})), 0)   # not again so soon
        self.assertEqual(mqtt.recent(self.con, "tank")[0]["value"], 55.0)

    def test_a_found_device_is_heard_on_its_own_topics(self):
        """Zigbee2MQTT and others speak on topics of their own, which only the discovery message names."""
        self.b.send("zigbee2mqtt/tap", '{"state": "ON"}', retain=True)
        self.b.send("zigbee2mqtt/tap/availability", '{"state": "online"}', retain=True)
        self.b.send("homeassistant/switch/0x1/switch/config", json.dumps(
            {"name": "Tap", "object_id": "tap", "state_topic": "zigbee2mqtt/tap", "command_topic": "zigbee2mqtt/tap/set",
             "value_template": "{{ value_json.state }}", "payload_on": "ON", "payload_off": "OFF",
             "availability": [{"topic": "zigbee2mqtt/tap/availability", "value_template": "{{ value_json.state }}"}]}), retain=True)
        controls.save_settings(self.con, {"url": self.b.url(), "user": "farm", "token": "pw"})
        mqtt.HUB.keep(*controls.broker(self.con), start=self.start, stopping=self.stopping)
        tap = lambda: {s["entity_id"]: s["state"] for s in mqtt.HUB.devices.states()}.get("switch.tap")   # noqa: E731
        self.assertTrue(wait_for(lambda: tap() == "on"), mqtt.HUB.devices.states())
        self.b.send("zigbee2mqtt/tap", '{"state": "OFF"}')
        self.assertTrue(wait_for(lambda: tap() == "off"))
        self.b.send("zigbee2mqtt/tap/availability", '{"state": "offline"}')
        self.assertTrue(wait_for(lambda: tap() == "unavailable"))

    def test_broker_down_is_said_not_hidden(self):
        with self.assertRaises(ValueError):
            controls.save_settings(self.con, {"url": self.b.url(), "token": "pw"})
        controls.save_settings(self.con, {"url": self.b.url(), "user": "farm", "token": "pw"})
        self.b.close()
        mqtt.HUB.error = "the MQTT broker can't be reached at 127.0.0.1"
        o = controls.overview(self.con)
        self.assertEqual(o["devices"], [])
        controls._put(self.con, "control_links", {"va": "valve.field1_zone_a"})
        self.assertIn("can't be reached", controls.overview(self.con)["error"])


if __name__ == "__main__":
    unittest.main()
