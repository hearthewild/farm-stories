"""iNaturalist, Hear The Wild (microphones and weather station) and the period summary.

The web is replaced by fixed answers, so these run offline.
"""
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import sightings as S
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.test_import import build_source


class FakeWeb:
    def __init__(self, answers):
        self.answers = answers
        self.asked = []

    def __call__(self, url):
        self.asked.append(url)
        for key, val in self.answers.items():
            if key in url:
                return val(url) if callable(val) else val
        raise OSError("not found: " + url)


def obs(i, lon, lat, name="Common Crow", **kw):
    o = {"id": i, "uri": "https://www.inaturalist.org/observations/%d" % i, "quality_grade": "research",
         "time_observed_at": "2026-11-0%dT06:00:00+05:30" % (i % 9 + 1), "geojson": {"coordinates": [lon, lat]},
         "taxon": {"name": "Corvus " + name, "preferred_common_name": name, "iconic_taxon_name": "Aves"},
         "photos": [{"url": "https://x/photos/%d/square.jpg" % i, "attribution": "(c) someone, CC BY",
                     "license_code": "cc-by"}]}
    o.update(kw)
    return o


class SightingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, farm, "Test farm")
        self.con = sqlite3.connect(farm)
        upgrade(self.con)
        self.centre = S.farm_centre(self.con)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def test_inaturalist_keeps_only_safe_sightings_on_the_farm(self):
        lon, lat = self.centre
        S.save_settings(self.con, {"inat_user": "farmer_1",
                                   "inat_project": "https://www.inaturalist.org/projects/around-the-farm"})
        page = [obs(1, lon, lat), obs(2, lon + 0.0005, lat, "Common Myna"),
                obs(3, lon + 0.05, lat, "Far Bird"),                                   # 5 km away
                obs(4, lon, lat, "Hidden Place", obscured=True),
                obs(5, lon, lat, "Rare Bird", taxon={"name": "Rara avis", "conservation_status": {"status": "EN"}})]
        web = FakeWeb({
            "/projects/": {"results": [{"title": "Around the farm"}]},
            "observers": {"results": [{"user": {"login": "farmer_1"}, "observation_count": 4, "species_count": 3}]},
            "histogram": {"results": {"year": {"2025-01-01": 1, "2026-01-01": 4}}},
            "iconic_taxa": {"results": [{"taxon": {"name": "Aves"}, "count": 3}]},
            "per_page=0&quality_grade": {"total_results": 3}, "per_page=0": {"total_results": 4},
            "species_counts": {"results": [
            {"count": 3, "taxon": {"name": "Apis cerana", "preferred_common_name": "Asian Honey Bee",
                                   "iconic_taxon_name": "Insecta", "default_photo": {"medium_url": "https://x/m.jpg"}}},
            {"count": 1, "taxon": {"name": "Rara avis", "threatened": True}}]},
            "user_login=farmer_1&per_page=200&order=asc&order_by=id&id_above=0": {"results": page},
            "project_id=around-the-farm&per_page=200&order=asc&order_by=id&id_above=0": {"results": page},
            "id_above=5": {"results": []}})
        rep = S.inat_sync(self.con, web)
        # The owner's pass keeps 2 on the farm and drops the far one; the project pass keeps the far one as "around".
        self.assertEqual((rep["added"], rep["updated"], rep["too_far"], rep["around"], rep["neighbours"]),
                         (3, 2, 1, 1, 1))
        again = S.inat_sync(self.con, web)
        self.assertEqual(again["added"], 0)  # no duplicates
        got = S.sightings(self.con)
        self.assertEqual(sorted(x["what"] for x in got["sightings"]), ["Common Crow", "Common Myna"])
        self.assertTrue(all(x["source"] == "inaturalist" and x["how"] == "seen" for x in got["sightings"]))
        self.assertIn("/medium.", got["sightings"][0]["photo"])
        self.assertEqual(got["neighbours"]["species"][0]["what"], "Asian Honey Bee")
        self.assertEqual(got["neighbours"]["threatened_left_out"], 1)
        self.assertNotIn("Rara", json.dumps(got))
        # Around the farm is kept apart: never in the farm's own sightings, never with a place.
        self.assertNotIn("Far Bird", json.dumps(got))
        self.assertEqual(S.sightings(self.con, around=True)["sightings"][0]["where"] in ("farm", "around"), True)
        self.assertIsNone(self.con.execute("SELECT geom FROM events WHERE uid='inat-3'").fetchone()[0])
        st = S.inat_stats(self.con)
        y = {r["year"]: r for r in st["years"]}["2026"]
        self.assertEqual((y["farm"]["kinds"], y["farm"]["research_grade"], y["around"]["observations"]), (2, 2, 1))
        self.assertEqual(y["farm"]["observers"], {})  # the test pages carry no observer
        self.assertEqual((st["project"]["observations"], st["project"]["research_grade"], st["project"]["title"]),
                         (4, 3, "Around the farm"))
        self.assertNotIn("Rara", json.dumps(st))

        # The feed: newest first, each with its link, and links to the owner's pages and the project.
        f = S.inat_feed(self.con)
        self.assertEqual(len(f["items"]), 3)
        self.assertTrue(all(x["url"].startswith("https://www.inaturalist.org/observations/") for x in f["items"]))
        self.assertEqual([l["url"] for l in f["links"]], ["https://www.inaturalist.org/people/farmer_1",
                                                         "https://www.inaturalist.org/observations/farmer_1",
                                                         "https://www.inaturalist.org/projects/around-the-farm"])
        self.assertNotIn("Rara", json.dumps(f))
        # The automatic check: a full one when none has run for a day, else quick, asking only for what changed.
        self.assertEqual(S.inat_due(self.con), "quick")
        web.asked.clear()
        web.answers["updated_since="] = {"results": [obs(6, lon, lat, "Purple Sunbird")]}
        quick = S.inat_sync(self.con, web, quick=True)
        self.assertEqual(quick["added"], 1)
        self.assertTrue(all("updated_since=" in u for u in web.asked if "/observations?" in u))
        self.assertFalse([u for u in web.asked if "histogram" in u or "species_counts" in u])   # no totals when quick
        self.assertEqual(S.inat_feed(self.con, 1)["items"][0]["what"] in ("Purple Sunbird", "Common Crow", "Common Myna", "Far Bird"), True)
        self.con.execute("UPDATE farm_meta SET value='2020-01-01T00:00:00Z' WHERE key='inat_full_synced'")
        self.assertEqual(S.inat_due(self.con), "full")

    def test_hear_the_wild_brings_sounds_not_weather(self):
        S.save_settings(self.con, {"htw_link": "https://hearthewild.org/p/AbCdEf123456"})
        summary = {"species": [
            {"birdnet_id": "BN1", "common_name": "Asian Koel", "scientific_name": "Eudynamys scolopaceus",
             "group": "bird", "events": 40, "first_ts": 1796700000, "max_confidence": 0.92, "traits": {"status": "LC"}},
            {"birdnet_id": "BN2", "common_name": "Secret Owl", "scientific_name": "Otus x", "events": 2,
             "traits": {"status": "VU"}},
            {"birdnet_id": "BN3", "common_name": "Chicken", "scientific_name": "Gallus", "events": 9,
             "traits": {"domestic": True}}]}
        web = FakeWeb({
            "/days": {"days": ["2026-12-09", "2026-12-08"]},
            "/summary?day=": summary,
            "weather/day?day=2026-12-09": {"t_min": 19.2, "t_max": 31.0, "rain_mm": 4.2, "humidity": 80,
                                           "hours_logged": 23.5, "source": "Real Name Farm's weather station"},
            "weather/day?day=2026-12-08": {"t_min": 18.0, "t_max": 30.0, "rain_mm": 0},  # no station: estimate
        })
        rep = S.htw_sync(self.con, web)
        self.assertEqual((rep["days"], rep["added"], rep["threatened"]), (2, 2, 2))
        self.assertTrue(all("/api/public/AbCdEf123456/" in u for u in web.asked))
        heard = S.sightings(self.con)["sightings"]
        self.assertEqual({(x["what"], x["how"], x["source"]) for x in heard},
                         {("Asian Koel", "heard", "hearthewild")})
        self.assertNotIn("Secret Owl", json.dumps(heard))
        wx = S.weather(self.con)
        self.assertEqual(wx, [])                                   # weather comes from the farm's own station now
        self.assertFalse(any("weather" in u for u in web.asked))
        self.assertEqual(S.htw_sync(self.con, web)["added"], 0)
        self.assertNotIn("Real Name", json.dumps(wx) + json.dumps(S.period(self.con, "", "9999")))

        # The farm's own station (station.py) gives the period its weather.
        self.con.execute("INSERT INTO events (uid, at, kind, subject_type, origin, attrs, created_at, updated_at, device_uid) "
                         "VALUES ('wx-2026-12-09', '2026-12-09T00:00:00+05:30', 'weather', 'farm', 'station', ?, 'x', 'x', 'station')",
                         (json.dumps({"how": "measured", "rain_mm": 4.2, "hours_logged": 23.5}),))
        p = S.period(self.con, "2026-12-01", "2026-12-31")
        self.assertEqual(p["species"][0]["what"], "Asian Koel")
        self.assertEqual(p["species"][0]["detections"], 80)
        self.assertEqual((p["weather"]["rain_mm"], p["weather"]["rain_days"], p["weather"]["measured_days"]),
                         (4.2, 1, 1))
        self.assertEqual(p["heard_days"], 2)

    def test_links_are_checked(self):
        for bad in ("http://hearthewild.org/p/AbCdEf123456", "https://hearthewild.org/about"):
            with self.assertRaises(ValueError):
                S.save_settings(self.con, {"htw_link": bad})
        with self.assertRaises(ValueError):
            S.save_settings(self.con, {"inat_user": "not a name; drop"})
        with self.assertRaises(ValueError):
            S.inat_sync(self.con, FakeWeb({}))  # no user yet


if __name__ == "__main__":
    unittest.main()


class KindTest(unittest.TestCase):
    def setUp(self):
        from farmstories import schema
        self.dir = tempfile.mkdtemp()
        self.con = sqlite3.connect(os.path.join(self.dir, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test farm", "test-device", "2026-12-09T00:00:00Z")
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('htw_link', 'https://hearthewild.org/share/abcDEF123')")
        hours = [0] * 24
        hours[8] = 40
        self.con.execute("INSERT INTO sound_hours VALUES (?,?,?,?,?,?,?,?,?)", ("2026-11-01", "Psilopogon haemacephalus",
                         "Psilopogon haemacephalus", "Coppersmith Barbet", "Aves", json.dumps(hours), 40, 0.9, "hearthewild"))
        self.con.execute("INSERT INTO events (uid, kind, subject_type, origin, at, notes, attrs, created_at, updated_at) "
                         "VALUES (?,?,'farm','sensor',?,?,?,?,?)",
                         ("htw-2026-11-01-BN08311", "observation", "2026-11-01T02:00:00Z", "Coppersmith Barbet",
                          json.dumps({"source": "hearthewild", "how": "heard", "what": "Coppersmith Barbet",
                                      "scientific": "Psilopogon haemacephalus", "group": "Aves", "day": "2026-11-01"}),
                          "2026-11-01T02:00:00Z", "2026-11-01T02:00:00Z"))

    def test_kind_page_and_links(self):
        k = S.kind(self.con, "coppersmith barbet")
        self.assertEqual((k["calls"], k["peak_hour"], k["days_heard"], k["first"]), (40, 8, 1, "2026-11-01"))
        self.assertEqual(k["links"][0]["url"], "https://hearthewild.org/share/abcDEF123/bird/BN08311")
        self.assertTrue(k["links"][1]["url"].startswith("https://www.inaturalist.org/"))
        self.assertIsNone(S.kind(self.con, "Dodo"))

