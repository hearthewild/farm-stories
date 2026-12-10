"""Weather card: station days, the area's days without a station, and the spray check. No internet: a stand-in web."""
import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import weather as W
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.test_import import build_source

NOW = dt.datetime(2026, 12, 9, 6, 0, tzinfo=dt.timezone.utc)


def power(url):
    if "climatology" in url:
        return {"properties": {"parameter": {"T2M": {m: 22.0 for m in ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]},
                                             "PRECTOTCORR": {m: 2.0 for m in ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]}}}}
    days = {}
    d = dt.date(2025, 1, 1)
    while d <= dt.date(2026, 12, 8):
        days[d.strftime("%Y%m%d")] = d
        d += dt.timedelta(days=1)
    rain = {k: (6.0 if v >= dt.date(2026, 12, 5) else 0.0) for k, v in days.items()}
    return {"properties": {"parameter": {"T2M": {k: 22.0 for k in days}, "T2M_MAX": {k: 28.0 for k in days},
                                         "T2M_MIN": {k: 16.0 for k in days}, "PRECTOTCORR": rain,
                                         "RH2M": {k: 70.0 for k in days}, "WS2M": {k: 1.0 for k in days}}}}


def met(url):
    ts = [{"time": "2026-12-09T05:00:00Z", "data": {"instant": {"details": {"air_temperature": 24.0, "relative_humidity": 60,
                                                                           "wind_speed": 1.2}},
                                                   "next_1_hours": {"summary": {"symbol_code": "fair_day"}, "details": {"precipitation_amount": 0}}}}] * 25
    return {"properties": {"timeseries": ts}}


class Web:
    def __init__(self):
        self.asked = []

    def __call__(self, url):
        self.asked.append(url)
        return met(url) if "api.met.no" in url else power(url)


class WeatherTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, farm, "Test farm")
        self.con = sqlite3.connect(farm)
        upgrade(self.con)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def test_area_weather_without_a_station(self):
        web = Web()
        out = W.farm_weather(self.con, web, NOW)
        self.assertEqual(out["source"], "area")
        self.assertEqual(out["data_to"], "2026-12-08")
        self.assertEqual(out["wet_spell_days"], 4)          # 5-8 Dec, 6 mm each
        self.assertEqual(out["rain_30d"][0]["rain_mm"], 24.0)
        self.assertEqual(out["rain_30d_usual_mm"], 60.0)
        self.assertTrue(out["now"]["spray_ok"])
        # Only a rounded place is ever sent, and no person is named.
        for u in web.asked:
            self.assertRegex(u, r"(lat|latitude)=-?\d+\.\d{1,2}(&|$)")
        self.assertNotIn("@", W.UA)
        # Kept, so a second look does not ask again.
        n = len(web.asked)
        W.farm_weather(self.con, web, NOW + dt.timedelta(minutes=5))
        self.assertEqual(len(web.asked), n)

    def test_station_days_win_and_gaps_are_filled(self):
        for i in range(30):
            day = (dt.date(2026, 12, 8) - dt.timedelta(days=i)).isoformat()
            self.con.execute("INSERT INTO events (uid, created_at, updated_at, at, kind, subject_type, origin, attrs) "
                             "VALUES (?, 'x', 'x', ?, 'weather', 'farm', 'station', ?)",
                             ("wx-" + day, day, json.dumps({"t_min": 15, "t_max": 27, "rain_mm": 0.0, "hours_logged": 24,
                                                               "how": "measured"})))
        out = W.farm_weather(self.con, Web(), NOW)
        self.assertEqual(out["source"], "station")
        self.assertEqual(out["wet_spell_days"], 0)          # the station's dry days win over the area's rain
        self.assertGreater(out["filled_days"], 300)         # earlier days come from the area
        self.assertEqual(out["gdd"], {"since": "2026-11-09", "base_c": 10.0, "value": 330.0})  # station days only: 30 x 11

    def test_works_with_nothing_reachable(self):
        """Hear The Wild, NASA and MET Norway all down: the card uses what the farm file holds and says what failed."""
        def down(url):
            raise OSError("unreachable")
        out = W.farm_weather(self.con, down, NOW)
        self.assertIsNone(out["source"])                    # nothing kept yet: the card hides, nothing breaks
        self.assertEqual(len(out["errors"]), 2)
        for i in range(25):                                 # station days fetched earlier stay usable
            day = (dt.date(2026, 12, 8) - dt.timedelta(days=i)).isoformat()
            self.con.execute("INSERT INTO events (uid, created_at, updated_at, at, kind, subject_type, origin, attrs) "
                             "VALUES (?, 'x', 'x', ?, 'weather', 'farm', 'station', ?)",
                             ("wx-" + day, day, json.dumps({"t_min": 15, "t_max": 27, "rain_mm": 3.0, "hours_logged": 24,
                                                               "how": "measured"})))
        out = W.farm_weather(self.con, down, NOW)
        self.assertEqual(out["source"], "station")
        self.assertEqual(out["wet_spell_days"], 25)
        self.assertIsNone(out["now"])
        W.farm_weather(self.con, Web(), NOW)                # once reachable again, kept copies are used offline
        out = W.farm_weather(self.con, down, NOW + dt.timedelta(hours=1))
        self.assertIsNotNone(out["rain_30d_usual_mm"])

    def test_spray_check_says_why(self):
        b = W._now_block({"time": "2026-12-09T05:30:00Z", "now": {"t": 34, "humidity": 96, "wind_ms": 4, "symbol": "rain"},
                          "hours": [{"rain_mm": 1, "t": 30}]}, NOW)
        self.assertFalse(b["spray_ok"])
        self.assertEqual(b["spray_reasons"], ["too windy", "raining", "too hot", "leaves likely wet"])


class SunlightTest(unittest.TestCase):
    """Evaporation from sunlight (FAO-56 Penman-Monteith) where NASA's satellite sunlight is known, else Hargreaves."""

    def test_penman_monteith_matches_fao_example_18(self):
        # FAO-56 Example 18: Brussels (50°48'N, 100 m), 6 July. Tmax 21.5, Tmin 12.3, actual vapour pressure 1.409 kPa
        # (here as mean humidity 70.55%), wind at 2 m 2.078 m/s, sunlight 22.07 MJ/m². FAO gives 3.9 mm a day.
        d = {"day": "2026-07-06", "t_max": 21.5, "t_min": 12.3, "humidity": 70.55, "u2": 2.078, "sun_mj": 22.07,
             "elev_m": 100, "hours": 24}
        self.assertAlmostEqual(W.et0(d, 50.8), 3.9, delta=0.05)
        # without humidity the dew point is the night's low; without wind, FAO's 2 m/s
        self.assertIsNotNone(W.et0({k: v for k, v in d.items() if k not in ("humidity", "u2")}, 50.8))

    def test_without_sunlight_it_is_hargreaves(self):
        d = {"day": "2026-07-06", "t_max": 21.5, "t_min": 12.3, "humidity": 70.55, "hours": 24}
        want = round(0.0023 * W._ra_mm(50.8, 187) * (16.9 + 17.8) * (21.5 - 12.3) ** 0.5, 2)
        self.assertEqual(W.et0(d, 50.8), want)
        self.assertIsNone(W.et0(dict(d, hours=12), 50.8))               # not a whole day

    def test_with_sun_keeps_the_farm_s_own_values(self):
        sun = {"2026-07-06": {"sun_mj": 20.0, "u2": 2.5, "humidity": 60.0, "elev_m": 600.0}}
        row = {"day": "2026-07-06", "t_max": 25, "t_min": 18, "humidity": 85, "wind_ms": 0.6, "hours": 24}
        self.assertEqual(W.with_sun(row, sun), dict(row, sun_mj=20.0, u2=2.5, elev_m=600.0))
        self.assertEqual(W.with_sun(dict(row, humidity=None), sun)["humidity"], 60.0)   # NASA's fills a gap
        other = dict(row, day="2026-07-07")
        self.assertIs(W.with_sun(other, sun), other)                    # no sunlight that day: as it was
        self.assertEqual([W.sky_word(x) for x in (0.9, 0.8, 0.7, 0.55, 0.5, None)], ["sunny", "sunny", "partly", "partly", "cloudy", None])

    def test_the_card_uses_sunlight_where_it_has_come_in(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        src = os.path.join(tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        farm = os.path.join(tmp.name, "farm.gpkg")
        import_gpkg(src, farm, "Test farm")
        con = sqlite3.connect(farm)
        self.addCleanup(con.close)
        upgrade(con)

        def web(url):
            if "api.met.no" in url:
                return met(url)
            out = power(url)
            if "climatology" not in url:
                days = out["properties"]["parameter"]["T2M"]
                out["properties"]["parameter"]["ALLSKY_SFC_SW_DWN"] = {k: (-999.0 if k > "20261204" else 18.0) for k in days}
                out["geometry"] = {"type": "Point", "coordinates": [76.0, 12.0, 750.0]}
            return out
        out = W.farm_weather(con, web, NOW)
        self.assertEqual(out["water_7d"]["sun_days"], 3)                # 2-4 Dec; the last four days aren't in yet
        self.assertEqual(out["water_30d"]["sun_days"], 26)               # 9 Nov to 4 Dec
        self.assertIn("Penman-Monteith", out["et0_how"])
        self.assertEqual(json.loads(con.execute("SELECT value FROM farm_meta WHERE key='wx_area'").fetchone()[0])["elev_m"], 750.0)
        con.execute("INSERT INTO farm_meta VALUES ('wx_et0', 'temperature')")
        old = W.farm_weather(con, web, NOW)
        self.assertEqual(old["water_30d"]["sun_days"], 0)
        self.assertNotEqual(old["water_30d"]["et0_mm"], out["water_30d"]["et0_mm"])
        self.assertEqual(old["water_30d"]["et0_mm"], out["water_30d"]["et0_temp_mm"])     # both shown side by side
        self.assertEqual(old["et0_how"], "Hargreaves, from temperature alone")


if __name__ == "__main__":
    unittest.main()


class StationNowTest(unittest.TestCase):
    def test_station_reading_beats_the_forecast(self):
        import datetime as dt
        import sqlite3
        from farmstories import station as S
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE farm_meta (key TEXT PRIMARY KEY, value TEXT)")
        con.execute(S.TABLE)
        now = dt.datetime(2026, 12, 9, 7, 0, tzinfo=dt.timezone.utc)
        t = int(now.timestamp()) - 300
        con.execute("INSERT INTO station_archive (at, interval_min, t_c, rh, rain_mm, wind_ms) VALUES (?, 5, 23.4, 51, 0, 1.1)", (t,))
        out = {"now": {"t_c": 24, "wind_ms": 4.7, "spray_ok": False, "spray_reasons": ["too windy"], "hours": []}}
        W._station_now(con, out, now)
        self.assertEqual((out["now"]["t_c"], out["now"]["spray_ok"], out["now"]["measured"]), (23.4, True, True))
        old = {"now": {"t_c": 24}}
        W._station_now(con, old, now + dt.timedelta(hours=2))   # an old reading changes nothing
        self.assertEqual(old["now"]["t_c"], 24)
