import datetime as dt
import os
import sqlite3
import tempfile
import unittest

from farmstories import animals, book, expenses, farmwork, schema

T = dt.date(2026, 12, 9)


class AnimalsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.con = sqlite3.connect(os.path.join(self.dir, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")
        for uid, layer, name in (("pond", "water", "Pond"), ("heap", "compost", "Heap")):
            self.con.execute("INSERT INTO areas (uid, created_at, updated_at, layer, name, attrs) VALUES (?,?,?,?,?,?)",
                             (uid, "x", "x", layer, name, "{}"))
        self.con.execute("INSERT INTO spots (uid, created_at, updated_at, layer, name, attrs) VALUES (?,?,?,?,?,?)",
                         ("tank", "x", "x", "tank", "Manure tank", '{"capacity_liters": 2000}'))
        self.con.commit()

    def fish(self, **kw):
        return book.add(self.con, "animal_groups", {"name": "Pond fish", "kind": "fish", "started_on": "2026-04-02",
                                                    "started_count": 100, "home_area_uid": "pond", **kw})

    def test_a_sale_whose_animals_were_undone_can_be_put_right_in_money(self):
        g = self.fish()
        e = book.add(self.con, "animal_events", {"day": "2026-08-01", "group_uid": g["uid"], "what": "sold", "count": 3, "amount": 900})
        bill = lambda: next(l for l in expenses.lines(self.con)["lines"] if l.get("animal_event_uid") == e["uid"])  # noqa: E731
        self.assertEqual(bill()["made_by"], "Animals")
        self.con.execute("UPDATE animal_groups SET deleted_at='x' WHERE uid=?", (g["uid"],))
        self.assertIsNone(bill()["made_by"])          # Animals no longer shows it: Money may change it

    def test_head_count_losses_and_feed(self):
        g = self.fish()
        feed = book.add(self.con, "stock_items", {"name": "Fish pellets 1 mm", "unit": "kg"})
        expenses.add(self.con, {"day": "2026-04-02", "kind": "expense", "amount": 1800, "currency": "INR",
                                "category": "Animal feed", "what": "Fish pellets 1 mm", "quantity": 20, "unit": "kg",
                                "attrs": {"group_uid": g["uid"], "stock_uid": feed["uid"]}}, fetch=lambda *a: None)
        book.add(self.con, "animal_events", {"day": "2026-08-01", "group_uid": g["uid"], "what": "died", "count": 12})
        book.add(self.con, "animal_events", {"day": "2026-09-01", "group_uid": g["uid"], "what": "given", "count": 15, "to_whom": "a neighbour"})
        book.add(self.con, "animal_events", {"day": "2026-06-18", "group_uid": g["uid"], "what": "killed", "count": 1, "cause": "snake"})
        book.add(self.con, "animal_events", {"day": "2026-11-01", "group_uid": g["uid"], "what": "fed", "qty": 0.5, "stock_uid": feed["uid"]})
        with self.assertRaises(ValueError):
            book.add(self.con, "animal_events", {"day": "2026-11-02", "group_uid": g["uid"], "what": "died"})
        a = animals.animals(self.con, T)["groups"][0]
        self.assertEqual((a["now"], a["had"], a["home"]), (72, 100, "Pond"))
        self.assertEqual({x["why"]: x["count"] for x in a["losses"]}, {"given to a neighbour": 15, "died": 12, "killed by snake": 1})
        self.assertEqual((a["spent"], a["feed"][0]["qty"], a["feed_bought"][0]["qty"]), (1800, 0.5, 20))
        # Feeding takes it out of stock; a count resets the head count.
        s = next(i for i in farmwork.stock(self.con)["items"] if i["uid"] == feed["uid"])
        self.assertEqual((s["bought"], s["used"], s["have"]), (20, 0.5, 19.5))
        book.add(self.con, "animal_events", {"day": "2026-12-01", "group_uid": g["uid"], "what": "counted", "count": 70})
        a = animals.animals(self.con, T)["groups"][0]
        self.assertEqual((a["now"], a["unrecorded"]), (70, 2))

    def test_buying_and_selling_go_into_the_books(self):
        g = self.fish(cost=1500, source="Hatchery")
        e = book.add(self.con, "animal_events", {"day": "2026-12-01", "group_uid": g["uid"], "what": "sold", "count": 5, "amount": 1000})
        lines = expenses.lines(self.con)["lines"]
        self.assertEqual(sorted((l["kind"], l["amount"]) for l in lines), [("expense", 1500), ("sale", 1000)])
        book.remove(self.con, "animal_events", e["uid"])
        self.assertEqual(len(expenses.lines(self.con)["lines"]), 1)

    def test_photos_on_a_record(self):
        g = self.fish()
        e = book.add(self.con, "animal_events", {"day": "2026-06-18", "group_uid": g["uid"], "what": "killed", "count": 1, "cause": "snake"})
        m = book.add_media(self.con, os.path.join(self.dir, "media"), "animal_events", e["uid"], "snake.jpg", b"\xff\xd8x", "A snake")
        with self.assertRaises(ValueError):
            book.add_media(self.con, self.dir, "animal_events", e["uid"], "x.exe", b"x")
        a = animals.animals(self.con, T)["groups"][0]
        self.assertEqual([x["caption"] for x in a["events"][0]["media"]], ["A snake"])
        self.assertEqual(len(a["photos"]), 1)
        self.assertTrue(os.path.isfile(os.path.join(self.dir, "media", m["name"])))
        book.remove_media(self.con, m["uid"])
        self.assertEqual(animals.animals(self.con, T)["groups"][0]["photos"], [])

    def test_compost_made_and_applied_moves_stock(self):
        g = self.fish()
        tea = book.add(self.con, "stock_items", {"name": "Pond manure water", "unit": "L"})
        b = book.add(self.con, "compost_batches", {"kind": "liquid", "method": "fish pond water", "started_on": "2026-11-01",
                                                   "spot_uid": "tank", "source_group_uid": g["uid"], "stock_uid": tea["uid"]})
        self.assertEqual((b["code"], b["unit"], b["status"]), ("C2026-001", "L", "making"))
        book.update(self.con, "compost_batches", b["uid"], {"status": "ready", "volume": 2000, "ready_on": "2026-11-15"})
        book.add(self.con, "compost_logs", {"batch_uid": b["uid"], "day": "2026-11-20", "what": "applied", "qty": 500})
        book.add(self.con, "compost_logs", {"batch_uid": b["uid"], "day": "2026-11-10", "what": "stirred"})
        s = next(i for i in farmwork.stock(self.con)["items"] if i["uid"] == tea["uid"])
        self.assertEqual((s["made"], s["used"], s["have"]), (2000, 500, 1500))
        c = animals.compost(self.con, T)
        x = c["batches"][0]
        self.assertEqual((x["place"], x["place_litres"], x["source"], x["applied"], x["last_turned"]),
                         ("Manure tank", 2000, "Pond fish", 500, "2026-11-10"))
        self.assertEqual(c["totals"]["liquid_l"], 2000)
        book.remove(self.con, "compost_batches", b["uid"])
        s = next(i for i in farmwork.stock(self.con)["items"] if i["uid"] == tea["uid"])
        self.assertEqual(s["made"], 0)

    def test_water_flow_ranks_sources_first(self):
        self.fish()
        for f, t, c in (("rain", "pond", "rain"), ("borewell", "pond", "water"), ("pond", "tank", "manure water")):
            book.add(self.con, "water_links", {"from_uid": f, "to_uid": t, "carries": c})
        w = animals.water_flow(self.con)
        self.assertEqual([(n["name"], n["rank"]) for n in w["nodes"]], [("Borewell", 0), ("Rain", 0), ("Pond", 1), ("Manure tank", 2)])
        self.assertEqual(next(n for n in w["nodes"] if n["uid"] == "pond")["animals"], ["Pond fish"])

    def test_land_costs_on_top_of_the_price(self):
        a = book.add(self.con, "assets", {"name": "Plot", "kind": "land", "bought_on": "2020-02-10", "cost": 500000,
                                          "attrs": {"timeline": [{"day": "2020-02-10", "what": "Registered"}, {"day": "2020-01-15", "what": "Advance"}]}})
        expenses.add(self.con, {"day": "2020-02-10", "kind": "expense", "amount": 40000, "currency": "INR", "category": "Land",
                                "what": "Stamp duty", "attrs": {"cost_of": a["uid"]}}, fetch=lambda *x: None)
        x = farmwork.assets(self.con, T)
        p = x["assets"][0]
        self.assertEqual((p["total_cost"], x["totals"]["paid"], x["totals"]["costs_to_buy"]), (540000, 540000, 40000))
        self.assertEqual([t["what"] for t in p["timeline"]], ["Advance", "Registered"])

    def test_papers_on_each_step(self):
        from farmstories import docs
        media = os.path.join(self.dir, "farm.media")
        order = docs.add(self.con, media, {"kind": "other", "title": "Patta order"}, "order.pdf", b"%PDF-1.4 order")
        deed = docs.add(self.con, media, {"kind": "other", "title": "Deed", "tags": ["asset:plot"]}, "deed.pdf", b"%PDF-1.4 deed")
        book.add(self.con, "assets", {"uid": "plot", "name": "Plot", "kind": "land", "attrs": {"timeline": [
            {"day": "2022-10-03", "what": "Common patta", "docs": [order["uid"], "gone"]}, {"day": "2020-02-10", "what": "Registered"}]}})
        p = farmwork.assets(self.con, T)["assets"][0]
        self.assertEqual([(t["what"], [d["title"] for d in t["docs"]]) for t in p["timeline"]],
                         [("Registered", []), ("Common patta", ["Patta order"])])
        self.assertEqual([d["title"] for d in p["docs"]], ["Deed"])

    def test_taxes_by_year(self):
        self.assertEqual((farmwork.tax_year("land", dt.date(2026, 2, 19)), farmwork.tax_year("land", dt.date(2026, 7, 1)),
                          farmwork.tax_year("house", dt.date(2026, 3, 31)), farmwork.tax_year("house", dt.date(2026, 7, 14))),
                         ("1435", "1436", "2025-26", "2026-27"))
        book.add(self.con, "assets", {"uid": "plot", "name": "Plot", "kind": "land"})
        for day, yr, amt in (("2023-02-08", "1432", 20), ("2026-02-19", "1435", 10)):
            expenses.add(self.con, {"day": day, "kind": "expense", "amount": amt, "currency": "INR", "category": "Taxes",
                                    "what": "Land tax", "attrs": {"tax_of": "plot", "tax_year": yr, "tax_kind": "land"}},
                         fetch=lambda *x: None)
        x = farmwork.assets(self.con, T)
        k = x["assets"][0]["taxes"]["kinds"][0]
        self.assertEqual((k["this_year"], k["paid_this_year"], k["missing"], k["total"]), ("1436", False, ["1433", "1434"], 30))
        self.assertEqual(x["totals"]["taxes_due"], [{"asset": "Plot", "label": farmwork.TAX_KINDS["land"], "year": "1436"}])

    def test_land_worth_from_rate(self):
        book.add(self.con, "assets", {"uid": "plot", "name": "Plot", "kind": "land", "cost": 500000, "bought_on": "2020-01-01",
                                      "attrs": {"acres": 0.5, "rate_sqft": 100, "rate_on": "2026-12-01"}})
        x = farmwork.assets(self.con, T)
        p = x["assets"][0]
        self.assertEqual((p["sqft"], p["worth_now"], p["gain"], x["totals"]["worth_now"]), (21780, 2178000, 1678000, 2178000))
        book.update(self.con, "assets", "plot", {"attrs": {"rate_sqft": 121, "rate_on": "2027-12-01"}})
        book.update(self.con, "assets", "plot", {"attrs": {"rate_sqft": 80, "rate_on": "2025-12-01"}})   # an older rate
        at = book.one(self.con, "assets", "plot")["attrs"]
        self.assertEqual(([r["rate"] for r in at["rates"]], at["rate_sqft"], at["rate_on"]), ([80, 100, 121], 121, "2027-12-01"))
        h = farmwork.assets(self.con, T)["assets"][0]["rates"]
        self.assertEqual([(p["rate"], p["bought"]) for p in h["points"]], [(22.96, True), (80, False), (100, False), (121, False)])
        self.assertEqual((h["points"][2]["change_pct"], h["points"][3]["yearly_pct"]), (25.0, 21.0))

    def test_soil_values_by_name_and_range(self):
        from farmstories import docread, soil
        f = soil.from_reading({"ph": 6.1, "others": [{"name": "Available..Ca", "value": "1425", "range": "> 301"},
                                                     {"name": "Available.Mg", "value": 347.3}, {"name": "Available. K2O", "value": 149}]})
        self.assertEqual((f["values"], f["k"], f["ranges"]), ({"ca": 1425.0, "mg": 347.3}, 149.0, {"ca": [301.0, None]}))
        self.assertEqual([soil.key_for(n) for n in ("pH", "E.C. at 25C", "O. C.", "Available. P2O5", "Available.Zn", "Available.B")],
                         ["ph", "ec", "oc_pct", "p", "zn", "b"])
        book.add(self.con, "soil_tests", {"day": "2019-08-08", "sample": "Plot", "ph": 6.1, "p": 4, "k": 149,
                                          "attrs": {"values": {"ca": 1425, "zn": 0.41}}})
        book.add(self.con, "soil_tests", {"day": "2024-08-08", "sample": "Plot", "ph": 6.6, "p": 30,
                                          "attrs": {"npk_unit": "kg/ha"}})
        t = soil.tests(self.con)["tests"]
        new, old = t
        v = {x["key"]: x for x in old["values"]}
        self.assertEqual((v["ph"]["status"], v["p"]["status"], v["k"]["status"], v["ca"]["status"], v["zn"]["status"]),
                         ("low", "low", "high", "ok", "low"))
        self.assertEqual(old["low"], ["pH", "Phosphorus (P₂O₅)", "Zinc"])
        nv = {x["key"]: x for x in new["values"]}
        self.assertEqual((nv["p"]["value"], nv["ph"]["change"]), (12.14, 0.5))

    def test_books_split_place_setup_running(self):
        from farmstories import expenses
        book.add(self.con, "assets", {"uid": "home", "name": "Home", "kind": "house", "cost": 900, "bought_on": "2021-01-01"})
        book.add(self.con, "assets", {"uid": "pump", "name": "Pump", "kind": "pump", "cost": 300, "bought_on": "2022-01-01"})
        expenses.add(self.con, {"day": "2023-01-02", "kind": "expense", "amount": 50, "category": "Taxes", "what": "House tax"})
        expenses.add(self.con, {"day": "2023-02-02", "kind": "expense", "amount": 20, "category": "Repairs and servicing",
                                "what": "House paint", "attrs": {"asset_uid": "home"}})
        expenses.add(self.con, {"day": "2023-03-02", "kind": "expense", "amount": 40, "category": "Seeds and plants", "what": "Seed"})
        expenses.add(self.con, {"day": "2023-04-02", "kind": "sale", "amount": 100, "category": "Pepper", "what": "Pepper"})
        m = expenses.lines(self.con)
        g = {x["key"]: x["spent"] for x in m["groups"]}
        self.assertEqual((g["place"], g["setup"], g["running"]), (970, 300, 40))
        self.assertEqual((m["farming"]["net"], m["totals"]["net"], m["years"]), (60, -1210, [2021, 2022, 2023]))


if __name__ == "__main__":
    unittest.main()
