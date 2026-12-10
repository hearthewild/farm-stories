"""Harvest insights: seasons, the crop's windows in the weather, plant age, good and poor seasons, on-off cycles."""
import datetime as dt
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from farmstories import book, harvestwhy as H
from farmstories.importers.qgis_gpkg import import_gpkg
from tests.test_import import build_source


def rain_days(years, wet_from=(5, 20)):
    """Every day of the given years dry, except 10 mm a day for 10 days from `wet_from` and 3 mm every other day
    from June to November."""
    out = {}
    for y in years:
        d = dt.date(y, 1, 1)
        while d.year == y:
            r = 0.0
            start = dt.date(y, *wet_from)
            if start <= d < start + dt.timedelta(days=10):
                r = 10.0
            elif 6 <= d.month <= 11 and d.toordinal() % 2 == 0:
                r = 3.0
            out[d.isoformat()] = (r, 4.0, "station")
            d += dt.timedelta(days=1)
    return out


class HarvestWhyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, farm, "Test farm")
        self.con = sqlite3.connect(farm)
        sp = "pepperkind0001"
        self.con.execute("INSERT INTO species (uid, scientific_name, common_name, created_at, updated_at, device_uid) "
                         "VALUES (?, 'Piper nigrum', 'Black pepper', '2025-01-01', '2025-01-01', 't')", (sp,))
        self.sp = sp
        # ten vines: two old enough to bear, eight planted last year
        self.vines = []
        for i in range(10):
            uid = "vine%04d" % i
            self.con.execute("INSERT INTO plantings (uid, species_uid, label, planted_on, status, created_at, updated_at, device_uid) "
                             "VALUES (?,?,?,?,?,?,?,?)", (uid, sp, "Pepper", "2020-06-01" if i < 2 else "2025-06-01", "alive",
                                                          "2025-06-01", "2025-06-01", "t"))
            self.vines.append(uid)
        self.con.commit()
        self.p1 = mock.patch("farmstories.history.daily", lambda con, online=None: rain_days([2024, 2025, 2026]))
        self.p2 = mock.patch("farmstories.weather.station_rows", lambda con: [])
        self.p3 = mock.patch.object(H, "wild_window", lambda con, a, b: {"listening_days": 0, "nectar": {"kinds": 0, "per_day": None},
                                                                          "insects": {"kinds": 0, "per_day": None}})
        for p in (self.p1, self.p2, self.p3):
            p.start()

    def tearDown(self):
        for p in (self.p1, self.p2, self.p3):
            p.stop()
        self.con.close()
        self.tmp.cleanup()

    def lot(self, day, kg, dry=None):
        b = {"day": day, "crop": "Pepper", "weight_kg": kg, "species_uid": self.sp, "attrs": {"plants": self.vines[:2]}}
        if dry:
            b["dry_kg"] = dry
        book.add(self.con, "harvest_lots", b)

    def test_seasons_cross_the_new_year(self):
        _, prof = H.profile("Pepper")
        self.assertEqual(H.season_year("2027-01-20", prof), 2026)
        self.assertEqual(H.season_year("2026-12-02", prof), 2026)
        self.assertEqual(H.season_year("2026-10-15", prof), 2026)       # two months early: the coming season
        self.assertEqual(H.season_label(2026, prof), "2026–27")
        _, coffee = H.profile("Robusta coffee")
        self.assertEqual(coffee["name"], "Coffee")
        _, other = H.profile("okra")
        self.assertEqual(other["name"], "Okra")
        self.assertEqual(H.season_label(2026, other), "2026")

    def test_one_season_says_what_it_was_like_not_what_caused_it(self):
        self.lot("2026-12-05", 2.0, 0.7)
        self.lot("2027-01-10", 1.0)
        out = H.insights(self.con, dt.date(2027, 2, 1))
        c = out["crops"][0]
        self.assertEqual(c["crop"], "Pepper")
        s = c["seasons"][0]
        self.assertEqual((s["label"], s["kg"], s["dry_kg"], s["lots"]), ("2026–27", 3.0, 0.7, 2))
        self.assertEqual((s["plants"], s["bearing"], s["young"]), (10, 2, 8))
        self.assertEqual(s["per_plant"], 1.5)                            # 3 kg over the 2 vines of bearing age
        self.assertEqual(s["verdict"], "first")
        f = {x["key"]: x for x in c["factors"]}
        self.assertEqual(f["spikes"]["effect"], "helped")
        self.assertIn("by 26 May", f["spikes"]["value"])                 # 70 mm reached on the seventh wet day
        self.assertIn("About when it came", f["spikes"]["compare"])
        self.assertEqual(f["age"]["effect"], "cycle")
        self.assertIn("8 of the 10 pepper plants", f["age"]["value"])
        self.assertEqual(f["care"]["effect"], "unknown")
        self.assertIn("One season on record", c["sure"])
        self.assertIn("still young", c["cycle"])
        self.assertIn("the first season on record", c["headline"])

    def test_a_late_dry_start_hurts_and_good_and_poor_seasons_are_told_apart(self):
        late = rain_days([2024, 2025]) | {k: v for k, v in rain_days([2026], wet_from=(7, 20)).items()}
        with mock.patch("farmstories.history.daily", lambda con, online=None: late):
            self.lot("2025-01-10", 4.0)                                  # 2024-25
            self.lot("2026-01-10", 4.2)                                  # 2025-26
            self.lot("2027-01-10", 1.0)                                  # 2026-27, after a late start
            out = H.insights(self.con, dt.date(2027, 2, 1))
        c = out["crops"][0]
        self.assertEqual([s["label"] for s in c["seasons"]], ["2024–25", "2025–26", "2026–27"])
        last = c["seasons"][-1]
        self.assertEqual(last["verdict"], "poor")
        spikes = [x for x in c["factors"] if x["key"] == "spikes"][0]
        self.assertEqual(spikes["effect"], "hurt")
        self.assertIn("never reached 70 mm", spikes["value"])
        self.assertIn("a poor season", c["headline"])
        self.assertIn("3 seasons on record", c["sure"])

    def test_up_and_down_seasons_look_like_the_crops_own_cycle(self):
        for d, kg in (("2023-01-10", 6), ("2024-01-10", 2), ("2025-01-10", 6), ("2026-01-10", 2)):
            self.lot(d, kg)
        c = H.insights(self.con, dt.date(2026, 3, 1))["crops"][0]
        self.assertIn("on-off cycle", c["cycle"])

    def test_a_dry_spell_after_the_flowering_rain_is_mixed(self):
        r = {"2026-%02d-%02d" % (m, d): 0.0 for m in (5, 6, 7) for d in range(1, 32) if not (m == 6 and d == 31)}
        for d in range(1, 11):
            r["2026-05-%02d" % d] = 10.0
        w = H.CROPS[0][1]["windows"][0]
        m = H.rain_window(r, {}, w, dt.date(2026, 5, 1), dt.date(2026, 7, 15))
        self.assertEqual(m["trigger_on"], "2026-05-07")
        self.assertGreaterEqual(m["dry_after"], 10)
        self.assertIsNone(H.rain_window({}, {}, w, dt.date(2026, 5, 1), dt.date(2026, 7, 15)))   # no records: no answer


if __name__ == "__main__":
    unittest.main()
