import os
import sqlite3
import tempfile
import unittest

from farmstories import expenses, schema


class ExpensesTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.con = sqlite3.connect(os.path.join(self.dir, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test farm", "test-device", "2026-12-09T00:00:00Z")

    def test_lines_totals_and_flags(self):
        expenses.add(self.con, {"day": "2026-11-02", "amount": 1200, "category": "Manure and compost", "what": "Cow dung manure, 1 tractor",
                                "supplier": "Neighbour", "organic": "allowed"})
        b = expenses.add(self.con, {"day": "2026-11-20", "amount": 800, "category": "Fertiliser", "what": "Urea 1 bag"})
        expenses.add(self.con, {"day": "2026-12-01", "kind": "sale", "amount": 15000, "category": "Pepper", "what": "Black pepper",
                                "quantity": 25, "unit": "kg"})
        self.assertEqual(b["flag"]["word"], "urea")
        self.assertTrue(b["input"])
        out = expenses.lines(self.con, "2026-01-01", "2026-12-31")
        t = out["totals"]
        self.assertEqual((t["spent"], t["sold"], t["net"], t["inputs"], t["flags"]), (2000, 15000, 13000, 2, 1))
        self.assertEqual(out["lines"][0]["kind"], "sale")
        self.assertEqual(out["by_category"][0]["category"], "Manure and compost")
        self.assertIn("urea: synthetic nitrogen fertiliser", expenses.csv_text(self.con))

    def test_a_typed_price_the_same_as_the_rupee_starter_is_still_the_farmers(self):
        from farmstories import currency, sync
        currency.save_settings(self.con, {"base": "KES"})
        sync._set_farm_numbers(self.con, dict({k: 1 for k in sync.NUMBER_KEYS}, wage=500, upkeep=50))     # an older app: all at once
        c = expenses.farm_costs(self.con, "2026-12-09")
        self.assertEqual((c["costs"]["wage"]["value"], c["facts"]["upkeep"]), (0, 0))
        sync._set_farm_numbers(self.con, {"wage": 500})
        sync._set_farm_numbers(self.con, {"upkeep": 50})
        c = expenses.farm_costs(self.con, "2026-12-09")
        self.assertEqual((c["costs"]["wage"]["value"], c["costs"]["wage"]["from"]), (500, "typed"))
        self.assertEqual((c["facts"]["upkeep"], "upkeep" in c["typed"]), (50, True))

    def test_farm_costs_from_bills(self):
        import json
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('farm_numbers', ?)", (json.dumps({"acres": 2, "sprays": 4}),))
        add = lambda **b: expenses.add(self.con, b)  # noqa: E731
        add(day="2026-10-01", amount=1600, category="Organic sprays", what="Neem oil")
        add(day="2026-10-02", amount=800, category="Labour", what="Spraying", task="spray")
        add(day="2026-10-03", amount=1500, category="Labour", what="Weeding", quantity=3, unit="days", task="weeding")
        add(day="2026-10-04", amount=400, category="Pest control", what="Rat traps")
        add(day="2026-10-05", amount=2000, category="Seeds and plants", what="Pepper cuttings", quantity=20)
        add(day="2026-11-01", kind="sale", amount=50000, category="Pepper", what="Black pepper")
        add(day="2024-01-01", amount=99999, category="Organic sprays", what="too old")
        c = expenses.farm_costs(self.con, "2026-12-09")
        v = {k: (x["value"], x["from"]) for k, x in c["costs"].items()}
        self.assertEqual(v["chem"], (200, "books"))      # 1600 / 2 acres / 4 sprays; the 2024 bill is past 12 months
        self.assertEqual(v["labour"], (100, "books"))    # 800 / 2 / 4
        self.assertEqual(v["rat"], (200, "books"))       # traps are rat control, not spray
        self.assertEqual(v["harvest"], (25000, "books"))
        self.assertEqual(v["wage"], (500, "books"))      # 1500 / 3 days
        self.assertEqual(v["sapling"], (100, "books"))
        self.assertEqual(c["facts"]["acres"], 2)
        with self.assertRaises(ValueError):
            add(day="2026-10-06", amount=1, category="Labour", what="x", task="dancing")

    def test_records_give_what_they_can(self):
        import datetime as dt
        today = dt.date.today().isoformat()
        self.con.execute("INSERT INTO plantings (uid, label, source, planted_on, status, created_at, updated_at, device_uid) "
                         "VALUES ('sown0001', 'Fig', 'Came up by itself near the well', ?, 'alive', ?, ?, 't')", (today, today, today))
        self.con.execute("INSERT INTO plantings (uid, label, source, planted_on, status, created_at, updated_at, device_uid) "
                         "VALUES ('bought01', 'Fig', 'A nursery', ?, 'alive', ?, ?, 't')", (today, today, today))
        self.con.commit()
        c = expenses.farm_costs(self.con, today)
        self.assertEqual(c["records"]["seedlings"]["value"], 1)
        self.assertEqual(c["facts"]["seedlings"], 1)                     # the record wins over the starter guess
        self.assertEqual(c["records"]["sprays_done"]["value"], 0)
        self.assertNotIn("crop_name", c["records"])
        self.assertEqual(c["facts"]["survey"], 50000)

    def test_farm_costs_fall_back_to_starter(self):
        c = expenses.farm_costs(self.con, "2026-12-09")
        self.assertEqual(c["costs"]["chem"], {"value": expenses.STARTER["chem"], "bills": 0, "from": "starter",
                                              "how": c["costs"]["chem"]["how"]})

    def test_bad_input_refused(self):
        for body in ({"day": "9 Dec", "amount": 1, "what": "x"}, {"day": "2026-12-09", "amount": "lots", "what": "x"},
                     {"day": "2026-12-09", "amount": 5}, {"day": "2026-12-09", "amount": 5, "what": "x", "organic": "maybe"}):
            with self.assertRaises(ValueError):
                expenses.add(self.con, body)

    def test_update_delete_and_receipts(self):
        a = expenses.add(self.con, {"day": "2026-12-09", "amount": 300, "category": "Seeds and plants", "what": "Marigold seed"})
        a = expenses.update(self.con, a["uid"], {"amount": 350, "organic": "certified"})
        self.assertEqual((a["amount"], a["organic"]), (350, "certified"))
        media = os.path.join(self.dir, "farm.media")
        with self.assertRaises(ValueError):
            expenses.add_receipt(self.con, media, a["uid"], "bill.pdf", b"not a pdf")
        with self.assertRaises(ValueError):
            expenses.add_receipt(self.con, media, a["uid"], "bill.exe", b"MZ")
        r = expenses.add_receipt(self.con, media, a["uid"], "Seed bill (Nov).pdf", b"%PDF-1.4 test")
        self.assertTrue(os.path.isfile(os.path.join(media, r["name"])))
        got = expenses.lines(self.con)["lines"][0]
        self.assertEqual(len(got["receipts"]), 1)
        self.assertEqual(expenses.lines(self.con)["totals"]["inputs_with_receipt"], 1)
        expenses.remove_receipt(self.con, r["uid"])
        self.assertEqual(expenses.lines(self.con)["lines"][0]["receipts"], [])
        expenses.remove(self.con, a["uid"])
        self.assertEqual(expenses.lines(self.con)["lines"], [])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM expenses").fetchone()[0], 1)  # kept, marked deleted
        with self.assertRaises(KeyError):
            expenses.update(self.con, a["uid"], {"amount": 1})


if __name__ == "__main__":
    unittest.main()


class CurrencyTest(unittest.TestCase):
    """Bills in other currencies turn into the base at their own day's rate; the display uses today's."""
    RATES = {"2026-06-01": {"INR": 90.0, "USD": 1.10, "AUD": 1.60}, "2026-12-01": {"INR": 100.0, "USD": 1.25, "AUD": 1.80},
             "2026-12-09": {"INR": 100.0, "USD": 1.25, "AUD": 1.80}}

    def setUp(self):
        from farmstories import currency
        self.cur = currency
        self.dir = tempfile.mkdtemp()
        self.con = sqlite3.connect(os.path.join(self.dir, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test farm", "test-device", "2026-12-09T00:00:00Z")
        self.asked = []

    def web(self, url):
        self.asked.append(url)
        day = url.split("/v1/")[1].split("?")[0]
        if day not in self.RATES:
            raise OSError("offline")
        return {"date": day, "rates": dict(self.RATES[day])}

    def test_only_base_currency_never_asks(self):
        expenses.add(self.con, {"day": "2026-12-01", "amount": 500, "what": "Neem cake"}, self.web)
        self.cur.ensure(self.con, self.web, "2026-12-09")
        self.assertEqual(self.asked, [])
        self.assertEqual(expenses.lines(self.con)["lines"][0]["currency"], "INR")

    def test_each_bill_at_its_own_days_rate_and_base_change(self):
        expenses.add(self.con, {"day": "2026-06-01", "amount": 100, "currency": "USD", "what": "Seed from abroad"}, self.web)
        expenses.add(self.con, {"day": "2026-12-01", "amount": 1000, "what": "Manure"}, self.web)
        t = expenses.lines(self.con)["totals"]
        self.assertAlmostEqual(t["spent"], 100 * 90 / 1.10 + 1000, places=0)     # June rate for the June bill
        info = self.cur.save_settings(self.con, {"base": "USD", "display": "AUD"}, self.web)
        self.assertEqual(info["base"], "USD")
        t = expenses.lines(self.con)["totals"]
        self.assertAlmostEqual(t["spent"], 100 + 1000 * 1.25 / 100, places=1)    # December rate for the December bill
        self.assertIsNone(t.get("no_rate") or None)
        self.cur.ensure(self.con, self.web, "2026-12-09")
        self.assertAlmostEqual(self.cur.info(self.con, "2026-12-09")["rate"], 1.80 / 1.25, places=4)

    def test_offline_and_hand_given_rate(self):
        b = expenses.add(self.con, {"day": "2026-03-03", "amount": 50, "currency": "LKR", "what": "Spice seed"}, self.web)
        self.assertIsNone(b["amount_base"])
        self.assertEqual(expenses.lines(self.con)["totals"]["no_rate"], 1)
        b = expenses.update(self.con, b["uid"], {"rate": 0.28})
        self.assertEqual(b["amount_base"], 14.0)
        with self.assertRaises(ValueError):
            expenses.update(self.con, b["uid"], {"currency": "rupees"})
