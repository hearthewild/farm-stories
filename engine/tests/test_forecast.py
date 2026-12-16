"""Forecasts and the advice drawn from them. No internet: a stand-in web."""
import datetime as dt
import os
import sqlite3
import tempfile
import unittest

from farmstories import forecast as F
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.test_import import build_source

NOW = dt.datetime(2026, 12, 9, 0, 30, tzinfo=dt.timezone.utc)      # 6 am IST
TODAY = dt.date(2026, 12, 9)


def open_meteo(rain_day=None, mm=0.0, gust=10.0, t=26.0):
    """Nine days, hourly, in IST like Open-Meteo's answer with timezone=auto."""
    times, rain, prob = [], [], []
    start = dt.datetime(2026, 12, 9, 0, 0)
    for i in range(9 * 24):
        x = start + dt.timedelta(hours=i)
        times.append(x.strftime("%Y-%m-%dT%H:%M"))
        r = mm / 24 if rain_day is not None and x.date() == TODAY + dt.timedelta(days=rain_day) else 0.0
        rain.append(r)
        prob.append(80 if r else 5)
    n = len(times)
    return {"utc_offset_seconds": 19800, "hourly": {
        "time": times, "temperature_2m": [t] * n, "relative_humidity_2m": [60] * n, "wind_speed_10m": [6.0] * n,
        "wind_gusts_10m": [gust] * n, "wind_direction_10m": [90] * n, "precipitation": rain, "precipitation_probability": prob,
        "weather_code": [61 if r else 1 for r in rain], "is_day": [1] * n}}


class Web:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def __call__(self, url):
        self.asked.append(url)
        return self.answer


class Farm(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, farm, "Test farm")
        self.con = sqlite3.connect(farm)
        upgrade(self.con)
        F.save_settings(self.con, {"provider": "open-meteo"})

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()


class ForecastTest(Farm):
    def test_days_and_cache(self):
        web = Web(open_meteo(rain_day=2, mm=24))
        fc = F.forecast(self.con, web, NOW)
        self.assertEqual(fc["provider"], "open-meteo")
        self.assertEqual(len(fc["days"]), 9)
        wet = [d for d in fc["days"] if d["rain_mm"] >= 5]
        self.assertEqual(wet[0]["date"], "2026-12-11")
        self.assertAlmostEqual(wet[0]["rain_mm"], 24, delta=0.5)
        F.forecast(self.con, web, NOW + dt.timedelta(minutes=10))
        self.assertEqual(len(web.asked), 1)                                # kept for half an hour
        F.forecast(self.con, web, NOW + dt.timedelta(minutes=40))
        self.assertEqual(len(web.asked), 2)

    def test_advice_rain_heavy_dry_wind(self):
        tones = lambda a: [x["tone"] for x in a]  # noqa: E731
        rain = F.advice(self.con, F.forecast(self.con, Web(open_meteo(rain_day=1, mm=60)), NOW), TODAY)
        self.assertEqual(tones(rain)[:2], ["rain", "rain"])
        self.assertIn("Heavy rain", rain[0]["what"])
        self.assertTrue(any("Hold any spraying" in x["do"] for x in rain))
        F.save_settings(self.con, {"provider": "open-meteo"})              # clears the kept forecast
        dry = F.advice(self.con, F.forecast(self.con, Web(open_meteo(gust=55, t=37)), NOW), TODAY)
        self.assertIn("dry", tones(dry))
        self.assertIn("heat", tones(dry))
        self.assertIn("wind", tones(dry))

    def test_own_forecaster_settings(self):
        with self.assertRaises(ValueError):
            F.save_settings(self.con, {"provider": "custom"})               # needs an address
        with self.assertRaises(ValueError):
            F.save_settings(self.con, {"provider": "custom", "url": "http://plain.example/{lat}/{lon}"})
        s = F.save_settings(self.con, {"provider": "custom", "url": "https://wx.example/api?lat={lat}&lon={lon}&k={key}",
                                       "key": "secret123", "name": "My forecaster", "format": "open-meteo"})
        self.assertNotIn("secret123", str(s))                               # the key never comes back
        web = Web(open_meteo())
        fc = F.forecast(self.con, web, NOW)
        self.assertIn("k=secret123", web.asked[0])
        self.assertNotIn("{lat}", web.asked[0])
        self.assertEqual(fc["name"], "My forecaster")
        F.save_settings(self.con, {"provider": "custom", "key": ""})        # blank keeps it
        F.forecast(self.con, web, NOW)
        self.assertIn("k=secret123", web.asked[-1])
        F.save_settings(self.con, {"provider": "custom", "key": "-"})       # "-" removes it
        F.forecast(self.con, web, NOW)
        self.assertNotIn("secret123", web.asked[-1])


class BoardTest(Farm):
    """The weather page: an old forecast, a station that only uploads, the reading at midnight."""

    def board(self, web, now):
        from unittest import mock
        from farmstories import history
        with mock.patch.object(F, "_place", return_value={"lat": 12.0, "lon": 76.0}), \
                mock.patch.object(history, "ensure"), mock.patch("farmstories.weather.area", return_value=None):
            return F.board(self.con, web, now)

    def test_an_old_forecast_drops_what_has_passed(self):
        self.board(Web(open_meteo(rain_day=0, mm=48)), NOW)

        def gone(url):
            raise OSError("no internet")
        later = NOW + dt.timedelta(hours=30)
        b = self.board(gone, later)
        self.assertTrue(b["errors"])
        self.assertEqual(b["hours"][0]["time"], "2026-12-10T05:30:00Z")      # kept 48 hours: 18 are still to come
        self.assertEqual((len(b["hours"]), b["rain_next_24h_mm"]), (18, 0))
        self.assertEqual(b["forecast"]["days"][0]["date"], "2026-12-10")
        b = self.board(gone, NOW + dt.timedelta(days=5))
        self.assertEqual((b["hours"], b["now"]), ([], None))

    def test_a_station_that_uploads_is_the_weather_now(self):
        from farmstories import station
        station.make_upload_key(self.con)
        station.upload(self.con, {"records": [{"dateTime": int(NOW.timestamp()) - 300, "usUnits": 17, "interval": 5, "outTemp": 21.5}]},
                       now=NOW.timestamp())
        b = self.board(Web(open_meteo()), NOW)
        self.assertEqual((b["now"]["provider"], b["now"]["t"]), ("station", 21.5))

    def test_the_midnight_reading_is_yesterdays_rain(self):
        from farmstories import station
        midnight = int(dt.datetime(2026, 12, 8, 18, 30, tzinfo=dt.timezone.utc).timestamp())       # 00:00 on the 9th, IST
        rec = lambda at, mm: {"dateTime": at, "usUnits": 17, "interval": 5, "rain": mm}  # noqa: E731
        station.upload(self.con, {"records": [rec(midnight, 12.0), rec(midnight + 3600, 2.0), rec(midnight + 3900, 1.0)]}, now=NOW.timestamp())
        r = self.board(Web(open_meteo()), NOW)["rain_today"]
        self.assertEqual((r["mm"], r["hours"][:2], r["until_hour"]), (3.0, [2.0, 1.0], 1))


if __name__ == "__main__":
    unittest.main()
