import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest
from urllib.parse import quote, urlsplit

from farmstories import schema, series, station

NOW = "2026-12-13T00:00:00Z"
TODAY = dt.date(2026, 12, 13)
IST = 330 * 60   # the farm's clock: India, +05:30


def at(local: str) -> int:
    """A farm-clock time as epoch seconds."""
    return int(dt.datetime.fromisoformat(local).replace(tzinfo=dt.timezone.utc).timestamp()) - IST


class Farm(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        os.environ["FARMSTORIES_KEYDIR"] = d
        self.con = sqlite3.connect(os.path.join(d, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test Farm", "d", NOW)
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('timezone', 'Asia/Kolkata')")
        self.con.execute(station.TABLE)
        self.n = 0

    def tearDown(self):
        self.con.close()

    def rain(self, local: str, mm: float, t: float = 25.0) -> None:
        self.con.execute("INSERT INTO station_archive (at, interval_min, t_c, rain_mm) VALUES (?,?,?,?)",
                         (at(local), 5, t, mm))

    def spend(self, day: str, amount: float, category: str, kind: str = "expense", **attrs) -> None:
        self.n += 1
        self.con.execute("INSERT INTO expenses (day, kind, amount, currency, category, what, attrs, uid, created_at, "
                         "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (day, kind, amount, "INR", category, category, json.dumps(attrs), "x%d" % self.n, NOW, NOW))

    def q(self, **spec):
        series.prepare(self.con, [w["key"] for w in spec["series"]])
        return series.query(self.con, spec, today=TODAY)


class StationTest(Farm):
    def test_reading_at_midnight_closes_the_day_before(self):
        self.rain("2026-12-01T10:00", 2.0)
        self.rain("2026-12-02T00:00", 3.0)    # the five minutes before midnight on the 1st
        self.rain("2026-12-02T00:05", 4.0)
        r = self.q(series=[{"key": "station.rain"}], **{"from": "2026-12-01", "to": "2026-12-02", "step": "day"})
        self.assertEqual(r["series"][0]["points"], [["2026-12-01", 5.0], ["2026-12-02", 4.0]])
        self.assertEqual(r["series"][0]["total"], 9.0)

    def test_summary_agrees_with_the_readings(self):
        for day in range(1, 11):
            for h in range(0, 24, 3):
                self.rain("2026-11-%02dT%02d:30" % (day, h), 0.5 * (h % 4), t=20 + h)
        spec = {"series": [{"key": "station.rain"}, {"key": "station.temp", "how": "max"},
                           {"key": "station.temp", "how": "avg"}], "from": "2026-11-01", "to": "2026-11-10"}
        by_day = self.q(step="day", **spec)          # from the day summary
        by_hour = self.q(step="hour", **spec)        # from the readings themselves
        for a, b in zip(by_day["series"], by_hour["series"]):
            self.assertAlmostEqual(a["total"], b["total"], places=2, msg=a["key"] + " " + a["how"])
        self.assertTrue(self.con.execute("SELECT count(*) FROM series_days WHERE key='station.rain'").fetchone()[0] >= 10)

    def test_summary_keeps_up(self):
        self.rain("2026-12-01T10:00", 1.0)
        spec = {"series": [{"key": "station.rain"}], "from": "2026-11-01", "to": "2026-12-05", "step": "all"}
        self.assertEqual(self.q(**spec)["series"][0]["total"], 1.0)
        self.rain("2026-12-01T11:00", 2.0)            # later the same day
        self.rain("2026-12-03T11:00", 4.0)            # a new day
        self.assertEqual(self.q(**spec)["series"][0]["total"], 7.0)
        self.rain("2026-11-05T11:00", 8.0)            # an old reading brought in later: summed again from the start
        self.assertEqual(self.q(**spec)["series"][0]["total"], 15.0)

    def test_month_steps_and_all(self):
        self.rain("2026-01-15T10:00", 10.0)
        self.rain("2026-03-15T10:00", 30.0)
        r = self.q(series=[{"key": "station.rain"}], period="this_year", step="month")
        pts = dict(r["series"][0]["points"])
        self.assertEqual(len(pts), 12)
        self.assertEqual((pts["2026-01-01"], pts["2026-02-01"], pts["2026-03-01"]), (10.0, None, 30.0))
        r = self.q(series=[{"key": "station.rain"}], period="all")
        self.assertEqual(r["from"], "2026-01-15")    # "all" starts where the data does


class RecordsTest(Farm):
    def test_spending_by_category_with_noughts(self):
        self.spend("2026-10-02", 500, "Labour")
        self.spend("2026-10-20", 300, "Seeds and plants")
        self.spend("2026-12-01", 700, "Labour")
        self.spend("2026-12-02", 9999, "Coffee", kind="sale")
        r = self.q(series=[{"key": "money.spent"}, {"key": "money.spent", "filters": {"category": "Labour"}},
                           {"key": "money.earned"}], **{"from": "2026-10-01", "to": "2026-12-31", "step": "month"})
        spent, labour, earned = r["series"]
        self.assertEqual(spent["points"], [["2026-10-01", 800.0], ["2026-11-01", 0.0], ["2026-12-01", 700.0]])
        self.assertEqual(labour["total"], 1200.0)
        self.assertEqual(labour["filters"], {"category": "Labour"})
        self.assertEqual(earned["total"], 9999.0)
        self.assertTrue(spent["money"])

    def test_a_filter_the_series_doesnt_have_is_ignored(self):
        self.spend("2026-12-01", 100, "Labour")
        r = self.q(series=[{"key": "money.spent", "filters": {"zone": "z", "category": ""}}], period="this_month")
        self.assertEqual((r["series"][0]["total"], r["series"][0]["filters"]), (100.0, {}))

    def test_bird_kinds_counted_once_a_step(self):
        for day, bid in (("2026-12-07", "a"), ("2026-12-08", "a"), ("2026-12-08", "b"), ("2026-12-09", "c")):
            self.con.execute("INSERT INTO sound_hours (day, bid, hours, calls) VALUES (?,?,?,?)", (day, bid, "[]", 3))
        r = self.q(series=[{"key": "birds.kinds"}, {"key": "birds.calls"}],
                   **{"from": "2026-12-07", "to": "2026-12-13", "step": "week"})
        kinds, calls = r["series"]
        self.assertEqual(kinds["points"], [["2026-12-07", 3.0]])
        self.assertEqual(calls["total"], 12.0)

    def test_deleted_rows_dont_count(self):
        self.spend("2026-12-01", 100, "Labour")
        self.con.execute("UPDATE expenses SET deleted_at=?", (NOW,))
        self.assertIsNone(self.q(series=[{"key": "money.spent"}], period="this_month")["series"][0]["total"])


class HoursTest(Farm):
    def test_solar_and_sensors_by_the_hour(self):
        from farmstories import solar
        solar._table(self.con)
        self.con.execute("CREATE TABLE sensor_readings (spot TEXT NOT NULL, entity TEXT NOT NULL, at TEXT NOT NULL, value REAL, unit TEXT)")
        self.con.execute("INSERT INTO solar_readings (inverter, at, pv_w) VALUES ('i', '2026-12-12T10:05:00', 500)")
        self.con.execute("INSERT INTO sensor_readings VALUES ('s', 'sensor.tank', '2026-12-12T04:35:00Z', 45, '%')")   # 10:05 in India
        for key, v in (("solar.pv_w", 500), ("sensor:s:sensor.tank", 45)):
            d = self.q(series=[{"key": key}], **{"from": "2026-12-12", "to": "2026-12-12"}, step="hour")
            self.assertEqual([p for p in d["series"][0]["points"] if p[1] is not None], [["2026-12-12T10:00", v]], key)


class PeriodsAndErrorsTest(Farm):
    def test_periods(self):
        r = lambda p: series.period_range(self.con, p, TODAY)  # noqa: E731
        self.assertEqual(r("12m"), (dt.date(2026, 1, 1), TODAY))
        self.assertEqual(r("last_month"), (dt.date(2026, 11, 1), dt.date(2026, 11, 30)))
        self.assertEqual(r("7d"), (dt.date(2026, 12, 7), TODAY))
        self.assertEqual(r("5y"), (dt.date(2021, 12, 14), TODAY))
        self.assertEqual(r("last_year"), (dt.date(2025, 1, 1), dt.date(2025, 12, 31)))
        with self.assertRaises(ValueError):
            r("forever")

    def test_years_back_from_the_29th_of_february(self):
        self.assertEqual(series.period_range(self.con, "5y", dt.date(2028, 2, 29)), (dt.date(2023, 3, 1), dt.date(2028, 2, 29)))

    def test_auto_steps(self):
        self.assertEqual(series.auto_step(TODAY, TODAY), "hour")
        self.assertEqual(series.auto_step(dt.date(2026, 11, 14), TODAY), "day")
        self.assertEqual(series.auto_step(dt.date(2026, 1, 1), TODAY), "month")
        self.assertEqual(series.auto_step(dt.date(2016, 1, 1), TODAY), "year")

    def test_refusals(self):
        for spec, words in (({"series": [{"key": "nope"}]}, "no series"),
                            ({"series": [{"key": "birds.kinds", "how": "sum"}]}, "can't be combined"),
                            ({"series": [{"key": "station.rain"}] * 13}, "at most 12"),
                            ({"series": [{"key": "station.rain"}], "period": "all", "step": "hour",
                              "from": "2000-01-01", "to": "2026-12-13"}, "too many steps"),
                            ({"series": []}, "say which")):
            with self.assertRaises(ValueError) as e:
                series.query(self.con, spec, today=TODAY)
            self.assertIn(words, str(e.exception))

    def test_listing_names_the_farms_own_things(self):
        self.spend("2026-12-01", 100, "Labour")
        self.con.execute("INSERT INTO areas (uid, name, layer, attrs, created_at, updated_at) VALUES "
                         "('z1', 'Zone A', 'irrigation_zone', '{}', ?, ?)", (NOW, NOW))
        L = series.listing(self.con)
        keys = {s["key"] for s in L["series"]}
        self.assertTrue({"station.rain", "money.spent", "harvest.kg", "water.litres", "birds.kinds"} <= keys)
        self.assertIn({"value": "Labour", "label": "Labour"}, L["choices"]["category"])
        self.assertIn({"value": "z1", "label": "Zone A"}, L["choices"]["zone"])


class RouteTest(Farm):
    def test_routes(self):
        self.rain("2026-12-12T10:00", 2.0)
        con = self.con

        class Sync:
            def read(self, fn, *a):
                return fn(con, *a)

            def quiet_write(self, fn):
                return fn()

        class H:
            def _send(self, code, body):
                self.sent = (code, body)

        h = H()
        self.assertFalse(series.handle_get(Sync(), h, urlsplit("/controls")))
        self.assertTrue(series.handle_get(Sync(), h, urlsplit("/series")))
        self.assertEqual(h.sent[0], 200)
        q = quote(json.dumps({"series": [{"key": "station.rain"}], "from": "2026-12-12", "to": "2026-12-12",
                              "step": "day"}))
        series.handle_get(Sync(), h, urlsplit("/series/data?q=" + q))
        self.assertEqual(h.sent, (200, h.sent[1]))
        self.assertEqual(h.sent[1]["series"][0]["points"], [["2026-12-12", 2.0]])
        series.handle_get(Sync(), h, urlsplit("/series/data?q=nope"))
        self.assertEqual(h.sent[0], 400)


if __name__ == "__main__":
    unittest.main()


class NasaUnknownTest(unittest.TestCase):
    def test_no_nasa_record_is_not_a_nought(self):
        import sqlite3 as _sq
        from farmstories import series as S
        con = _sq.connect(":memory:")
        con.execute("CREATE TABLE farm_meta (key TEXT PRIMARY KEY, value TEXT)")
        d = S.query(con, {"series": [{"key": "nasa.rain"}], "from": "2026-01-01", "to": "2026-03-31", "step": "month"})
        self.assertEqual([p[1] for p in d["series"][0]["points"]], [None, None, None])
        self.assertIsNone(d["series"][0]["total"])
