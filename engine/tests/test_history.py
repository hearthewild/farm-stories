import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from farmstories import history, schema, water, weather

TODAY = dt.date(2026, 12, 9)


def fake_power(url):
    """Two years of NASA days: 2 mm every day, 30 mm a day 1-5 June."""
    q = dict(p.split("=") for p in url.split("?")[1].split("&"))
    d, end = dt.datetime.strptime(q["start"], "%Y%m%d").date(), dt.datetime.strptime(q["end"], "%Y%m%d").date()
    rain, tx, tn = {}, {}, {}
    while d <= end:
        k = d.strftime("%Y%m%d")
        rain[k] = 30.0 if d.month == 6 and d.day <= 5 else 2.0
        tx[k], tn[k] = 30.0, 18.0
        d += dt.timedelta(days=1)
    return {"properties": {"parameter": {"PRECTOTCORR": rain, "T2M_MAX": tx, "T2M_MIN": tn}}}


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(os.path.join(tempfile.mkdtemp(), "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")
        # The station measured 4 mm a day through November 2026.
        for i in range(30):
            day = dt.date(2026, 11, 1) + dt.timedelta(days=i)
            self.con.execute("INSERT INTO events (uid, created_at, updated_at, device_uid, at, kind, subject_type, notes, origin, attrs) "
                             "VALUES (?, 'x', 'x', 'd', ?, 'weather', 'farm', '', 'manual', ?)",
                             ("wx-%s" % day, day.isoformat() + "T00:00:00Z",
                              json.dumps({"how": "measured", "rain_mm": 4.0, "t_max": 28, "t_min": 17, "hours_logged": 24})))
        self.con.commit()
        self.p = mock.patch.object(weather, "_place", return_value={"lat": 10.0, "lon": 76.0})
        self.p.start()
        self.addCleanup(self.p.stop)
        with mock.patch.object(history, "FIRST", dt.date(2025, 1, 1)):
            history.ensure(self.con, fake_power, TODAY)

    def test_station_wins_and_nasa_fills(self):
        c = history.climate(self.con, TODAY)
        self.assertEqual(len(c["rain_days"]), 365)
        self.assertIn("station for 30 days", c["rain_from"])
        self.assertIn("NASA POWER", c["rain_from"])
        self.assertAlmostEqual(c["normal_mm_day"][10], (30 * 2 + 30 * 4) / 60, places=2)   # Nov: one NASA year, one station
        self.assertTrue(all(c["et0"]))

    def test_leaving_nasa_out(self):
        history.set_use_online(self.con, False)
        c = history.climate(self.con, TODAY)
        self.assertEqual((len(c["rain_days"]), c["online"]), (30, False))
        self.assertEqual(c["normal_mm_day"][0], None)          # no January without NASA

    def test_overview_compares_and_finds_onset(self):
        o = history.overview(self.con, TODAY)
        self.assertEqual([y["year"] for y in o["years"]], [2025, 2026])
        self.assertEqual(o["both"], [{"month": "2026-11", "station_mm": 120, "nasa_mm": 60}])
        self.assertEqual(o["station_vs_nasa_pct"], 100)
        self.assertEqual([x["on"] for x in o["onset"]], ["2025-06-01", "2026-06-01"])

    def test_a_record_without_sunlight_is_fetched_again_whole(self):
        asked = []

        def sunny_power(url):
            asked.append(url)
            out = fake_power(url)
            par = out["properties"]["parameter"]
            par["ALLSKY_SFC_SW_DWN"] = {k: 20.0 for k in par["PRECTOTCORR"]}
            par["RH2M"] = {k: 75.0 for k in par["PRECTOTCORR"]}
            par["WS2M"] = {k: 1.5 for k in par["PRECTOTCORR"]}
            out["geometry"] = {"type": "Point", "coordinates": [76.0, 10.0, 640.0]}
            return out
        k = json.loads(self.con.execute("SELECT value FROM farm_meta WHERE key='wx_history'").fetchone()[0])
        self.assertEqual(set(k["sun"]), {None})                     # NASA sent no sunlight in setUp
        before = history.climate(self.con, TODAY)["et0"]
        for key in ("sun", "rh", "wind"):
            k.pop(key)                                              # as kept before sunlight was added
        self.con.execute("UPDATE farm_meta SET value=? WHERE key='wx_history'", (json.dumps(k),))
        with mock.patch.object(history, "FIRST", dt.date(2025, 1, 1)):
            k = history.ensure(self.con, sunny_power, TODAY)
        self.assertIn("start=20250101", asked[0])                   # fetched again from the start
        self.assertIn("ALLSKY_SFC_SW_DWN", asked[0])
        self.assertEqual((k["elev_m"], k["sun"][0], k["rh"][0], k["wind"][0]), (640.0, 20.0, 75.0, 1.5))
        self.assertEqual(len(weather.sunlight(self.con)), len(k["sun"]))
        c = history.climate(self.con, TODAY)
        after = c["et0"]
        self.assertNotEqual(before, after)                          # Penman-Monteith now, with the sunlight
        self.assertEqual(c["et0_temp"], before)                     # and temperature alone, beside it
        # the watering plan gives both
        w = water.watering(self.con, [], water.settings(self.con), TODAY)
        self.assertEqual([m["et0_mm"] for m in w["months"]], after)
        self.assertEqual([m["et0_mm"] for m in w["by_temperature"]["months"]], before)
        self.assertIn("Penman-Monteith", w["how"][0])
        self.con.execute("INSERT INTO farm_meta VALUES ('wx_et0', 'temperature')")
        self.assertEqual(history.climate(self.con, TODAY)["et0"], before)
        self.assertNotIn("by_temperature", water.watering(self.con, [], water.settings(self.con), TODAY))
        self.assertEqual(history.ensure(self.con, sunny_power, TODAY)["sun"][0], 20.0)   # kept: not asked again
        self.assertEqual(len(asked), 1)

    def test_top_up_keeps_old_days(self):
        n = len(json.loads(self.con.execute("SELECT value FROM farm_meta WHERE key='wx_history'").fetchone()[0])["rain"])
        history.ensure(self.con, fake_power, TODAY + dt.timedelta(days=10))
        k = json.loads(self.con.execute("SELECT value FROM farm_meta WHERE key='wx_history'").fetchone()[0])
        self.assertEqual((k["start"], len(k["rain"])), ("2025-01-01", n + 10))


if __name__ == "__main__":
    unittest.main()
