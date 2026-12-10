"""The farm's WeeWX station: records copied in metric, days added up, pulled again without doubling."""
import json
import os
import sqlite3
import subprocess
import tempfile
import unittest

from farmstories import station as S
from farmstories import weather as W
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.test_import import build_source

D0 = 1733077800  # 2024-12-02 00:00 IST


class StationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, farm, "Test farm")
        self.con = sqlite3.connect(farm)
        upgrade(self.con)
        # A WeeWX archive in US units (usUnits 1), every 5 minutes for a day and a bit.
        self.pi = os.path.join(self.tmp.name, "weewx.sdb")
        p = sqlite3.connect(self.pi)
        p.execute("CREATE TABLE archive (dateTime INTEGER PRIMARY KEY, usUnits INTEGER, interval INTEGER, outTemp REAL, "
                  "outHumidity REAL, rain REAL, windSpeed REAL, windGust REAL, barometer REAL)")
        for i in range(1, 300):
            p.execute("INSERT INTO archive VALUES (?,1,5,?,80,?,2.237,4.474,29.92)",
                      (D0 + i * 300, 68 + (i % 20), 0.04 if i < 10 else 0))
        p.commit()
        p.close()
        self.calls = []

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def run_here(self, argv):
        self.calls.append(argv)
        if argv[0] == "sh":
            return S.DBS[0] + "\n"
        argv = [self.pi if a == S.DBS[0] else a for a in argv]
        return subprocess.run(argv, capture_output=True, text=True, check=True).stdout

    def test_pull_and_days(self):
        r = S.pull(self.con, run=self.run_here)
        self.assertEqual(r["added"], 299)
        t, rain, wind = self.con.execute("SELECT t_c, rain_mm, wind_ms FROM station_archive ORDER BY at LIMIT 1").fetchone()
        self.assertAlmostEqual(t, (69 - 32) / 1.8, places=1)
        self.assertAlmostEqual(rain, 1.016, places=2)
        self.assertAlmostEqual(wind, 1.0, places=1)
        a = json.loads(self.con.execute("SELECT attrs FROM events WHERE uid='wx-2024-12-02'").fetchone()[0])
        self.assertEqual(a["rain_mm"], 9.1)            # 9 × 0.04 in
        self.assertGreater(a["hours_logged"], 23)
        self.assertTrue(all("mode=ro" in c[2] for c in self.calls if c[0] == "python3"))
        again = S.pull(self.con, run=self.run_here)
        self.assertEqual(again["added"], 0)

    def test_live_from_site_in_us_units(self):
        S._LIVE.clear()
        S.save_settings(self.con, {"site": "https://wx.example.org"})
        page = {"site": "Somewhere", "current": {"datetime_raw": "1796799900", "outTemp": "68.0 &#176;F", "outHumidity": "52%",
                                                 "windspeed": "10 mph", "windGust": "20 mph", "barometer": "29.92 inHg",
                                                 "rainRate": "0.10 in/hr", "windcompass": "E"},
                "day": {"outTemp": {"min": "50.0 &#176;F", "max": "86.0 &#176;F"}, "rain": {"sum": "0.50 in"}}}
        asked = []
        live = S.live(self.con, fetch=lambda u: asked.append(u) or page, now=1000)
        self.assertEqual(asked, ["https://wx.example.org/json/weewx_data.json"])
        n = live["now"]
        self.assertEqual((live["source"], n["temp_c"], n["today"]["t_max"], n["rain_today_mm"]), ("site", 20.0, 30.0, 12.7))
        self.assertAlmostEqual(n["wind_ms"], 4.5, places=1)
        self.assertAlmostEqual(n["pressure_hpa"], 1013.2, places=0)
        S.live(self.con, fetch=lambda u: asked.append(u) or page, now=1030)       # kept for a minute
        self.assertEqual(len(asked), 1)

    def test_live_falls_back_to_the_station(self):
        S._LIVE.clear()
        S.pull(self.con, run=self.run_here)
        S.save_settings(self.con, {"site": "https://offline.example.org"})

        def down(u):
            raise OSError("offline")
        live = S.live(self.con, fetch=down, now=5000)
        self.assertEqual(live["source"], "station")
        self.assertIn("no live data", live["problem"])
        self.assertIsNotNone(live["now"]["temp_c"])

    def test_settings_checked(self):
        for bad in ({"host": "pi; rm -rf /"}, {"site": "javascript:alert(1)"}, {"key": "/etc/passwd"}):
            with self.assertRaises(ValueError):
                S.save_settings(self.con, bad)
        s = S.save_settings(self.con, {"host": "weatherpi.local", "user": "weewx"})
        self.assertEqual(s["host"], "weatherpi.local")


if __name__ == "__main__":
    unittest.main()
