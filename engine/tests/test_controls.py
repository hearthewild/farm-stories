import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import book, controls, schema

T0 = dt.datetime(2026, 12, 13, 6, 0, tzinfo=dt.timezone.utc)


class FakeHA:
    """Just enough of Home Assistant's REST API: /api/, /api/states, /api/states/<id>, /api/services/<d>/<s>."""

    def __init__(self, accepts="stand-in-ha"):
        self.token = accepts
        self.states = {"switch.motor": "off", "valve.zone_a": "closed", "light.bulb": "off",
                       "sensor.tank_level": "62"}
        self.calls = []
        self.down = False

    def __call__(self, method, url, headers, body):
        if self.down:
            raise controls.Unreachable("Home Assistant can't be reached at that address (timed out)")
        if headers.get("Authorization") != "Bearer " + self.token:
            return 401, None
        path = url.split("8123", 1)[1]
        if path == "/api/":
            return 200, {"message": "API running."}
        if path == "/api/states":
            return 200, [self._state(e) for e in self.states]
        if path.startswith("/api/states/"):
            e = path.rsplit("/", 1)[1]
            return (200, self._state(e)) if e in self.states else (404, None)
        if path.startswith("/api/services/"):
            dom, svc = path.split("/")[3:5]
            e = json.loads(body)["entity_id"]
            self.calls.append((dom, svc, e))
            self.states[e] = {"turn_on": "on", "turn_off": "off", "open_valve": "open", "close_valve": "closed"}[svc]
            return 200, []
        return 404, None

    def _state(self, e):
        return {"entity_id": e, "state": self.states[e], "attributes": {"friendly_name": e.split(".")[1].replace("_", " ")},
                "last_changed": "2026-12-13T05:00:00+00:00"}


class ControlsTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        os.environ["FARMSTORIES_KEYDIR"] = d
        self.con = sqlite3.connect(os.path.join(d, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test Farm", "d", "2026-12-13T00:00:00Z")
        self.ha = FakeHA()
        self.spots = {}
        for name, layer in (("Motor", "borewell"), ("Zone A valve", "valve"), ("Shed bulb", "switch"), ("Tank", "tank")):
            uid = "spot-" + layer
            self.con.execute("INSERT INTO spots (uid, name, layer, attrs, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                             (uid, name, layer, "{}", "2026-12-13T00:00:00Z", "2026-12-13T00:00:00Z"))
            self.spots[layer] = uid
        self.con.commit()
        controls.save_settings(self.con, {"url": "http://ha.local:8123", "token": "stand-in-ha"}, fetch=self.ha)
        for layer, e in (("borewell", "switch.motor"), ("valve", "valve.zone_a"), ("switch", "light.bulb"),
                         ("tank", "sensor.tank_level")):
            controls.link(self.con, self.spots[layer], e)

    def test_settings_check_the_token_and_never_return_it(self):
        with self.assertRaises(controls.Unreachable):
            controls.save_settings(self.con, {"url": "http://ha.local:8123", "token": "wrong"}, fetch=self.ha)
        s = controls.settings(self.con)
        self.assertEqual(s, {"url": "http://ha.local:8123", "has_token": True, "on": True})
        raw = self.con.execute("SELECT value FROM farm_meta WHERE key='controls'").fetchone()[0]
        self.assertNotIn("stand-in-ha", raw)     # kept sealed

    def test_entities_and_overview_show_what_home_assistant_reports(self):
        es = {e["entity"]: e for e in controls.entities(self.con, fetch=self.ha)["entities"]}
        self.assertTrue(es["light.bulb"]["can_switch"])
        self.assertFalse(es["sensor.tank_level"]["can_switch"])
        o = controls.overview(self.con, fetch=self.ha)
        self.assertEqual([d["layer"] for d in o["devices"]][:2], ["borewell", "valve"])
        tank = [d for d in o["devices"] if d["layer"] == "tank"][0]
        self.assertEqual(tank["state"], "62")

    def test_a_bulb_switches_on_and_off(self):
        r = controls.switch(self.con, self.spots["switch"], True, by="Asha's phone", fetch=self.ha, now=T0)
        self.assertTrue(r["on"])
        self.assertIsNone(r["timer"]["until"])                  # a light may stay on
        r = controls.switch(self.con, self.spots["switch"], False, by="Asha's phone", fetch=self.ha, now=T0)
        self.assertFalse(r["on"])
        log = controls.overview(self.con, fetch=self.ha)["log"]
        self.assertEqual([(l["what"], l["by"]) for l in log], [("off", "Asha's phone"), ("on", "Asha's phone")])

    def test_valves_and_motors_need_minutes_and_the_motor_needs_an_open_valve(self):
        with self.assertRaises(ValueError):
            controls.switch(self.con, self.spots["valve"], True, fetch=self.ha, now=T0)
        with self.assertRaises(ValueError):
            controls.switch(self.con, self.spots["valve"], True, minutes=999, fetch=self.ha, now=T0)
        with self.assertRaisesRegex(ValueError, "open a valve first"):
            controls.switch(self.con, self.spots["borewell"], True, minutes=30, fetch=self.ha, now=T0)
        self.assertEqual(self.ha.calls, [])
        controls.switch(self.con, self.spots["valve"], True, minutes=30, fetch=self.ha, now=T0)
        self.assertEqual(self.ha.calls[-1], ("valve", "open_valve", "valve.zone_a"))
        controls.switch(self.con, self.spots["borewell"], True, minutes=20, fetch=self.ha, now=T0)
        self.assertEqual(self.ha.states["switch.motor"], "on")
        # closing the last open valve stops the motor first
        controls.switch(self.con, self.spots["valve"], False, fetch=self.ha, now=T0 + dt.timedelta(minutes=5))
        self.assertEqual(self.ha.calls[-2:], [("switch", "turn_off", "switch.motor"), ("valve", "close_valve", "valve.zone_a")])

    def test_time_up_switches_off_and_the_run_is_counted(self):
        controls.switch(self.con, self.spots["valve"], True, minutes=30, by="Ravi", fetch=self.ha, now=T0)
        self.assertEqual(controls.tick(self.con, fetch=self.ha, now=T0 + dt.timedelta(minutes=29)), [])
        self.assertEqual(controls.tick(self.con, fetch=self.ha, now=T0 + dt.timedelta(minutes=31)), [self.spots["valve"]])
        self.assertEqual(self.ha.states["valve.zone_a"], "closed")
        runs = book.listing(self.con, "irrigation_runs")
        rows = runs.get("rows") if isinstance(runs, dict) else runs
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["minutes"], 31)

    def test_home_assistant_down_is_logged_and_tried_again(self):
        controls.switch(self.con, self.spots["switch"], True, minutes=10, fetch=self.ha, now=T0)
        self.ha.down = True
        self.assertEqual(controls.tick(self.con, fetch=self.ha, now=T0 + dt.timedelta(minutes=11)), [])
        o = controls.overview(self.con, fetch=self.ha)
        self.assertIn("can't be reached", o["error"])
        self.assertFalse(o["log"][0]["ok"])
        self.ha.down = False
        self.assertEqual(controls.tick(self.con, fetch=self.ha, now=T0 + dt.timedelta(minutes=12)), [self.spots["switch"]])

    def test_sensors_are_not_switched(self):
        with self.assertRaises(ValueError):
            controls.switch(self.con, self.spots["tank"], True, fetch=self.ha, now=T0)


if __name__ == "__main__":
    unittest.main()
