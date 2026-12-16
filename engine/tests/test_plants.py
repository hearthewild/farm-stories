"""Changing a plant from the desktop: details kept in its story, heights kept for its growth chart, moments taken out."""
import json
import os
import sqlite3
import tempfile
import unittest
import urllib.error
import urllib.request

from farmstories.importers.qgis_gpkg import import_gpkg
from tests.helpers import serve
from tests.test_import import build_source

CODE = "1234-5678-9012"


class PlantEditTest(unittest.TestCase):
    def setUp(self):
        # the engine may still be writing in the background when a test ends: don't fail the clean-up over it
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, self.farm, "Test farm")
        self.srv = serve(self.farm)   # no background jobs: a test never reaches the internet
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]
        self.uid = self.q("SELECT uid FROM plantings WHERE label='Black Pepper' AND number=2")[0][0]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, method=method)
        r.add_header("X-Farm-Code", CODE)
        r.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as ex:
            return ex.code, json.loads(ex.read() or b"{}")

    def q(self, sql, *a):
        import sqlite3
        con = sqlite3.connect(self.farm)
        try:
            return con.execute(sql, a).fetchall()
        finally:
            con.close()

    def story(self):
        st, all_ = self.req("GET", "/farm/all.json")
        self.assertEqual(st, 200)
        return all_["plantings.json"][self.uid]

    def test_details_change_and_story_keeps_before_and_after(self):
        st, r = self.req("PUT", "/plants/" + self.uid, {"planted_on": "2021-07-01", "source": "Cutting from a neighbour",
                                                        "notes": "On the bund", "variety": "Panniyur 1"})
        self.assertEqual(st, 200)
        self.assertEqual(sorted(r["changed"]), ["notes", "planted_on", "source", "variety"])
        self.assertEqual(self.q("SELECT planted_on, source, notes, variety FROM plantings WHERE uid=?", self.uid),
                         [("2021-07-01", "Cutting from a neighbour", "On the bund", "Panniyur 1")])
        ch = [e for e in self.story()["events"] if e["kind"] == "changed"]
        self.assertEqual(len(ch), 1)
        self.assertEqual(ch[0]["attrs"]["changes"]["source"][1], "Cutting from a neighbour")
        # The same values again change nothing and add nothing to its story.
        st, r = self.req("PUT", "/plants/" + self.uid, {"planted_on": "2021-07-01"})
        self.assertEqual(r["changed"], [])
        self.assertEqual(len([e for e in self.story()["events"] if e["kind"] == "changed"]), 1)

    def test_a_planted_day_put_right_moves_the_planting_in_its_story(self):
        uid, p = next((u, p) for u, p in self.req("GET", "/farm/all.json")[1]["plantings.json"].items()
                      if p["status"] == "alive" and any(e["kind"] == "planted" for e in p["events"]))
        self.assertEqual(self.req("PUT", "/plants/" + uid, {"planted_on": "2019-05-14"})[0], 200)
        ev = self.req("GET", "/farm/all.json")[1]["plantings.json"][uid]["events"]
        self.assertIn("2019-05-14", [e["at"][:10] for e in ev if e["kind"] == "planted"])
        self.assertEqual([e["at"] for e in ev], sorted(e["at"] for e in ev))

    def test_the_farms_unit_for_lengths_reaches_the_phones(self):
        self.assertNotIn("length", self.req("GET", "/farm/all.json")[1])
        self.assertEqual(self.req("PUT", "/farm/units", {"length": "ft"})[0], 200)
        self.assertEqual(self.req("PUT", "/farm/units", {"length": "yards"})[0], 400)
        self.assertEqual(self.req("GET", "/farm/all.json")[1]["length"], "ft")

    def test_moving_a_plant_leaves_its_neighbour_on_the_old_spot(self):
        put = lambda uid, lat: self.req("PUT", "/plants/%s" % uid, {"move": {"lon": 75.9, "lat": lat, "how": "tapped"}})
        self.assertEqual(put(self.uid, 12.4)[0], 200)
        spot = self.q("SELECT spot_uid FROM plantings WHERE uid=?", self.uid)[0][0]
        other, climber = [r[0] for r in self.q("SELECT uid FROM plantings WHERE uid<>? AND deleted_at IS NULL ORDER BY uid LIMIT 2", self.uid)]
        con = sqlite3.connect(self.farm)
        con.execute("UPDATE plantings SET spot_uid=?, support_uid=NULL WHERE uid=?", (spot, other))
        con.execute("UPDATE plantings SET spot_uid=?, support_uid=? WHERE uid=?", (spot, self.uid, climber))
        con.commit()
        con.close()
        out = put(self.uid, 12.4001)[1]
        self.assertEqual(out["changes"]["place"], [None, "moved 11 m north"])
        at = dict(self.q("SELECT uid, spot_uid FROM plantings"))
        self.assertEqual(at[other], spot)
        self.assertNotEqual(at[self.uid], spot)
        self.assertEqual(at[climber], at[self.uid])          # what climbs on it goes with it
        self.assertEqual(put(self.uid, 12.4001)[1]["changed"], [])   # already there
        self.assertEqual(put(self.uid, 95)[0], 400)

    def test_a_plant_with_no_place_is_put_on_the_map(self):
        c = sqlite3.connect(self.farm)
        c.execute("UPDATE plantings SET spot_uid=NULL, attrs=? WHERE uid=?", (json.dumps({"check": 1}), self.uid))
        c.commit(); c.close()
        st, out = self.req("PUT", "/plants/%s" % self.uid, {"place": {"lon": 75.9, "lat": 12.4, "accuracy_m": 5, "spot_uid": "s-placed-0001"}})
        self.assertEqual(st, 200, out)
        self.assertIn("place", out["changed"])
        self.assertIn("checked", out["changed"])   # one still to check on the ground: found there
        spot, attrs = self.q("SELECT spot_uid, attrs FROM plantings WHERE uid=?", self.uid)[0]
        self.assertEqual(spot, "s-placed-0001")
        self.assertNotIn('"check"', attrs)
        self.assertEqual(self.q("SELECT layer FROM spots WHERE uid=?", spot)[0][0], "plant_spot")
        # sent again (a phone's outbox): nothing more; somewhere else: it is already on the map
        self.assertEqual(self.req("PUT", "/plants/%s" % self.uid, {"place": {"lon": 75.9, "lat": 12.4, "spot_uid": "s-placed-0001"}})[0], 200)
        self.assertEqual(self.req("PUT", "/plants/%s" % self.uid, {"place": {"lon": 75.8, "lat": 12.3}})[0], 400)
        self.assertEqual(self.q("SELECT count(*) FROM spots WHERE uid LIKE 's-placed%'")[0][0], 1)

    def test_kind_change_relabels(self):
        st, r = self.req("PUT", "/plants/" + self.uid, {"kind": "Banana"})
        self.assertEqual(st, 200)
        self.assertEqual((r["label"], r["number"]), ("Banana", 1))  # its name and number follow its new kind
        self.assertEqual(self.q("SELECT sp.common_name FROM plantings p JOIN species sp ON sp.uid=p.species_uid WHERE p.uid=?",
                                self.uid), [("Banana",)])

    def test_two_kinds_of_one_plant_merge_and_undo_puts_them_back(self):
        # a second kind for the same plant, as an import or a phone can leave: "Pepper" beside "Black Pepper"
        con = sqlite3.connect(self.farm)
        con.execute("INSERT INTO species (uid, scientific_name, common_name, attrs, created_at, updated_at) "
                    "VALUES ('dup-pepper-kind-0001', 'Piper nigrum', 'Pepper', '{\"source\": \"phone\"}', "
                    "'2025-01-01', '2025-01-01')")
        con.execute("UPDATE plantings SET species_uid='dup-pepper-kind-0001', label='Pepper', number=1 WHERE uid=?",
                    (self.uid,))
        con.commit()
        con.close()
        keep = self.q("SELECT species_uid FROM plantings WHERE label='Black Pepper' AND deleted_at IS NULL")[0][0]
        top = self.q("SELECT MAX(number) FROM plantings WHERE species_uid=?", keep)[0][0]
        before = sorted(self.q("SELECT uid, number FROM plantings WHERE species_uid=?", keep))
        st, r = self.req("POST", "/plants/kinds/merge", {"keep": "Black Pepper", "drop": "Pepper", "name": "Pepper"})
        self.assertEqual(st, 200, r)
        self.assertEqual((r["kind"], r["merged"]), ("Pepper", "Pepper"))
        # the moved plant is numbered after the kept kind's own, and its story says what it was called
        self.assertEqual(r["moved"], [{"uid": self.uid, "was": "Pepper #1", "now": "Pepper #%d" % (top + 1)}])
        self.assertEqual(self.q("SELECT species_uid, label, number FROM plantings WHERE uid=?", self.uid),
                         [(keep, "Pepper", top + 1)])
        ch = [e for e in self.story()["events"] if e["kind"] == "changed"]
        self.assertEqual(ch[-1]["attrs"]["changes"]["label"], ["Pepper #1", "Pepper #%d" % (top + 1)])
        # the kept kind's own plants take the new name and keep their numbers
        self.assertEqual(sorted(self.q("SELECT uid, number FROM plantings WHERE species_uid=? AND uid<>?", keep,
                                       self.uid)), before)
        self.assertEqual({x for (x,) in self.q("SELECT label FROM plantings WHERE species_uid=?", keep)}, {"Pepper"})
        sp = self.q("SELECT common_name, attrs FROM species WHERE uid=?", keep)[0]
        self.assertEqual(sp[0], "Pepper")
        self.assertIn("Black Pepper", json.loads(sp[1])["also"])
        gone = self.q("SELECT deleted_at IS NOT NULL, attrs FROM species WHERE uid='dup-pepper-kind-0001'")[0]
        self.assertEqual((gone[0], json.loads(gone[1])["merged_into"]), (1, keep))
        # typing the old name still finds the kind
        st, k = self.req("GET", "/plants/kinds")
        self.assertEqual([x["growing"] for x in k["kinds"] if x["name"] == "Pepper"], [len(before) + 1])
        # one undo puts both kinds back as they were
        st, u = self.req("POST", "/changes/undo")
        self.assertEqual(st, 200, u)
        self.assertEqual(self.q("SELECT species_uid, label, number FROM plantings WHERE uid=?", self.uid),
                         [("dup-pepper-kind-0001", "Pepper", 1)])
        self.assertEqual(self.q("SELECT common_name, deleted_at FROM species WHERE uid=?", keep), [("Black Pepper", None)])
        self.assertEqual(self.q("SELECT deleted_at FROM species WHERE uid='dup-pepper-kind-0001'"), [(None,)])

    def test_merging_a_kind_with_itself_or_an_unknown_kind_is_refused(self):
        self.assertEqual(self.req("POST", "/plants/kinds/merge", {"keep": "Black Pepper", "drop": "black pepper"})[0], 400)
        self.assertEqual(self.req("POST", "/plants/kinds/merge", {"keep": "Black Pepper", "drop": "Nothing"})[0], 400)

    def test_marked_dead_is_a_died_moment(self):
        st, r = self.req("PUT", "/plants/" + self.uid, {"status": "dead", "end_reason": "Termites"})
        self.assertEqual(st, 200)
        row = self.q("SELECT status, ended_on IS NOT NULL, end_reason FROM plantings WHERE uid=?", self.uid)
        self.assertEqual(row, [("dead", 1, "Termites")])
        kinds = [e["kind"] for e in self.story()["events"]]
        self.assertIn("died", kinds)
        self.assertNotIn("changed", kinds)
        # Back to alive clears the day it ended.
        self.req("PUT", "/plants/" + self.uid, {"status": "alive"})
        self.assertEqual(self.q("SELECT status, ended_on FROM plantings WHERE uid=?", self.uid), [("alive", None)])

    def test_bad_details_refused(self):
        self.assertEqual(self.req("PUT", "/plants/" + self.uid, {"planted_on": "1 June"})[0], 400)
        self.assertEqual(self.req("PUT", "/plants/" + self.uid, {"status": "sleeping"})[0], 400)
        self.assertEqual(self.req("PUT", "/plants/" + self.uid, {"planted_on": "2025-01-01", "status": "dead",
                                                                 "ended_on": "2024-01-01"})[0], 400)
        self.assertEqual(self.req("PUT", "/plants/nosuchplant00", {"notes": "x"})[0], 404)

    def test_a_height_can_say_how_the_plant_looks(self):
        evs = [{"uid": "hl%012d" % i, "at": "2026-0%d-01T08:00:00Z" % i, "kind": "measured", "subject_uid": self.uid,
                "height_m": 1.0 + i / 10, "health": hl, "notes": "look"} for i, hl in ((7, "Stressed"), (8, "wilting"))]
        st, _ = self.req("POST", "/sync/events", {"device_uid": "desk", "events": evs})
        self.assertEqual(st, 200)
        got = [e["attrs"].get("health_status") for e in self.story()["events"] if e["notes"] == "look"]
        self.assertEqual(got, ["Stressed", None])  # only the two words QGIS used are kept

    def test_qgis_fields_reach_the_story(self):
        with sqlite3.connect(self.farm) as c:
            c.execute("UPDATE plantings SET count=3, attrs=? WHERE uid=?",
                      (json.dumps({"bf_shade_species": "Yes", "functions": ["nitrogen_fixer"]}), self.uid))
        s = self.story()
        self.assertEqual((s["count"], s["shade_tree"], s["functions"]), (3, True, ["nitrogen_fixer"]))

    def test_a_plant_only_farmos_knew_is_checked_on_the_ground(self):
        other = self.q("SELECT uid FROM plantings WHERE uid<>? AND deleted_at IS NULL AND spot_uid IS NOT NULL", self.uid)[0][0]
        with sqlite3.connect(self.farm) as c:
            for u in (self.uid, other):
                c.execute("UPDATE plantings SET attrs=? WHERE uid=?", (json.dumps({"from": "farmOS", "check": True}), u))
        st, all_ = self.req("GET", "/farm/all.json")
        self.assertTrue(all_["plantings.json"][self.uid]["to_check"])
        spot = [f for f in all_["spots.geojson"]["features"] if f["properties"].get("planting_uid") == self.uid][0]
        self.assertTrue(spot["properties"]["to_check"])
        self.assertTrue(spot["properties"]["attention"].startswith("From farmOS"))
        st, r = self.req("PUT", "/plants/%s" % self.uid, {"checked": "here"})
        self.assertEqual(st, 200)
        s = self.story()
        self.assertFalse(s["to_check"])
        self.assertEqual(s["status"], "alive")
        self.assertEqual(s["events"][-1]["notes"], "Checked on the ground: still there")
        st, r = self.req("PUT", "/plants/%s" % other, {"checked": "gone"})
        st, all_ = self.req("GET", "/farm/all.json")
        g = all_["plantings.json"][other]
        self.assertEqual((g["status"], g["to_check"]), ("removed", False))
        self.assertTrue(g["end_reason"].startswith("Not found on the ground"))
        self.assertEqual([e["kind"] for e in g["events"]][-1:], ["observation"])
        st, r = self.req("PUT", "/plants/%s" % self.uid, {"checked": "maybe"})
        self.assertEqual(st, 400)

    def test_heights_are_all_kept_and_one_can_be_taken_out(self):
        evs = [{"uid": "ht%012d" % i, "at": "202%d-06-01T08:00:00Z" % i, "kind": "measured", "subject_uid": self.uid,
                "height_m": h, "notes": "tape"} for i, h in ((3, 0.6), (4, 1.25), (5, 2.1))]
        st, r = self.req("POST", "/sync/events", {"device_uid": "desk", "events": evs})
        self.assertEqual(st, 200)
        mine = lambda: [e["attrs"]["height_m"] for e in self.story()["events"] if e["kind"] == "measured" and e["notes"] == "tape"]
        self.assertEqual(mine(), [0.6, 1.25, 2.1])
        # The map's crown uses the newest height of all.
        newest = max((e for e in self.story()["events"] if e["kind"] == "measured"), key=lambda e: e["at"])
        st, all_ = self.req("GET", "/farm/all.json")
        spot = [f for f in all_["spots.geojson"]["features"] if f["properties"].get("last_planting_uid") == self.uid]
        self.assertEqual(spot[0]["properties"].get("height_m"), newest["attrs"]["height_m"])
        st, r = self.req("DELETE", "/plants/%s/moments/%s" % (self.uid, "ht000000000004"))
        self.assertEqual(st, 200)
        self.assertEqual(mine(), [0.6, 2.1])
        self.assertEqual(self.q("SELECT deleted_at IS NOT NULL FROM events WHERE uid='ht000000000004'"), [(1,)])

    def test_heights_checked(self):
        for h in (0, -1, 200, "tall", None):
            ev = {"uid": "hx000000000001", "kind": "measured", "subject_uid": self.uid, "height_m": h}
            self.assertEqual(self.req("POST", "/sync/events", {"events": [ev]})[0], 400, h)

    def test_planting_and_imported_moments_stay(self):
        planted = self.q("SELECT uid FROM events WHERE subject_uid=? AND kind='planted'", self.uid)
        if planted:
            self.assertEqual(self.req("DELETE", "/plants/%s/moments/%s" % (self.uid, planted[0][0]))[0], 400)
        self.assertEqual(self.req("DELETE", "/plants/%s/moments/%s" % (self.uid, "nosuchmoment0"))[0], 404)


if __name__ == "__main__":
    unittest.main()


class PlantDetailsTest(PlantEditTest):
    """Every detail can change; plants are numbered within their kind; new plants follow the farm's rules."""

    def oak(self):
        return self.q("SELECT uid FROM plantings WHERE label='Silver Oak' AND number=1")[0][0]

    def test_every_detail_can_change_and_a_name_can_go(self):
        # QGIS had it as stressed: "alive" with a healthy look is a new moment; "stressed" is another
        st, r = self.req("PUT", "/plants/" + self.uid, {"status": "alive", "health": "Healthy"})
        self.assertEqual(r["changed"], ["health"])
        self.assertEqual(self.story()["events"][-1]["notes"], "Looks healthy")
        st, r = self.req("PUT", "/plants/" + self.uid, {"nickname": "Kaali", "number": 7, "count": 3,
                                                       "status": "stressed", "shade_tree": True,
                                                       "functions": ["nitrogen_fixer"], "mother": ""})
        self.assertEqual(st, 200, r)
        row = self.q("SELECT nickname, number, count, status, mother_uid, attrs FROM plantings WHERE uid=?", self.uid)[0]
        self.assertEqual(row[:5], ("Kaali", 7, 3, "alive", None))
        a = json.loads(row[5])
        self.assertEqual((a["bf_shade_species"], a["functions"]), ("Yes", ["nitrogen_fixer"]))
        looks = [e for e in self.story()["events"] if e["attrs"].get("health_status")]
        self.assertEqual((looks[-1]["attrs"]["health_status"], looks[-1]["notes"]), ("Stressed", "Looks stressed"))
        self.assertEqual(self.req("PUT", "/plants/" + self.uid, {"nickname": ""})[1]["changed"], ["nickname"])
        self.assertEqual(self.q("SELECT nickname FROM plantings WHERE uid=?", self.uid), [(None,)])
        # the same look again adds nothing
        self.assertEqual(self.req("PUT", "/plants/" + self.uid, {"status": "stressed"})[1]["changed"], [])

    def test_a_number_belongs_to_one_plant_of_its_kind(self):
        st, r = self.req("PUT", "/plants/" + self.uid, {"number": 1})
        self.assertEqual(st, 400)
        self.assertIn("Black Pepper #1 is already another plant", r["error"])
        self.assertEqual(self.req("PUT", "/plants/" + self.uid, {"count": 0})[0], 400)

    def test_layer_type_and_native_belong_to_the_kind(self):
        st, r = self.req("PUT", "/plants/" + self.uid, {"layer": "Understory", "form": "Shrub", "native": "Verify"})
        self.assertEqual(st, 200, r)
        self.assertEqual(self.q("SELECT sp.canopy_layer, sp.growth_form, sp.native_status FROM plantings p "
                                "JOIN species sp ON sp.uid=p.species_uid WHERE p.uid=?", self.uid),
                         [("Understory", "Shrub", "Verify")])
        self.assertEqual(self.req("PUT", "/plants/" + self.uid, {"layer": "Sky"})[0], 400)

    def test_the_tree_it_climbs_can_change(self):
        self.assertEqual(self.req("PUT", "/plants/" + self.uid, {"support": ""})[0], 200)
        self.assertEqual(self.q("SELECT support_uid FROM plantings WHERE uid=?", self.uid), [(None,)])
        self.assertEqual(self.req("PUT", "/plants/" + self.uid, {"support": self.oak()})[0], 200)
        self.assertEqual(self.req("PUT", "/plants/" + self.uid, {"support": self.uid})[0], 400)
        self.assertEqual(self.story()["support"], "Silver Oak #1")

    def test_a_plant_added_by_mistake_is_deleted_and_undo_brings_it_back(self):
        st, r = self.req("DELETE", "/plants/" + self.oak())
        self.assertEqual(st, 400)  # a pepper climbs it
        self.assertIn("climb", r["error"])
        st, r = self.req("DELETE", "/plants/" + self.uid)
        self.assertEqual((st, r["name"]), (200, "Black Pepper #2"))
        self.assertNotIn(self.uid, self.req("GET", "/farm/all.json")[1]["plantings.json"])
        self.assertEqual(self.req("POST", "/changes/undo")[0], 200)
        self.assertIn(self.uid, self.req("GET", "/farm/all.json")[1]["plantings.json"])

    def test_new_plants_are_numbered_and_a_climber_goes_up_the_nearest_tree(self):
        oak_at = (76.005, 12.005)
        st, r = self.req("POST", "/map/plant", {"species": "pepper", "lon": oak_at[0] + 0.00001, "lat": oak_at[1],
                                                "planted_on": "2026-12-01", "height_m": 0.4})
        self.assertEqual(st, 200, r)
        # "pepper" is the farm's Black Pepper (the plant list knows the name); the next number; up the oak
        self.assertEqual((r["label"], r["number"], r["support_uid"]), ("Black Pepper", 3, self.oak()))
        self.assertEqual(self.q("SELECT count(*) FROM species WHERE lower(common_name) LIKE '%pepper%'"), [(1,)])
        self.assertEqual(self.q("SELECT kind, json_extract(attrs, '$.height_m') FROM events WHERE subject_uid=? "
                                "AND kind='measured'", r["planting_uid"]), [("measured", 0.4)])
        st, r = self.req("POST", "/map/plant", {"species": "halasu", "lon": 76.01, "lat": 12.01})
        self.assertEqual((r["label"], r["number"], r["support_uid"]), ("Jackfruit", 1, None))
        self.assertEqual(self.q("SELECT scientific_name, growth_form, canopy_layer, native_status FROM species "
                                "WHERE common_name='Jackfruit'"), [("Artocarpus heterophyllus", "Tree", "Canopy", "Native")])
        near = self.req("GET", "/plants/near?lon=%s&lat=%s" % (oak_at[0], oak_at[1]))[1]["plants"]
        self.assertEqual(near[0]["name"], "Silver Oak #1")  # trees only: the peppers aren't offered as supports

    def test_the_register_and_the_kinds_to_pick_from(self):
        reg = self.req("GET", "/plants/register")[1]
        names = [(p["kind"], p["number"]) for p in reg["plants"]]
        self.assertIn(("Black Pepper", 2), names)
        self.assertFalse([p for p in reg["plants"] if "Rare" in (p["kind"] or "")])  # threatened: never listed
        kinds = self.req("GET", "/plants/kinds")[1]
        first = kinds["kinds"][0]
        self.assertTrue(first["on_farm"])
        jack = [k for k in kinds["kinds"] if k["name"] == "Jackfruit"][0]
        self.assertEqual((jack["layer"], jack["native"], jack["on_farm"]), ("Canopy", "Native", False))
        self.assertIn("Ground cover", kinds["layers"])

    def test_an_older_farm_file_has_its_names_split_from_their_numbers(self):
        from farmstories import schema
        con = sqlite3.connect(self.farm)
        con.execute("DROP TRIGGER plantings_number")
        con.execute("UPDATE plantings SET label=label || ' ' || number, number=NULL WHERE label LIKE 'Silver Oak%'")
        con.execute("UPDATE plantings SET label='Black Pepper 1', number=NULL WHERE label='Black Pepper'")  # both "1"
        con.execute("UPDATE farm_meta SET value='9' WHERE key='schema_version'")
        con.commit()
        self.assertTrue(schema.upgrade(con))
        rows = self.q("SELECT label, number FROM plantings WHERE label IN ('Silver Oak', 'Black Pepper') ORDER BY label, number")
        self.assertEqual(rows, [("Black Pepper", 1), ("Black Pepper", 2), ("Silver Oak", 1)])  # the second "1" moved on
        con.close()


    def test_merging_a_threatened_kind_keeps_it_private(self):
        con = sqlite3.connect(self.farm)
        con.execute("INSERT INTO species (uid, common_name, sensitive, created_at, updated_at) VALUES "
                    "('dup-pepper-kind-0001', 'Pepper', 1, '2025-01-01', '2025-01-01')")
        con.commit()
        con.close()
        st, r = self.req("POST", "/plants/kinds/merge", {"keep": "Black Pepper", "drop": "Pepper"})
        self.assertEqual(st, 200, r)
        self.assertEqual(self.q("SELECT DISTINCT s.sensitive FROM species s JOIN plantings p ON p.species_uid=s.uid WHERE p.uid=?", self.uid), [(1,)])

    def test_deleting_a_plant_put_out_from_the_nursery_gives_it_back_to_its_batch(self):
        con = sqlite3.connect(self.farm)
        con.execute("INSERT INTO nursery_batches (uid, created_at, updated_at, crop, started_count, alive_count, planted_count, status) "
                    "VALUES ('batch-000001', '2025-01-01', '2025-01-01', 'Black Pepper', 12, 10, 10, 'planted')")
        con.execute("UPDATE plantings SET count=4, attrs='{\"nursery_uid\": \"batch-000001\"}' WHERE uid=?", (self.uid,))
        con.commit()
        con.close()
        self.assertEqual(self.req("DELETE", "/plants/" + self.uid)[0], 200)
        n, status, at = self.q("SELECT planted_count, status, updated_at FROM nursery_batches WHERE uid='batch-000001'")[0]
        self.assertEqual((n, status), (6, "ready"))
        self.assertGreater(at, "2025-01-01")
        self.assertEqual(self.req("POST", "/changes/undo")[0], 200)
        self.assertEqual(self.q("SELECT planted_count, status FROM nursery_batches WHERE uid='batch-000001'"), [(10, "planted")])

    def test_map_undo_steps_go_back_one_save_at_a_time(self):
        # what the map's Undo does: each step undoes its own save by number, so a second press goes further back
        def box(w):
            return {"type": "Polygon", "coordinates": [[[76.0, 10.0], [76.0 + w, 10.0], [76.0 + w, 10.001], [76.0, 10.001], [76.0, 10.0]]]}

        def width():
            return round(self.req("GET", "/map/shape/areas/area-undo-001")[1]["shape"]["geometry"]["coordinates"][0][1][0] - 76.0, 6)

        def save(w):
            st, r = self.req("POST", "/map/shapes", {"table": "areas", "uid": "area-undo-001", "layer": "bed", "geometry": box(w)})
            self.assertEqual(st, 200, r)
            return self.req("GET", "/changes?limit=1")[1]["changes"][0]["id"]
        a, b, c = save(0.001), save(0.002), save(0.003)
        self.assertEqual(len({a, b, c}), 3)
        self.assertEqual(save(0.003), c)           # nothing changed: no new change to undo
        for cid, want, w in ((c, "undo", 0.002), (b, "undo", 0.001), (b, "redo", 0.002), (c, "redo", 0.003), (c, "undo", 0.002)):
            st, r = self.req("POST", "/changes/%d/%s" % (cid, want))
            self.assertEqual((st, width()), (200, w), r)
