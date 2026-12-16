import datetime as dt
import json
import os
import sqlite3
import tempfile
import time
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


class Wired(unittest.TestCase):
    """A farm with a motor, a valve, a bulb and a tank linked to the stand-in Home Assistant."""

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


class ControlsTest(Wired):
    def test_settings_check_the_token_and_never_return_it(self):
        with self.assertRaises(controls.Unreachable):
            controls.save_settings(self.con, {"url": "http://ha.local:8123", "token": "wrong"}, fetch=self.ha)
        s = controls.settings(self.con)
        self.assertEqual(s, {"url": "http://ha.local:8123", "has_token": True, "on": True, "pretend": False})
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


class StubbornHA(FakeHA):
    """Home Assistant on a bad day: `lost` does what it is told but the answer never comes; `stuck` switches say yes
    and stay as they are; `silent` ones give no state."""

    def __init__(self):
        super().__init__()
        self.lost, self.stuck, self.silent = False, set(), set()
        self.states["valve.zone_b"] = "closed"

    def __call__(self, method, url, headers, body):
        e = json.loads(body)["entity_id"] if body and "/services/" in url else None
        was = self.states.get(e)
        out = super().__call__(method, url, headers, body)
        if e in self.stuck:
            self.states[e] = was
        if self.lost:
            raise controls.Unreachable("Home Assistant can't be reached at that address (timed out)")
        return out

    def _state(self, e):
        return dict(super()._state(e), **({"state": "unavailable"} if e in self.silent else {}))


class Safety(Wired):

    def setUp(self):
        super().setUp()
        self.ha = StubbornHA()
        self.valve, self.motor = self.spots["valve"], self.spots["borewell"]
        controls.CONFIRM_TRIES, self.tries = 0, controls.__dict__.get("CONFIRM_TRIES")
        self.addCleanup(setattr, controls, "CONFIRM_TRIES", self.tries)

    def after(self, **k):
        return T0 + dt.timedelta(**k)

    def timers(self):
        return controls._meta(self.con, "control_timers", {})

    def on(self, spot=None, minutes=30, now=T0, **k):
        return controls.switch(self.con, spot or self.valve, True, minutes, fetch=self.ha, now=now, **k)

    def tick(self, **k):
        return controls.tick(self.con, fetch=self.ha, now=self.after(**k))

    def runs(self):
        return [r["minutes"] for r in book.listing(self.con, "irrigation_runs")["rows"]]

    def offs(self, eid="valve.zone_a"):
        return len([c for c in self.ha.calls if c[1] in ("close_valve", "turn_off") and c[2] == eid])


class SafetyTest(Safety):
    """A valve or a motor is never left on because something went wrong."""

    def test_a_lost_answer_still_ends_on_time(self):
        self.ha.lost = True
        with self.assertRaisesRegex(controls.Unreachable, "switches it off at 12:00"):
            self.on()
        self.assertEqual(self.ha.states["valve.zone_a"], "open")
        self.assertIn("may be on", " ".join(controls.overview(self.con, fetch=self.ha)["notes"]))
        self.ha.lost = False
        self.assertEqual(self.tick(minutes=31), [self.valve])
        self.assertEqual(self.ha.states["valve.zone_a"], "closed")
        self.assertEqual(self.runs(), [31])                                 # it did run: the water counts

    def test_a_start_that_never_arrived_counts_no_water(self):
        self.ha.down = True
        with self.assertRaises(controls.Unreachable):
            self.on()
        self.ha.down = False
        self.tick(minutes=31)
        self.assertEqual((self.timers(), self.runs()), ({}, []))

    def test_a_plain_no_leaves_no_timer(self):
        del self.ha.states["valve.zone_a"]
        self.ha.token = "another"
        with self.assertRaises(controls.Unreachable):
            self.on()
        self.assertEqual(self.timers(), {})

    def test_an_off_is_tried_until_the_valve_says_closed(self):
        self.on()
        self.ha.stuck = {"valve.zone_a"}
        self.assertEqual(self.tick(minutes=30), [])
        for i in range(1, 9):
            self.assertEqual(self.tick(minutes=30, seconds=15 * i), [])
        self.assertLessEqual(self.offs(), 6)                                # four at once, then one a minute
        self.assertGreaterEqual(self.offs(), 4)
        o = controls.overview(self.con, fetch=self.ha)
        self.assertIn("hasn't said that it is off", " ".join(o["notes"]))
        self.assertFalse(o["log"][0]["ok"])
        self.assertEqual(self.runs(), [])
        before = self.offs()
        self.tick(hours=3)
        self.tick(hours=3, minutes=2)
        self.assertEqual(self.offs(), before + 1)                           # every five minutes by now
        self.ha.stuck = set()
        self.assertEqual(self.tick(hours=3, minutes=6), [self.valve])
        self.assertEqual((self.timers(), self.ha.states["valve.zone_a"]), ({}, "closed"))
        self.assertEqual(self.runs(), [186])                                # all the time it ran
        self.assertLess(len(controls._meta(self.con, "control_log", [])), 6)
        self.assertEqual(controls.overview(self.con, fetch=self.ha)["notes"], [])

    def test_a_persons_off_that_got_no_answer_is_tried_again(self):
        self.on()
        self.ha.down = True
        with self.assertRaises(controls.Unreachable):
            controls.switch(self.con, self.valve, False, fetch=self.ha, now=self.after(minutes=5))
        self.ha.down = False
        self.assertEqual(self.tick(minutes=5, seconds=15), [self.valve])     # not at the end of its 30 minutes

    def test_closed_by_itself_after_the_off_is_not_told_again(self):
        self.on()
        self.ha.silent = {"valve.zone_a"}
        self.tick(minutes=30)
        self.ha.silent = set()
        self.assertEqual(self.tick(minutes=32), [self.valve])
        self.assertEqual((self.offs(), self.runs()), (1, [30]))

    def test_a_closing_valve_tells_the_motor_even_without_states(self):
        self.on()
        self.on(self.motor, 60)
        self.ha.down = True
        self.tick(minutes=31)
        self.assertTrue(self.timers()[self.motor].get("off_at") and self.timers()[self.valve].get("off_at"))
        self.ha.down = False
        self.tick(minutes=31, seconds=15)
        self.assertEqual((self.ha.states["switch.motor"], self.ha.states["valve.zone_a"], self.timers()), ("off", "closed", {}))

    def test_disconnecting_switches_off_first_or_refuses(self):
        self.on()
        controls.link(self.con, self.valve, None, fetch=self.ha, now=self.after(minutes=1))
        self.assertEqual((self.ha.states["valve.zone_a"], self.timers()), ("closed", {}))
        controls.link(self.con, self.valve, "valve.zone_a")
        self.on()
        for bad in ("down", "stuck"):
            setattr(self.ha, bad, {"valve.zone_a"} if bad == "stuck" else True)
            for to in (None, "valve.zone_b"):
                with self.assertRaisesRegex(ValueError, "stays connected"):
                    controls.link(self.con, self.valve, to, fetch=self.ha, now=self.after(minutes=2))
                self.assertEqual(controls._meta(self.con, "control_links", {})[self.valve], "valve.zone_a")
                self.assertIn(self.valve, self.timers())
            setattr(self.ha, bad, set() if bad == "stuck" else False)
        self.ha.stuck = {"valve.zone_a"}                                    # gone for good: let go after an hour
        controls.link(self.con, self.valve, None, fetch=self.ha, now=self.after(hours=2))
        self.assertEqual(self.timers(), {})

    def test_disconnecting_waits_a_moment_for_a_slow_valve(self):
        self.on()
        self.ha.stuck = {"valve.zone_a"}
        controls.CONFIRM_TRIES = 3
        real = time.sleep
        controls.time.sleep = lambda s: self.ha.states.update({"valve.zone_a": "closed"})     # it reports now
        try:
            controls.link(self.con, self.valve, None, fetch=self.ha, now=self.after(minutes=1))
        finally:
            controls.time.sleep = real
        self.assertEqual((self.offs(), self.timers()), (1, {}))

    def test_home_assistant_is_not_let_go_while_something_runs(self):
        self.on(now=controls._now())
        self.ha.stuck = {"valve.zone_a"}
        with self.assertRaises(ValueError):
            controls.save_settings(self.con, {"url": ""}, fetch=self.ha)
        self.assertTrue(controls.settings(self.con)["on"])
        self.ha.stuck = set()
        self.assertFalse(controls.save_settings(self.con, {"url": ""}, fetch=self.ha)["on"])
        self.assertEqual((self.ha.states["valve.zone_a"], self.timers()), ("closed", {}))

    def test_a_valve_removed_from_the_map_still_closes(self):
        self.on()
        self.con.execute("UPDATE spots SET deleted_at='2026-12-13T06:05:00Z' WHERE uid=?", (self.valve,))
        self.assertEqual(self.tick(minutes=31), [self.valve])
        self.assertEqual((self.ha.states["valve.zone_a"], self.timers()), ("closed", {}))

    def test_on_again_keeps_the_start_and_the_later_end(self):
        self.on(minutes=60)
        self.on(minutes=10, now=self.after(minutes=20))
        t = self.timers()[self.valve]
        self.assertEqual((t["since"], t["until"]), ("2026-12-13T06:00:00Z", "2026-12-13T07:00:00Z"))
        self.on(minutes=60, now=self.after(minutes=30))
        self.assertEqual(self.timers()[self.valve]["until"], "2026-12-13T07:30:00Z")
        self.tick(minutes=90)
        self.assertEqual(self.runs(), [90])

    def test_closed_by_hand_then_opened_starts_afresh(self):
        self.on(minutes=60)
        self.ha.states["valve.zone_a"] = "closed"
        self.on(minutes=10, now=self.after(minutes=20))
        self.assertEqual(self.timers()[self.valve]["until"], "2026-12-13T06:30:00Z")

    def test_the_motor_starts_while_the_valves_word_is_on_its_way(self):
        self.ha.stuck = {"valve.zone_a"}                                    # told to open, still reported closed
        self.on()
        self.on(self.motor, 20, now=self.after(seconds=5))
        self.assertEqual(self.ha.states["switch.motor"], "on")
        controls.switch(self.con, self.motor, False, fetch=self.ha, now=self.after(minutes=1))
        with self.assertRaisesRegex(ValueError, "open a valve first"):       # by now it would have said so
            self.on(self.motor, 20, now=self.after(minutes=5))
        self.ha.silent = {"valve.zone_a"}
        self.on(self.motor, 20, now=self.after(minutes=5))

    def test_a_valve_that_never_answered_doesnt_start_the_motor(self):
        self.ha.lost = True
        with self.assertRaises(controls.Unreachable):
            self.on()
        self.ha.lost, self.ha.silent = False, {"valve.zone_a"}
        with self.assertRaisesRegex(ValueError, "open a valve first"):
            self.on(self.motor, 20)

    def test_unavailable_is_no_answer(self):
        self.ha.silent = {"valve.zone_a"}
        d = {d["uid"]: d for d in controls.overview(self.con, fetch=self.ha)["devices"]}[self.valve]
        self.assertIsNone(d["state"])

    def test_the_register_uses_the_farms_clock(self):
        late = dt.datetime(2026, 12, 12, 20, 30, tzinfo=dt.timezone.utc)      # 02:00 on the 13th in India
        was = os.environ.get("TZ")
        os.environ["TZ"] = "UTC"
        time.tzset()
        try:
            self.on(now=late)
            controls.switch(self.con, self.valve, False, fetch=self.ha, now=late + dt.timedelta(minutes=10))
        finally:
            os.environ.pop("TZ") if was is None else os.environ.update(TZ=was)
            time.tzset()
        row = book.listing(self.con, "irrigation_runs")["rows"][0]
        self.assertEqual((row["day"], row["start"]), ("2026-12-13", "02:00"))


class ScheduleSafetyTest(Safety):
    """Schedules: from their next time on, tried again within the two hours, never twice and never after."""

    def local(self, hhmm, day=13, sec=0):
        h, m = map(int, hhmm.split(":"))
        return dt.datetime(2026, 12, day, h, m, sec, tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30))).astimezone(dt.timezone.utc)

    def add(self, made="20:00", day=12, **k):
        body = dict({"spot": self.valve, "at": "06:00", "minutes": 40}, **k)
        return controls.save_schedule(self.con, body, now=self.local(made, day))["schedules"]

    def run_at(self, hhmm, day=13, sec=0):
        return controls.tick(self.con, fetch=self.ha, now=self.local(hhmm, day, sec))

    def ons(self, eid="valve.zone_a"):
        return len([c for c in self.ha.calls if c[1] in ("open_valve", "turn_on") and c[2] == eid])

    def test_made_after_its_time_starts_at_its_next_time(self):
        for made, then in (("07:00", "07:01"), ("12:00", "12:01")):
            xs = self.add(made, 13, every_days=3)
            self.run_at(then)
            self.assertEqual((self.ons(), controls._meta(self.con, "control_log", [])), (0, []))
            controls.save_schedule(self.con, {"uid": xs[0]["uid"], "delete": True})
        self.add("12:00", 13, every_days=3)
        self.run_at("06:00", 14)
        self.assertEqual(self.ons(), 1)

    def test_resumed_or_moved_after_its_time(self):
        x = self.add(on=False)[0]
        x = controls.save_schedule(self.con, dict(x, on=True), now=self.local("07:00"))["schedules"][0]
        self.run_at("07:01")
        self.assertEqual(self.ons(), 0)
        controls.save_schedule(self.con, dict(x, at="08:00"), now=self.local("07:05"))      # later today: today
        self.run_at("08:00")
        self.assertEqual(self.ons(), 1)

    def test_the_plans_minutes_are_shared_over_the_schedules_days(self):
        real = controls.watering
        controls.watering = lambda *a, **k: {"zones": [{"spot": self.valve, "minutes": 90, "every_days": 3, "skip": False}]}
        self.addCleanup(setattr, controls, "watering", real)
        self.add(minutes=None, every_days=1)
        self.run_at("06:00")
        self.assertEqual(self.timers()[self.valve]["minutes"], 30)
        self.assertEqual(controls._plan_minutes({"minutes": 90, "every_days": 3}, 3), 90)
        self.assertEqual(controls._plan_minutes({"minutes": 90, "every_days": 1}, 7), 240)
        self.assertIsNone(controls._plan_minutes({"minutes": 0, "every_days": 1}, 7))

    def test_no_answer_is_tried_again_within_the_window(self):
        self.add()
        self.add(spot=self.motor, minutes=30)
        self.ha.down = True
        for sec in (0, 15, 30, 45):
            self.run_at("06:00", sec=sec)
        self.run_at("06:10")
        self.ha.down = False
        self.run_at("06:20")
        self.assertEqual((self.ha.states["valve.zone_a"], self.ha.states["switch.motor"]), ("open", "on"))
        self.assertEqual(self.timers()[self.valve]["until"], "2026-12-13T01:30:00Z")       # 40 minutes from now
        self.run_at("06:25")
        self.assertEqual((self.ons(), self.ons("switch.motor")), (1, 1))
        self.assertLess(len(controls._meta(self.con, "control_log", [])), 6)

    def test_never_after_the_window(self):
        self.add()
        self.ha.down = True
        for t in ("06:00", "07:00", "08:00", "08:01"):
            self.run_at(t)
        self.ha.down = False
        self.run_at("08:02")
        self.run_at("09:00")
        self.assertEqual((self.ons(), self.ha.states["valve.zone_a"], self.timers()), (0, "closed", {}))
        self.assertTrue([x for x in controls._meta(self.con, "control_log", []) if "didn't answer for 2 hours" in x["words"]])

    def test_a_lost_answer_is_not_told_twice(self):
        self.add(minutes=5)
        self.ha.lost = True
        self.run_at("06:00")
        self.assertEqual(self.ons(), 1)
        self.run_at("06:01")                                                # still no answer: can't tell, so not told
        self.ha.lost = False
        self.run_at("06:02")
        self.assertEqual(self.ons(), 1)
        self.run_at("06:05")
        self.run_at("06:10")
        self.assertEqual((self.ons(), self.ha.states["valve.zone_a"], self.timers()), (1, "closed", {}))

    def test_a_lost_answer_learnt_at_the_end_is_not_told_twice(self):
        self.add(minutes=5)
        self.ha.lost = True
        self.run_at("06:00")
        self.ha.lost = False
        self.run_at("06:06")                                                # the computer was away meanwhile
        self.run_at("06:10")
        self.assertEqual((self.ons(), self.ha.states["valve.zone_a"], self.runs()), (1, "closed", [6]))

    def test_switched_off_by_a_person_is_not_started_again(self):
        self.add()
        self.ha.lost = True
        self.run_at("06:00")
        self.ha.lost = False
        controls.switch(self.con, self.valve, False, by="Asha's phone", fetch=self.ha, now=self.local("06:00", sec=30))
        self.run_at("06:05")
        self.assertEqual((self.ons(), self.ha.states["valve.zone_a"]), (1, "closed"))


class PretendTest(unittest.TestCase):
    """A demo farm's pretend switches: no Home Assistant, the same rules, sensors that move with what runs."""

    def setUp(self):
        d = tempfile.mkdtemp()
        os.environ["FARMSTORIES_KEYDIR"] = d
        self.con = sqlite3.connect(os.path.join(d, "farm.gpkg"))
        schema.create_farm_file(self.con, "Demo", "d", "2026-12-13T00:00:00Z")
        for uid, layer in (("pump", "borewell"), ("va", "valve"), ("tank", "tank"), ("soil", "sensor")):
            self.con.execute("INSERT INTO spots (uid, name, layer, attrs, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                             (uid, uid, layer, "{}", "2026-12-13T00:00:00Z", "2026-12-13T00:00:00Z"))
        controls.pretend(self.con, [
            ("pump", "switch.pump", "Pump", {}), ("va", "valve.zone_a", "Zone A", {}),
            ("tank", "sensor.tank", "Tank", {"value": 50, "unit_of_measurement": "%", "kind": "tank", "filled_by": "switch.pump"}),
            ("soil", "sensor.soil", "Soil", {"value": 20, "unit_of_measurement": "%", "kind": "soil", "watered_by": "valve.zone_a"})])
        self.con.commit()

    def test_on_without_home_assistant(self):
        o = controls.overview(self.con)
        self.assertEqual((o["on"], o["pretend"], o["url"], o["error"]), (True, True, "", None))
        self.assertEqual({d["uid"]: d["state"] for d in o["devices"]},
                         {"pump": "off", "va": "closed", "tank": "50.0", "soil": "20.0"})
        self.assertEqual(len(controls.entities(self.con)["entities"]), 4)

    def test_same_rules_and_sensors_move(self):
        with self.assertRaises(ValueError):           # the motor never runs against closed valves
            controls.switch(self.con, "pump", True, 10, by="t")
        self.assertEqual(controls.switch(self.con, "va", True, 20, by="t")["state"], "open")
        self.assertTrue(controls.switch(self.con, "pump", True, 20, by="t")["on"])
        st = controls._meta(self.con, "pretend_states", {})     # ten minutes on: the tank fills, the soil wets
        st["_at"] = controls._iso(controls._now() - dt.timedelta(minutes=10))
        controls._put(self.con, "pretend_states", st)
        vals = {d["uid"]: float(d["state"]) for d in controls.overview(self.con)["devices"] if d["uid"] in ("tank", "soil")}
        self.assertGreater(vals["tank"], 50)
        self.assertGreater(vals["soil"], 20)
        controls.switch(self.con, "va", False, by="t")            # closing the last valve stops the pump first
        self.assertEqual({d["uid"]: d["state"] for d in controls.overview(self.con)["devices"]}["pump"], "off")
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM irrigation_runs").fetchone()[0], 0)   # under half a minute

    def test_a_real_home_assistant_replaces_them(self):
        ha = FakeHA()
        controls.save_settings(self.con, {"url": "http://ha.local:8123", "token": "stand-in-ha"}, fetch=ha)
        self.assertFalse(controls.settings(self.con)["pretend"])


class ScheduleTest(PretendTest):
    """Watering schedules: once on their day at their time, valves before the motor, missed when very late, skipped
    after rain. The farm's clock is India's here (5:30 ahead of UTC)."""

    def at(self, day, hhmm):
        h, m = map(int, hhmm.split(":"))
        return dt.datetime(2026, 12, day, h, m, tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30))).astimezone(dt.timezone.utc)

    def state(self, uid):
        return {d["uid"]: d["state"] for d in controls.overview(self.con)["devices"]}[uid]

    def test_valve_then_motor_once_a_day_and_every_other_day(self):
        controls.save_schedule(self.con, {"spot": "pump", "at": "06:00", "minutes": 30, "every_days": 2}, now=self.at(13, "12:00"))
        controls.save_schedule(self.con, {"spot": "va", "at": "06:00", "minutes": 40, "every_days": 2}, now=self.at(13, "12:00"))
        self.assertEqual(controls.run_schedules(self.con, now=self.at(14, "05:59")), [])
        self.assertEqual(len(controls.run_schedules(self.con, now=self.at(14, "06:01"))), 2)
        self.assertEqual((self.state("va"), self.state("pump")), ("open", "on"))     # the valve went first
        t = controls._meta(self.con, "control_timers", {})
        self.assertEqual((t["va"]["minutes"], t["va"]["by"]), (40, "Schedule (06:00)"))
        self.assertEqual(controls.run_schedules(self.con, now=self.at(14, "06:02")), [])   # once a day
        self.assertEqual(controls.run_schedules(self.con, now=self.at(15, "06:01")), [])   # every other day
        self.assertEqual(len(controls.run_schedules(self.con, now=self.at(16, "06:01"))), 2)

    def test_very_late_is_missed_not_run(self):
        controls.save_schedule(self.con, {"spot": "va", "at": "06:00", "minutes": 40}, now=self.at(13, "12:00"))
        controls.run_schedules(self.con, now=self.at(14, "09:30"))
        self.assertEqual(self.state("va"), "closed")
        self.assertIn("missed", controls._meta(self.con, "control_log", [])[-1]["words"])

    def test_skipped_after_rain(self):
        from farmstories import water
        controls.save_schedule(self.con, {"spot": "va", "at": "06:00", "minutes": 40}, now=self.at(13, "12:00"))
        real = water.recent_rain
        water.recent_rain = lambda con, day, days=2: 22.0
        try:
            controls.run_schedules(self.con, now=self.at(14, "06:05"))
        finally:
            water.recent_rain = real
        self.assertEqual(self.state("va"), "closed")
        self.assertIn("skipped: 22 mm", controls._meta(self.con, "control_log", [])[-1]["words"])

    def test_what_a_schedule_must_say(self):
        with self.assertRaises(ValueError):
            controls.save_schedule(self.con, {"spot": "tank", "at": "06:00", "minutes": 10})     # a sensor
        with self.assertRaises(ValueError):
            controls.save_schedule(self.con, {"spot": "pump", "at": "06:00"})                    # a motor needs minutes
        with self.assertRaises(ValueError):
            controls.save_schedule(self.con, {"spot": "va", "at": "6 am", "minutes": 10})
        x = controls.save_schedule(self.con, {"spot": "va", "at": "18:30"})["schedules"][0]      # a valve: as planned
        self.assertIsNone(x["minutes"])
        self.assertEqual(controls.save_schedule(self.con, {"uid": x["uid"], "delete": True})["schedules"], [])


class SensorRulesTest(PretendTest):
    """Sensors feed the watering: a wet soil probe skips its zone; a full tank stops a motor that only fills it."""

    def setUp(self):
        super().setUp()
        from farmstories.gpkg import geojson_to_wkb, make_blob
        pt = lambda x, y: make_blob(geojson_to_wkb({"type": "Point", "coordinates": [x, y]}))   # noqa: E731
        self.con.execute("UPDATE spots SET geom=? WHERE uid='soil'", (pt(76.001, 12.001),))
        self.con.execute("UPDATE spots SET name='Valve A' WHERE uid='va'")
        ring = [[76.0, 12.0], [76.002, 12.0], [76.002, 12.002], [76.0, 12.002], [76.0, 12.0]]
        self.con.execute("INSERT INTO areas (uid, name, layer, geom, attrs, created_at, updated_at) VALUES "
                         "('za','Zone A','irrigation_zone',?,?,?,?)",
                         (make_blob(geojson_to_wkb({"type": "Polygon", "coordinates": [ring]})),
                          json.dumps({"valve": "Valve A", "flow_lph": 1000, "state": "built"}), "2026-12-13T00:00:00Z",
                          "2026-12-13T00:00:00Z"))
        self.con.commit()

    def soil(self, v):
        st = controls._meta(self.con, "pretend_states", {})
        st["sensor.soil"]["state"] = str(v)
        st["_at"] = controls._iso(controls._now())
        controls._put(self.con, "pretend_states", st)

    def test_wet_soil_skips_the_zone_and_its_schedule(self):
        self.soil(20)
        z = controls.watering(self.con)["zones"][0]
        self.assertEqual((z["spot"], z["soil_pct"], z["skip"]), ("va", 20.0, False))
        self.soil(34)
        z = controls.watering(self.con)["zones"][0]
        self.assertTrue(z["skip"])
        self.assertIn("still wet (34 %", z["why"])
        controls.save_schedule(self.con, {"spot": "va", "at": "06:00", "minutes": 30}, now=T0)
        now = dt.datetime(2026, 12, 14, 0, 35, tzinfo=dt.timezone.utc)          # 06:05 on the farm's clock
        controls.run_schedules(self.con, now=now)
        self.assertIn("skipped: the soil is still wet", controls._meta(self.con, "control_log", [])[-1]["words"])

    def test_a_motor_filling_a_tank_runs_with_valves_closed_and_stops_when_full(self):
        self.assertEqual(controls.set_fills(self.con, "pump", "tank")["fills"], ["tank"])
        self.assertEqual(controls.set_fills(self.con, "pump", None)["fills"], [])
        controls.set_fills(self.con, "pump", "tank")
        self.assertEqual({d["uid"]: d["fills"] for d in controls.overview(self.con)["devices"]}["pump"], ["tank"])
        self.assertTrue(controls.switch(self.con, "pump", True, 60, by="t")["on"])     # no valve open: it fills the tank
        self.assertEqual(controls.tick(self.con), [])
        st = controls._meta(self.con, "pretend_states", {})
        st["sensor.tank"]["state"] = "99"
        st["_at"] = controls._iso(controls._now())
        controls._put(self.con, "pretend_states", st)
        self.assertEqual(controls.overview(self.con)["notes"], ["tank is full (99 %)."])
        self.assertEqual(controls.tick(self.con), ["pump"])
        self.assertIn("tank is full", controls._meta(self.con, "control_log", [])[-1]["by"])
        self.assertNotIn("pump", controls._meta(self.con, "control_timers", {}))

class RoutesTest(PretendTest):
    """The read routes answer (a guard: they once went missing in an edit)."""

    def test_get_routes(self):
        path = [r[2] for r in self.con.execute("PRAGMA database_list")][0]

        class Sync:
            def _con(self):
                return sqlite3.connect(path)

        class H:
            sent = []

            def _send(self, code, body):
                self.sent.append((code, body))
        h = H()
        for p in ("/controls", "/controls/watering", "/controls/entities", "/controls/readings/tank"):
            self.assertTrue(controls.handle_get(Sync(), h, p), p)
        self.assertEqual([c for c, _ in h.sent], [200, 200, 200, 200])
        self.assertFalse(controls.handle_get(Sync(), h, "/elsewhere"))


if __name__ == "__main__":
    unittest.main()
