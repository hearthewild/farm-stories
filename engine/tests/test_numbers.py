"""The farm's numbers: one rule for each, the same on every page (counts.py, nature.wild_kinds, the one rain rule).

A small made-up farm, built here: plants in rows of several, a kind entered twice, a threatened tree, a plant deleted
as a mistake, wild records heard and seen (an unsure call, a coarse iNaturalist name, a sighting around the farm), a
shared harvest, and station days with NASA filling the gaps.
"""
import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import book, counts, farmwork, history, inspection, nature, plants, schema, sightings, story, water


def _species(con, uid, sci, common, sensitive=0, form="Climber/Vine", layer="Climber"):
    con.execute("INSERT INTO species (uid, scientific_name, common_name, growth_form, canopy_layer, sensitive, attrs, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,'{}','x','x')", (uid, sci, common, form, layer, sensitive))


def _plant(con, uid, sp, n, on, status="alive", deleted=None):
    con.execute("INSERT INTO plantings (uid, species_uid, label, count, planted_on, status, attrs, created_at, updated_at, "
                "deleted_at) VALUES (?,?,?,?,?,?,'{}','x','x',?)", (uid, sp, None, n, on, status, deleted))


def _event(con, uid, at, kind, subject_type="farm", subject=None, attrs=None, origin="manual", notes=""):
    con.execute("INSERT INTO events (uid, at, kind, subject_type, subject_uid, origin, attrs, notes, created_at, updated_at, "
                "device_uid) VALUES (?,?,?,?,?,?,?,?,'x','x','d')",
                (uid, at, kind, subject_type, subject, origin, json.dumps(attrs or {}), notes))


def _heard(con, day, sci, common, calls, best, grp="Aves", bid=None):
    con.execute("INSERT INTO sound_hours VALUES (?,?,?,?,?,?,?,?,?)",
                (day, bid or sci, sci, common, grp, json.dumps([0] * 24), calls, best, "hearthewild"))


class NumbersTest(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(os.path.join(tempfile.mkdtemp(), "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")
        c = self.con
        _species(c, "sp-a", "Piper nigrum", "Pepper")
        _species(c, "sp-b", "piper nigrum ", "Black pepper")        # the same kind entered twice
        _species(c, "sp-c", None, "Mystery vine")                    # no scientific name: its own kind
        _species(c, "sp-d", "Rarus arbor", "Rare tree", sensitive=1, form="Tree", layer="Canopy")
        _plant(c, "pl-a", "sp-a", 5, "2026-06-01")                  # a row of five
        _plant(c, "pl-b", "sp-b", 1, "2025-03-01")
        _plant(c, "pl-c", "sp-c", 1, "2026-09-01")
        _plant(c, "pl-d", "sp-d", 1, "2026-06-01")                  # threatened: counted only where asked
        _plant(c, "pl-dead", "sp-a", 2, "2024-07-01", status="dead")
        _plant(c, "pl-plan", "sp-a", 3, "2026-12-20", status="planned")
        _plant(c, "pl-gone", "sp-a", 4, "2026-06-01")               # deleted below: a plant added by mistake
        _event(c, "ev-p1", "2026-06-01", "planted", "planting", "pl-a")
        _event(c, "ev-p2", "2026-06-01", "planted", "planting", "pl-a")   # a second planting moment: not more plants
        _event(c, "ev-g1", "2026-06-01", "planted", "planting", "pl-gone")
        _event(c, "ev-g2", "2026-07-01", "died", "planting", "pl-gone")
        _event(c, "ev-m1", "2026-12-02", "mulched", "planting", "pl-a")
        _event(c, "ev-m2", "2026-12-02", "mulched", "planting", "pl-gone")
        c.commit()
        plants.delete(c, "pl-gone")

    def test_living_plants_and_kinds(self):
        self.assertEqual(counts.living_plants(self.con), 7)               # 5 + 1 + 1, never the threatened tree
        self.assertEqual(counts.living_plants(self.con, include_sensitive=True), 8)
        self.assertEqual(counts.plant_kinds(self.con), 2)                  # pepper once, the mystery vine
        self.assertEqual(counts.plant_kinds(self.con, include_sensitive=True), 3)
        now = story.facts(self.con, dt.date(2026, 12, 10))["now"]
        self.assertEqual((now["living_plants"], now["kinds"]), (7, 2))
        d = inspection.diary(self.con, 2026, dt.date(2026, 12, 10))
        self.assertEqual((d["alive"], d["kinds"]), (7, 2))

    def test_planted_in_a_year_counts_plants_not_moments(self):
        y = counts.planted_by_year(self.con)
        self.assertEqual((y[2026]["planted"], y[2026]["growing"]), (6, 6))   # 5 pepper + 1 vine; deleted, planned out
        self.assertEqual((y[2025]["planted"], y[2024]["planted"], y[2024]["growing"]), (1, 2, 0))
        years = {x["year"]: x for x in story.facts(self.con, dt.date(2026, 12, 10))["years"]}
        self.assertEqual((years[2026]["planted"], years[2024]["still_growing"]), (6, 0))
        p = sightings.period(self.con, "2026-01-01", "2027-01-01")
        self.assertEqual(sum(p["planted"].values()), 6)
        d = inspection.diary(self.con, 2026, dt.date(2026, 12, 10))
        self.assertEqual(sum(m["n"] for m in d["material"]), 6)

    def test_a_deleted_plants_moments_never_count(self):
        gone = self.con.execute("SELECT count(*) FROM events WHERE subject_uid='pl-gone' AND deleted_at IS NULL").fetchone()[0]
        self.assertEqual(gone, 0)                                           # deleting a plant takes its moments with it
        # even a moment left behind (an older file) is not counted
        self.con.execute("UPDATE events SET deleted_at=NULL WHERE uid='ev-m2'")
        p = sightings.period(self.con, "2026-12-01", "2026-12-08")
        self.assertEqual(p["work"], {"mulched": 1})
        d = inspection.diary(self.con, 2026, dt.date(2026, 12, 10))
        self.assertFalse([e for m in d["months"] for e in m["entries"] if e["kind"] == "died"])

    def test_wild_kinds_one_rule(self):
        c = self.con
        _heard(c, "2026-12-01", "Eudynamys scolopaceus", "Asian Koel", 30, 0.92)
        _heard(c, "2026-12-01", "Unsurus avis", "Unsure bird", 2, 0.4)           # a 'check' call: left out
        _heard(c, "2026-12-01", None, None, 5, 0.9, bid="xhidden1")             # threatened: counted, never named
        _event(c, "inat-1", "2026-12-01T10:00:00+05:30", "observation", origin="import",
               attrs={"what": "Asian honey bee", "scientific": "Apis cerana", "group": "Insecta", "rank": "species"})
        _event(c, "inat-2", "2026-12-01T11:00:00+05:30", "observation", origin="import",
               attrs={"what": "Beetles", "scientific": "Coleoptera", "group": "Insecta", "rank": "order"})
        _event(c, "inat-3", "2026-12-01T12:00:00+05:30", "observation", origin="import",
               attrs={"what": "Amanita", "scientific": "Amanita", "group": "Fungi", "rank": "genus"})
        _event(c, "inat-4", "2026-12-01T12:00:00+05:30", "observation", origin="import",
               attrs={"what": "Far bird", "scientific": "Longe avis", "group": "Aves", "rank": "species", "where": "around"})
        _event(c, "jr-1", "2026-12-01T03:00:00Z", "observation",
               attrs={"what": "Koel", "scientific": "Eudynamys scolopaceus", "group": "Aves", "how": "seen"})
        c.commit()
        p = sightings.period(c, "2026-12-01", "2026-12-02")
        # koel (heard and seen: one kind), the threatened one, the bee, the fungus; not the beetle order (a bee is
        # counted in its group), not the unsure call, not the bird around the farm
        self.assertEqual((p["kinds"], p["unnamed"]), (4, 1))
        self.assertEqual(sorted(s["what"] for s in p["species"]), ["Amanita", "Asian Koel", "Asian honey bee"])
        self.assertEqual(p["calls"], 37)
        y = {x["year"]: x for x in nature.by_year(c)["years"]}
        self.assertEqual(y[2026]["kinds"], 4)
        s = farmwork.sustainability(c, 2026, dt.date(2026, 12, 10))
        self.assertEqual(s["nature"]["bird_species"], 2)                    # birds on the farm only: koel, the hidden one

    def test_kinds_grow_year_by_year(self):
        # a bird too unsure to count one year counts from the year it is heard well; adding a year gives the same list as
        # starting again, and looking at the list doesn't change it
        c = self.con
        _heard(c, "2024-06-01", "Unsurus avis", "Unsure bird", 2, 0.5)
        _heard(c, "2025-06-01", "Unsurus avis", "Unsure bird", 3, 0.7)
        _heard(c, "2025-06-01", "Eudynamys scolopaceus", "Asian Koel", 30, 0.92)
        _event(c, "inat-1", "2024-06-01T10:00:00+05:30", "observation", origin="import",
               attrs={"what": "Beetles", "scientific": "Coleoptera", "group": "Insecta", "rank": "order"})
        _event(c, "inat-2", "2026-06-01T10:00:00+05:30", "observation", origin="import",
               attrs={"what": "Asian honey bee", "scientific": "Apis cerana", "group": "Insecta", "rank": "species"})
        c.commit()
        recs, grown = nature.wild_records(c), {}
        for y in ("2024", "2025", "2026"):
            nature.add_kinds(grown, [r for r in recs if r["day"][:4] == y])
            whole = nature.wild_kinds([r for r in recs if r["day"][:4] <= y])
            self.assertEqual(nature.shown_kinds(grown), whole)
            self.assertEqual(nature.shown_kinds(grown), whole)
        self.assertEqual([(x["year"], x["so_far"], x["new"]) for x in nature.by_year(c)["years"]],
                         [(2024, 1, 1), (2025, 3, 2), (2026, 3, 1)])     # the beetle order gives way to the bee

    def test_a_heard_kinds_picture_is_the_first_with_one(self):
        c = self.con
        koel = {"what": "Asian Koel", "scientific": "Eudynamys scolopaceus", "group": "Aves"}
        _heard(c, "2026-12-01", "Eudynamys scolopaceus", "Asian Koel", 30, 0.92)
        _event(c, "bng-1", "2025-01-01", "observation", attrs={**koel, "photo": ""}, origin="birds")
        _event(c, "bng-2", "2025-01-02", "observation", attrs={**koel, "photo": "https://x/own.jpg"}, origin="birds")
        c.commit()
        pic = lambda: sightings.period(c, "2026-12-01", "2026-12-02")["species"][0]["photo"]  # noqa: E731
        self.assertEqual(pic(), "https://x/own.jpg")
        _event(c, "htw-2025-02-01-k", "2025-02-01", "observation", attrs={**koel, "photo": "https://x/htw.jpg"}, origin="birds")
        c.commit()
        self.assertEqual(pic(), "https://x/htw.jpg")          # Hear The Wild's comes first

    def test_period_has_no_record_limit(self):
        for i in range(5100):
            _event(self.con, "jr-%d" % i, "2026-11-01T06:00:00Z", "observation",
                   attrs={"what": "Kind %04d" % i, "group": "Insecta", "how": "seen"})
        self.con.commit()
        self.assertEqual(sightings.period(self.con, "2026-11-01", "2026-11-02")["kinds"], 5100)

    def test_the_farms_own_day(self):
        self.assertEqual(counts.local_day("2026-11-30T19:00:00Z"), "2026-12-01")      # 00:30 in India
        self.assertEqual(counts.local_day("2026-12-01T00:00:00+05:30"), "2026-12-01")
        self.assertEqual(counts.local_day("2026-12-01"), "2026-12-01")
        self.assertEqual(counts.today(self.con, dt.datetime(2026, 12, 9, 20, 0, tzinfo=dt.timezone.utc)), dt.date(2026, 12, 10))
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('timezone', 'UTC')")
        self.assertEqual(counts.tz_minutes(self.con), 0)
        self.con.execute("DELETE FROM farm_meta WHERE key='timezone'")
        _event(self.con, "inat-9", "2026-11-30T19:00:00Z", "observation", origin="import",
               attrs={"what": "Night moth", "scientific": "Noctua x", "group": "Insecta", "rank": "species"})
        self.assertEqual(sightings.period(self.con, "2026-11-30", "2026-12-01")["kinds"], 0)
        self.assertEqual(sightings.period(self.con, "2026-12-01", "2026-12-02")["kinds"], 1)

    def test_shared_harvests_split_between_plants(self):
        book.add(self.con, "harvest_lots", {"day": "2026-12-01", "crop": "Pepper", "weight_kg": 4, "fate": "sold",
                                            "attrs": {"plants": ["pl-a", "pl-c"]}})
        book.add(self.con, "harvest_lots", {"day": "2026-12-05", "crop": "Pepper", "weight_kg": 1, "planting_uid": "pl-a"})
        r = {p["uid"]: p for p in plants.register(self.con, 2026)["plants"]}
        self.assertEqual((r["pl-a"]["harvest_kg_year"], r["pl-c"]["harvest_kg_year"]), (3.0, 2.0))
        self.assertEqual(r["pl-a"]["harvests"], 2)
        d = inspection.diary(self.con, 2026, dt.date(2026, 12, 10))
        self.assertEqual((len(d["harvests"]), d["harvest_kg"]), (2, 5.0))

    def test_rain_is_the_stations_then_nasas(self):
        c = self.con
        for day, rain, hours in (("2026-12-01", 2.0, 12), ("2026-12-02", 5.0, 24)):
            _event(c, "wx-" + day, day + "T00:00:00+05:30", "weather", origin="station",
                   attrs={"how": "measured", "rain_mm": rain, "hours_logged": hours, "t_max": 28, "t_min": 18})
        c.execute("INSERT OR REPLACE INTO farm_meta VALUES ('wx_history', ?)", (json.dumps(
            {"start": "2026-12-01", "rain": [9.0, 9.0, 1.0], "tmax": [27, 27, 27], "tmin": [17, 17, 17]}),))
        c.commit()
        wx = sightings.weather(c, "2026-12-01", "2026-12-04")
        self.assertEqual([w["rain_mm"] for w in wx], [2.0, 5.0, 1.0])     # a part day is still the station's
        self.assertEqual(sightings.period(c, "2026-12-01", "2026-12-04")["weather"]["rain_mm"], 8.0)
        daily = history.daily(c)
        self.assertEqual([daily[d][0] for d in ("2026-12-01", "2026-12-02", "2026-12-03")], [2.0, 5.0, 1.0])
        land = water.land_year(c, 2026, dt.date(2026, 12, 10))
        self.assertEqual((land["rain_mm"], land["days"]), (8, 3))           # that year's days, not the last 365
        history.set_use_online(c, False)
        self.assertEqual([w["rain_mm"] for w in sightings.weather(c, "2026-12-01", "2026-12-04")], [2.0, 5.0])


if __name__ == "__main__":
    unittest.main()
