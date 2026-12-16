"""The third bug check (16 Dec 2026): money, work, animals, stock, to-dos and the farm's own clock. Each test is a
thing that went wrong before."""
import datetime as dt
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from farmstories import animals, book, counts, currency, expenses, farmwork, harvestwhy, schema, tasks
from tests.test_farmwork import square

T = dt.date(2026, 12, 9)


class Round3Test(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "farm.gpkg")
        self.con = sqlite3.connect(self.path)
        self.addCleanup(self.con.close)
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")
        for uid, lon in (("blockA", 76.0), ("blockB", 76.01)):
            self.con.execute("INSERT INTO areas (uid, created_at, updated_at, layer, name, attrs, geom) VALUES (?,?,?,?,?,?,?)",
                             (uid, "x", "x", "grove", uid, "{}", square(lon, 10.0, 0.001)))
        self.con.commit()

    def add(self, table, **d):
        return book.add(self.con, table, d)

    def bills(self):
        return expenses.lines(self.con)["lines"]

    # ------------------------------------------------------------ money
    def test_paid_work_saves_while_a_foreign_bill_waits_for_its_rate(self):
        expenses.add(self.con, {"day": "2026-12-01", "amount": 20, "currency": "USD", "what": "Seeds"}, fetch=lambda *a: None)
        w = self.add("work_days", day="2026-12-01", person="Asha", days=1, wage=500)
        self.assertEqual([b["amount"] for b in self.bills() if b["category"] == "Labour"], [500])
        book.update(self.con, "work_days", w["uid"], {"wage": 600})

    def test_a_rate_left_from_another_currency_never_touches_a_bill_in_the_farms_own(self):
        self.assertEqual(currency.to_base(self.con, 500, "INR", "2026-12-01", {"rate": 84.0, "rate_to": "INR"}, "INR"), 500)

    def test_a_bill_a_register_makes_is_changed_there(self):
        w = self.add("work_days", day="2026-12-01", person="Asha", days=1, wage=500)
        line = self.bills()[0]
        self.assertEqual(line["made_by"], "Work and labour")
        with self.assertRaisesRegex(ValueError, "Work and labour"):
            expenses.farmer_update(self.con, line["uid"], {"amount": 700})
        with self.assertRaisesRegex(ValueError, "Work and labour"):
            expenses.farmer_remove(self.con, line["uid"])
        # what the register doesn't keep can still be said, and the form sends the rest unchanged
        self.assertEqual(expenses.farmer_update(self.con, line["uid"], dict(line, crop="Pepper"))["crop"], "Pepper")
        book.remove(self.con, "work_days", w["uid"])
        self.assertEqual(self.bills(), [])

    def test_a_machines_repair_bill_is_a_bill_of_its_own(self):
        p = self.add("assets", name="Pump", kind="pump", bought_on="2026-01-01", cost=1000)
        r = expenses.add(self.con, {"day": "2026-02-01", "amount": 50, "category": "Repairs", "what": "Seal", "attrs": {"asset_uid": p["uid"]}})
        self.assertIsNone(r["made_by"])
        self.assertEqual(expenses.farmer_remove(self.con, r["uid"]), {"deleted": r["uid"]})

    def test_old_bills_keep_the_currency_they_were_paid_in(self):
        w = self.add("work_days", day="2026-12-01", person="Asha", days=1, wage=500)
        currency.save_settings(self.con, {"base": "USD", "display": "USD"})
        book.update(self.con, "work_days", w["uid"], {"notes": "by the gate"})
        self.assertEqual(self.bills()[0]["currency"], "INR")

    def test_a_days_pay_on_two_blocks_is_halved_between_them(self):
        self.add("work_days", day="2026-12-01", person="Asha", days=1, wage=600, attrs={"areas": ["blockA", "blockB"]})
        p = farmwork.profit(self.con, "2026-01-01", "2026-12-31", False, T)
        self.assertEqual({b["name"]: b["labour"] for b in p["blocks"]}, {"blockA": 300, "blockB": 300})

    def test_a_machine_wears_only_while_it_is_there(self):
        self.add("assets", name="Pump", kind="pump", bought_on="2026-07-01", cost=3652.5, life_years=1)
        wear = lambda a, b: farmwork.profit(self.con, a, b, False, T)["depreciation"]  # noqa: E731
        self.assertEqual(wear("2025-01-01", "2025-12-31"), 0)
        self.assertEqual(wear("2028-01-01", "2028-12-31"), 0)
        self.assertAlmostEqual(wear("2026-07-01", "2026-07-10"), 100, delta=0.5)

    def test_taxes_planned_for_are_counted(self):
        b = self.add("budgets", name="2026", first="2026-01-01", last="2026-12-31", spend={"Taxes": 1000})
        expenses.add(self.con, {"day": "2026-03-01", "amount": 400, "category": "Taxes", "what": "Land tax"})
        rows = farmwork.budget(self.con, b["uid"], T)["budget"]["spend_rows"]
        self.assertEqual([r["actual"] for r in rows if r["category"] == "Taxes"], [400])

    def test_rupee_starter_prices_are_only_for_farms_that_use_rupees(self):
        self.assertTrue(currency.info(self.con)["fresh"])
        self.assertEqual(expenses.farm_costs(self.con, "2026-12-09")["costs"]["harvest"]["value"], 80000)
        currency.save_settings(self.con, {"base": "USD", "display": "USD"})
        c = expenses.farm_costs(self.con, "2026-12-09")
        self.assertEqual((c["costs"]["harvest"]["value"], c["facts"]["survey"], c["facts"]["sprays"]), (0, 0, 6))
        self.assertFalse(currency.info(self.con)["fresh"])

    def test_a_farm_with_a_bill_keeps_its_currency(self):
        expenses.add(self.con, {"day": "2026-03-01", "amount": 400, "category": "Taxes", "what": "Land tax"})
        self.assertFalse(currency.info(self.con)["fresh"])

    # ------------------------------------------------------------ work
    def test_a_day_saved_without_pay_stays_so_when_ticked_paid(self):
        w = self.add("workers", name="Asha")
        d = self.add("work_days", day="2026-12-01", worker_uid=w["uid"], days=1)
        self.assertIsNone(d["wage"])
        book.update(self.con, "workers", w["uid"], {"day_wage": 500})
        same = {"day": "2026-12-01", "worker_uid": w["uid"], "days": 1, "wage": None}
        self.assertIsNone(book.update(self.con, "work_days", d["uid"], dict(same, paid=1))["wage"])
        self.assertEqual(book.update(self.con, "work_days", d["uid"], dict(same, days=0.5))["wage"], 250)

    def test_no_day_wage_means_no_usual_pay(self):
        w = self.add("workers", name="Asha", day_wage=500)
        book.update(self.con, "workers", w["uid"], {"day_wage": None})
        self.assertIsNone(self.add("work_days", day="2027-01-01", worker_uid=w["uid"], days=1)["wage"])

    def test_the_day_a_wage_began_can_be_put_right(self):
        w = self.add("workers", name="Asha", day_wage=400, attrs={"rate_from": "2026-01-01"})
        book.update(self.con, "workers", w["uid"], {"day_wage": 500, "attrs": {"rate_from": "2026-12-01"}})
        book.update(self.con, "workers", w["uid"], {"day_wage": 500, "attrs": {"rate_from": "2026-11-01"}})
        now = book.one(self.con, "workers", w["uid"])
        self.assertEqual([book.wage_on(now, d) for d in ("2026-10-15", "2026-11-15")], [400, 500])

    # ------------------------------------------------------------ stock, compost, animals, harvests
    def test_stock_used_on_the_day_it_was_counted(self):
        i = self.add("stock_items", name="Neem cake", unit="kg")
        have = lambda: farmwork.stock(self.con, T)["items"][0]["have"]  # noqa: E731
        self.add("stock_moves", item_uid=i["uid"], day="2026-12-01", qty=10, why="used")
        self.add("stock_moves", item_uid=i["uid"], day="2026-12-01", qty=50, why="counted")
        self.assertEqual(have(), 50)
        self.add("stock_moves", item_uid=i["uid"], day="2026-12-01", qty=5, why="used")
        self.assertEqual(have(), 45)

    def test_a_deleted_batch_gives_back_what_its_work_took(self):
        i = self.add("stock_items", name="Dung", unit="kg")
        self.add("stock_moves", item_uid=i["uid"], day="2026-12-01", qty=50, why="counted")
        b = self.add("compost_batches", kind="solid", started_on="2026-12-02", stock_uid=i["uid"])
        self.add("compost_logs", batch_uid=b["uid"], day="2026-12-03", what="applied", qty=20)
        self.assertEqual(farmwork.stock(self.con, T)["items"][0]["have"], 30)
        book.remove(self.con, "compost_batches", b["uid"])
        self.assertEqual(farmwork.stock(self.con, T)["items"][0]["have"], 50)
        self.assertEqual(book.rows(self.con, "compost_logs"), [])

    def test_a_count_and_a_loss_on_one_day_go_in_the_order_written(self):
        g = self.add("animal_groups", name="Hens", kind="poultry", started_on="2026-01-01", started_count=10)
        for what, n in (("died", 2), ("counted", 8), ("killed", 1)):
            self.add("animal_events", group_uid=g["uid"], day="2026-12-01", what=what, count=n)
        self.assertEqual(animals.animals(self.con, T)["groups"][0]["now"], 7)

    def test_bell_pepper_is_not_black_pepper(self):
        self.assertNotEqual(harvestwhy.profile("Bell pepper")[1]["name"], "Pepper")
        for c in ("Pepper", "Black pepper", "Green pepper"):
            self.assertEqual(harvestwhy.profile(c)[1]["name"], "Pepper")

    def test_a_missing_box_is_asked_for_in_plain_words(self):
        with self.assertRaisesRegex(ValueError, "where it comes from is needed"):
            self.add("water_links", carries="water")

    # ------------------------------------------------------------ to-dos
    def test_words_that_only_look_like_days(self):
        for text in ("plant sunflower", "buy 10 marigold", "collect money from Ravi", "every monsoon clean trench",
                     "Prune Mango #12", "dry chilli in the sun"):
            p = tasks.parse(text, T)
            self.assertEqual((p["title"], p.get("due"), p.get("repeat"), p.get("list")), (text, None, None, None), text)
        self.assertEqual(tasks.parse("weed sunday", T)["due"], "2026-12-13")
        self.assertEqual(tasks.parse("weed 10 mar", T)["due"], "2027-03-10")
        self.assertEqual(tasks.parse("weed March 10", T)["due"], "2027-03-10")
        self.assertEqual(tasks.parse("water every tuesday", T)["repeat"], "weekly")
        self.assertEqual(tasks.parse("water every 3 days #garden", T)["list"], "garden")

    def test_a_task_on_the_31st_stays_there(self):
        t = tasks.add(self.con, {"title": "Pay rent", "due": "2027-01-31", "repeat": "monthly"}, dt.date(2027, 1, 1))
        seen = []
        for _ in range(3):
            tasks.done(self.con, t["uid"], False, dt.date(2027, 1, 1))
            t = next(x for x in tasks.listing(self.con)["tasks"] if x["title"] == "Pay rent" and not x.get("done_at"))
            seen.append(t["due"])
        self.assertEqual(seen, ["2027-02-28", "2027-03-31", "2027-04-30"])

    def test_a_very_long_list_name_makes_one_list(self):
        name = "x" * 90
        for _ in range(2):
            tasks.add(self.con, {"text": "weed #" + name}, T)
        self.assertEqual(sum(1 for x in tasks.lists(self.con) if x["name"].lower().startswith("xxx")), 1)

    # ------------------------------------------------------------ the farm's clock
    @unittest.skipUnless(hasattr(__import__("time"), "tzset"), "Windows keeps the computer's own clock")
    def test_the_program_takes_the_farms_clock(self):
        # in a program of its own: the clock is the whole program's
        for zone, says in (("Asia/Kolkata", "+0530"), ("+05:30", "+0530"), ("-07:00", "-0700"), (None, "+0530")):
            self.con.execute("DELETE FROM farm_meta WHERE key='timezone'")
            if zone:
                self.con.execute("INSERT INTO farm_meta VALUES ('timezone', ?)", (zone,))
            self.con.commit()
            out = subprocess.run([sys.executable, "-c", "import sqlite3,sys,time\nfrom farmstories.counts import use_farm_clock\n"
                                  "use_farm_clock(sqlite3.connect(sys.argv[1]))\nprint(time.strftime('%z'))", self.path],
                                 capture_output=True, text=True, env=dict(os.environ, TZ="UTC"))
            self.assertEqual(out.stdout.strip(), says, "%s %s" % (zone, out.stderr))


if __name__ == "__main__":
    unittest.main()
