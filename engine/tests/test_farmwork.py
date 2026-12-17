import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import book, expenses, farmwork, schema
from farmstories.gpkg import geojson_to_wkb, make_blob

T = dt.date(2026, 12, 9)


def square(lon, lat, d):
    return make_blob(geojson_to_wkb({"type": "Polygon", "coordinates": [[[lon, lat], [lon + d, lat], [lon + d, lat + d], [lon, lat + d], [lon, lat]]]}))


class FarmWorkTest(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(os.path.join(tempfile.mkdtemp(), "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")
        # Two blocks of about 1.2 ha each (0.01 degree near 10 N is ~1.1 km: use 0.001 for ~1.2 ha)
        for uid, lon in (("blockA", 76.0), ("blockB", 76.01)):
            self.con.execute("INSERT INTO areas (uid, created_at, updated_at, layer, name, attrs, geom) VALUES (?,?,?,?,?,?,?)",
                             (uid, "x", "x", "grove", uid, "{}", square(lon, 10.0, 0.001)))
        self.con.commit()

    def test_assets_go_into_the_books_and_warranties_are_watched(self):
        p = book.add(self.con, "assets", {"name": "Open well pump", "kind": "pump", "bought_on": "2026-04-16", "cost": 20213.4,
                                          "serial": "X1", "warranty_until": "2027-02-01", "life_years": 10, "attrs": {"hp": 2}})
        line = [l for l in expenses.lines(self.con)["lines"] if l.get("asset_uid") == p["uid"]]
        self.assertEqual((len(line), line[0]["category"], line[0]["amount"]), (1, "Machinery and buildings", 20213.4))
        book.update(self.con, "assets", p["uid"], {"cost": 20000})
        self.assertEqual([l["amount"] for l in expenses.lines(self.con)["lines"]], [20000])
        book.add(self.con, "assets", {"name": "Land", "kind": "land", "bought_on": "2019-01-10", "cost": 1000000})
        a = farmwork.assets(self.con, T)
        pump = next(x for x in a["assets"] if x["kind"] == "pump")
        self.assertEqual((pump["warranty"], pump["per_year"]), ("ending", 2000.0))
        self.assertEqual(a["totals"]["warranty_ending"], ["Open well pump"])
        self.assertIn("Land", {l["category"] for l in expenses.lines(self.con)["lines"]})
        book.update(self.con, "assets", p["uid"], {"status": "retired", "retired_on": "2026-12-01"})
        self.assertEqual(farmwork.assets(self.con, T)["totals"]["retired"], 1)
        book.remove(self.con, "assets", p["uid"])
        self.assertEqual(len(expenses.lines(self.con)["lines"]), 1)

    def test_harvest_lots_and_yield_per_area(self):
        a = book.add(self.con, "harvest_lots", {"day": "2026-12-01", "crop": "Pepper", "area_uid": "blockA", "weight_kg": 60})
        book.add(self.con, "harvest_lots", {"day": "2026-12-03", "crop": "Pepper", "area_uid": "blockA", "weight_kg": 30})
        self.assertEqual(a["code"], "H2026-001")
        h = farmwork.harvests(self.con)
        g = h["by_area"][0]
        self.assertEqual((g["kg"], g["lots"]), (90.0, 2))
        self.assertTrue(60 < g["kg_per_ha"] < 90, g)            # 90 kg over ~1.2 ha
        self.assertEqual(g["years"], 1)
        book.add(self.con, "harvest_lots", {"day": "2025-12-05", "crop": "Pepper", "area_uid": "blockA", "weight_kg": 50})
        self.assertEqual(farmwork.harvests(self.con)["by_area"][0]["years"], 2)        # all years: rates are shared a year
        self.assertEqual(farmwork.harvests(self.con, "2025-01-01", "2025-12-31")["by_area"][0]["years"], 1)
        with self.assertRaises(ValueError):
            book.add(self.con, "harvest_lots", {"day": "2026-12-01", "crop": "Pepper", "fate": "eaten by elephants"})

    def test_stock_runs_from_bills_and_use(self):
        it = book.add(self.con, "stock_items", {"name": "Neem cake", "unit": "kg", "reorder_at": 20})
        expenses.add(self.con, {"day": "2026-11-01", "amount": 1500, "category": "Manure and compost", "what": "Neem cake",
                                "quantity": 50, "unit": "kg"}, fetch=lambda *a: None)
        book.add(self.con, "stock_moves", {"item_uid": it["uid"], "day": "2026-11-10", "qty": -35, "why": "used", "area_uid": "blockA"})
        s = farmwork.stock(self.con)["items"][0]
        self.assertEqual((s["have"], s["unit_cost"], s["low"]), (15.0, 30.0, True))
        book.add(self.con, "stock_moves", {"item_uid": it["uid"], "day": "2026-11-20", "qty": 12, "why": "counted"})
        self.assertEqual(farmwork.stock(self.con)["items"][0]["have"], 12.0)

    def test_nursery_plants_go_out_to_the_field(self):
        b = book.add(self.con, "nursery_batches", {"crop": "Pepper", "method": "cutting", "started_on": "2026-06-01", "started_count": 40})
        book.update(self.con, "nursery_batches", b["uid"], {"alive_count": 30})
        r = farmwork.plant_out(self.con, b["uid"], {"count": 20, "area_uid": "blockA", "day": "2026-08-01"})
        self.assertEqual(r["batch"]["planted_count"], 20)
        n = farmwork.nursery(self.con)
        self.assertEqual((n["batches"][0]["left"], n["batches"][0]["survival_pct"], len(n["batches"][0]["plantings"])), (10, 75, 1))
        with self.assertRaises(ValueError):
            farmwork.plant_out(self.con, b["uid"], {"count": 11, "area_uid": "blockA"})
        farmwork.plant_out(self.con, b["uid"], {"count": 10, "area_uid": "blockB"})
        self.assertEqual(book.one(self.con, "nursery_batches", b["uid"])["status"], "planted")

    def test_a_land_record_named_like_a_plot_is_offered_once(self):
        for uid, layer, name in (("land-up", "land", "Upper"), ("plot-up", "plot", "Upper"), ("land-all", "land", "Total")):
            self.con.execute("INSERT INTO areas (uid, created_at, updated_at, layer, name, attrs, geom) VALUES (?,?,?,?,?,?,?)",
                             (uid, "x", "x", layer, name, "{}", square(76.02, 10.0, 0.001) if layer == "plot" else None))
        names = [(a["name"], a["layer"]) for a in farmwork.places(self.con)["areas"] if a["name"] in ("Upper", "Total")]
        self.assertEqual(sorted(names), [("Total", "land"), ("Upper", "plot")])   # the plot; a land record of its own name stays

    def test_work_days_are_labour_in_the_books_and_profit_per_block(self):
        w = book.add(self.con, "workers", {"name": "Helper A", "day_wage": 600})
        d = book.add(self.con, "work_days", {"day": "2026-12-02", "worker_uid": w["uid"], "days": 1.5, "task": "harvest",
                                             "area_uid": "blockA", "crop": "Pepper", "paid": False})
        self.assertEqual(d["wage"], 900.0)
        # the desktop sends an empty Paid box as null: that too is "their day wage × the days"
        e = book.add(self.con, "work_days", {"day": "2026-12-03", "worker_uid": w["uid"], "days": 0.5, "task": "watering", "wage": None})
        self.assertEqual(e["wage"], 300.0)
        self.assertEqual(book.update(self.con, "work_days", e["uid"], {"wage": None, "days": 1})["wage"], 600.0)   # emptied again on an edit
        # a worked-out pay follows the days when the form sends it back unchanged; a typed pay stays
        self.assertEqual(book.update(self.con, "work_days", e["uid"], {"wage": 600.0, "days": 0.5})["wage"], 300.0)
        book.update(self.con, "work_days", e["uid"], {"wage": 250})
        self.assertEqual(book.update(self.con, "work_days", e["uid"], {"wage": 250, "days": 1})["wage"], 250.0)
        book.remove(self.con, "work_days", e["uid"])
        lab = [l for l in expenses.lines(self.con)["lines"] if l["category"] == "Labour"]
        self.assertEqual((len(lab), lab[0]["area_uid"], lab[0]["crop"]), (1, "blockA", "Pepper"))
        L = farmwork.labour(self.con)
        self.assertEqual((L["totals"]["register"], L["totals"]["unpaid"], L["by_person"][0]["name"]), (900.0, 900.0, "Helper A"))
        # each day says which bars it is in, by the bars' own names
        day = next(x for x in L["days"] if x["uid"] == d["uid"])
        self.assertEqual((day["in"]["by_person"], day["in"]["by_area"], day["in"]["by_crop"], day["in"]["by_gender"]),
                         (["Helper A"], ["blockA"], ["Pepper"], ["Not said"]))
        self.assertTrue(all(any(b["name"] in x["in"][k] for x in L["days"]) for k in ("by_person", "by_task", "by_area", "by_crop", "by_gender", "by_month") for b in L[k]))
        expenses.add(self.con, {"day": "2026-12-05", "kind": "sale", "amount": 30000, "category": "Pepper", "what": "dry pepper"}, fetch=lambda *a: None)
        expenses.add(self.con, {"day": "2026-12-05", "amount": 1000, "category": "Fuel and power", "what": "diesel", "quantity": 10, "unit": "litres"}, fetch=lambda *a: None)
        book.add(self.con, "harvest_lots", {"day": "2026-12-02", "crop": "Pepper", "area_uid": "blockA", "weight_kg": 100})
        p = farmwork.profit(self.con, "2026-12-01", "2026-12-31", today=T)
        pep = next(c for c in p["crops"] if c["crop"] == "Pepper")
        self.assertEqual((pep["income"], pep["labour"], pep["cost_per_kg"]), (30000.0, 900.0, 9.0))
        blocks = {b["name"]: b for b in p["blocks"]}
        self.assertEqual(p["shared"], 1000.0)
        self.assertAlmostEqual(blocks["blockA"]["shared"] + blocks["blockB"]["shared"], 1000.0, 0)
        book.remove(self.con, "work_days", d["uid"])
        self.assertFalse([l for l in expenses.lines(self.con)["lines"] if l["category"] == "Labour"])

    def _take_away(self, table, uid, **attrs):
        self.con.execute("UPDATE %s SET deleted_at='2026-12-01T00:00:00Z', attrs=? WHERE uid=?" % table, (json.dumps(attrs), uid))
        self.con.commit()

    def _bill(self, link, uid):
        return [l for l in expenses.lines(self.con)["lines"] if l.get(link) == uid]

    def test_a_joined_block_keeps_its_past_and_a_removed_one_its_name(self):
        both = book.add(self.con, "work_days", {"day": "2026-11-02", "person": "R", "days": 1, "wage": 700,
                                                "attrs": {"areas": ["blockA", "blockB"]}})
        lot = book.add(self.con, "harvest_lots", {"day": "2026-11-03", "crop": "Pepper", "area_uid": "blockB", "weight_kg": 5})
        self._take_away("areas", "blockB", merged_into="blockA")
        p = farmwork.profit(self.con, "2026-01-01", "2026-12-31", spread=False)["blocks"]
        self.assertEqual([(b["area_uid"], b["labour"], b["kg"]) for b in p], [("blockA", 700, 5)])
        w = farmwork.labour(self.con, "2026-01-01", "2026-12-31")
        self.assertEqual([(a["name"], a["days"], a["cost"]) for a in w["by_area"]], [("blockA", 1, 700)])
        h = farmwork.harvests(self.con)
        self.assertEqual((h["by_area"][0]["area"], h["lots"][0]["area"]), ("blockA", "blockA"))
        # both are still open to correction, and keep what was said
        book.update(self.con, "work_days", both["uid"], {"paid": True, "attrs": {"areas": ["blockA", "blockB"]}})
        self.assertEqual(book.one(self.con, "work_days", both["uid"])["attrs"]["areas"], ["blockA", "blockB"])
        with self.assertRaises(ValueError):
            book.update(self.con, "work_days", both["uid"], {"attrs": {"areas": ["nowhere"]}})
        self._take_away("areas", "blockB")           # taken off the map, not joined
        self.assertEqual(farmwork.harvests(self.con)["by_area"][0]["area"], "blockB (removed)")
        self.assertEqual({b["name"] for b in farmwork.profit(self.con, "2026-01-01", "2026-12-31", spread=False)["blocks"]},
                         {"blockA", "blockB (removed)"})
        self.assertEqual(book.one(self.con, "harvest_lots", lot["uid"])["area_uid"], "blockB")

    def test_a_worker_taken_away_stays_on_the_days_and_the_bill(self):
        w = book.add(self.con, "workers", {"name": "Asha"})
        d = book.add(self.con, "work_days", {"day": "2026-11-02", "worker_uid": w["uid"], "task": "pruning", "days": 1, "wage": 500})
        self._take_away("workers", w["uid"])
        book.update(self.con, "work_days", d["uid"], {"notes": "north side"})
        self.assertEqual(self._bill("work_uid", d["uid"])[0]["supplier"], "Asha")
        lab = farmwork.labour(self.con, "2026-01-01", "2026-12-31")
        self.assertEqual((lab["days"][0]["who"], lab["workers"]), ("Asha", []))

    def test_a_repair_is_never_taken_for_the_machines_price(self):
        a = book.add(self.con, "assets", {"name": "Pump", "kind": "pump"})
        fix = expenses.add(self.con, {"day": "2026-10-01", "kind": "expense", "amount": 450, "category": "Repairs and servicing",
                                      "what": "New seal", "attrs": {"asset_uid": a["uid"]}}, fetch=lambda *x: None)["uid"]
        book.update(self.con, "assets", a["uid"], {"notes": "by the well"})
        book.update(self.con, "assets", a["uid"], {"cost": 9000, "bought_on": "2026-09-01"})
        self.assertEqual(sorted(l["amount"] for l in self._bill("asset_uid", a["uid"])), [450, 9000])
        # the price moved to another category by hand is still the price
        self.con.execute("UPDATE expenses SET category='Tools and equipment' WHERE amount=9000")
        book.update(self.con, "assets", a["uid"], {"cost": 9500})
        self.assertEqual(sorted(l["amount"] for l in self._bill("asset_uid", a["uid"])), [450, 9500])
        self.assertTrue(any(l["uid"] == fix for l in self._bill("asset_uid", a["uid"])))

    def test_irrigation_water_from_minutes_and_design_flow(self):
        self.con.execute("INSERT INTO areas (uid, created_at, updated_at, layer, name, attrs) VALUES ('z1','x','x','irrigation_zone','Z1',?)",
                         (json.dumps({"design_flow_m3h": 1.2}),))
        pump = book.add(self.con, "assets", {"name": "Drip pump", "kind": "pump", "attrs": {"hp": 1}})
        r = book.add(self.con, "irrigation_runs", {"day": "2026-12-01", "minutes": 75, "zone_uid": "z1", "source": "tank", "pump_uid": pump["uid"]})
        self.assertEqual(r["litres"], 1500)
        r2 = book.add(self.con, "irrigation_runs", {"day": "2026-12-02", "minutes": 30, "flow_lph": 600, "source": "borewell"})
        self.assertEqual(r2["litres"], 300)
        i = farmwork.irrigation(self.con)
        self.assertEqual((i["totals"]["litres"], i["totals"]["pump_kwh"], i["by_zone"][0]["name"]), (1800, 0.9, "Z1"))
        self.assertEqual(farmwork.pipes(self.con)["zones"][0]["flow_lph"], 1200.0)
        farmwork.set_pipe(self.con, "z1", {"state": "planned"})
        self.assertEqual(farmwork.pipes(self.con)["zones"][0]["state"], "planned")

    def test_pipes_zones_edit_and_delete(self):
        z = json.dumps({"valve": "V1", "design_flow_m3h": 1.2, "emitters": 300, "state": "planned"})
        for u in ("za", "zb"):        # one zone drawn as two shapes
            self.con.execute("INSERT INTO areas (uid, created_at, updated_at, layer, name, attrs) VALUES (?,'x','x','irrigation_zone','Z1',?)", (u, z))
        self.con.execute("INSERT INTO lines (uid, created_at, updated_at, layer, name, attrs) VALUES ('l1','x','x','irrigation_line','Trunk',?)",
                         (json.dumps({"line_name": "Trunk", "pipe": "PVC", "length_m": 24}),))
        p = farmwork.pipes(self.con)
        self.assertEqual([(x["name"], x["parts"]) for x in p["zones"]], [("Z1", ["za", "zb"])])
        p = farmwork.set_pipe(self.con, "zb", {"name": "Z1 North", "flow_lph": "900", "drippers": "250", "state": "built"})
        self.assertEqual([(x["name"], x["flow_lph"], x["drippers"], x["state"], len(x["parts"])) for x in p["zones"]],
                         [("Z1 North", 900.0, 250, "built", 2)])
        p = farmwork.set_pipe(self.con, "l1", {"name": "Trunk E", "diameter_mm": 40, "serves": "V3", "notes": "phase 2 dig"})
        self.assertEqual((p["pipes"][0]["name"], p["pipes"][0]["diameter_mm"], p["pipes"][0]["serves"]), ("Trunk E", 40.0, "V3"))
        with self.assertRaises(ValueError):
            farmwork.set_pipe(self.con, "l1", {"diameter_mm": "wide"})
        with self.assertRaises(ValueError):
            farmwork.set_pipe(self.con, "l1", {"name": " "})
        p = farmwork.remove_pipe(self.con, "za")
        self.assertEqual(p["zones"], [])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM areas WHERE deleted_at IS NOT NULL AND layer='irrigation_zone'").fetchone()[0], 2)
        with self.assertRaises(KeyError):
            farmwork.remove_pipe(self.con, "za")

    def test_budget_against_the_books(self):
        b = book.add(self.con, "budgets", {"name": "Season 2026-27", "first": "2026-06-01", "last": "2027-05-31",
                                           "spend": {"Labour": 10000, "Manure and compost": 1000}, "earn": {"Pepper": 50000}})
        expenses.add(self.con, {"day": "2026-07-01", "amount": 1500, "category": "Manure and compost", "what": "FYM"}, fetch=lambda *a: None)
        expenses.add(self.con, {"day": "2026-07-01", "amount": 900000, "category": "Machinery and buildings", "what": "Tractor"}, fetch=lambda *a: None)
        x = farmwork.budget(self.con, b["uid"], today=T)["budget"]
        self.assertEqual(x["over"], ["Manure and compost"])
        self.assertEqual(x["totals"]["spent"], 1500.0)                       # the tractor is capital, not a running cost
        self.assertEqual(farmwork.budget(self.con, today=T)["budget"]["uid"], b["uid"])   # today's season by default

    def test_sustainability(self):
        book.add(self.con, "assets", {"name": "Panels", "kind": "solar panels", "attrs": {"kwp": 9}})
        book.add(self.con, "assets", {"name": "Batteries", "kind": "battery", "attrs": {"kwh": 5.12, "units": 2}})
        book.add(self.con, "irrigation_runs", {"day": "2026-03-01", "minutes": 60, "flow_lph": 1000, "source": "borewell"})
        expenses.add(self.con, {"day": "2026-03-01", "amount": 1000, "category": "Fuel and power", "what": "diesel", "quantity": 10, "unit": "litres"}, fetch=lambda *a: None)
        s = farmwork.sustainability(self.con, 2026, T)
        self.assertEqual((s["energy"]["solar_kwp"], s["energy"]["battery_kwh"], s["water"]["groundwater_m3"]), (9.0, 10.24, 1.0))
        self.assertAlmostEqual(s["carbon"]["fuel_t_co2"], 0.027, 3)


if __name__ == "__main__":
    unittest.main()
