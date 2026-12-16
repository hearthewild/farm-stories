import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import export, gpkg, mapedit, schema, shapes


def ring(lon, lat, w, h=None):
    h = w if h is None else h
    return [[lon, lat], [lon + w, lat], [lon + w, lat + h], [lon, lat + h]]


def poly(r):
    return {"type": "Polygon", "coordinates": [r]}


class MapEditTest(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(os.path.join(tempfile.mkdtemp(), "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")
        shapes.save_shape(self.con, {"uid": "land-000001", "layer": "land", "name": "Farm", "geometry": poly(ring(76.0, 10.0, 0.002))})
        shapes.save_shape(self.con, {"uid": "plot-000001", "layer": "plot", "name": "Top", "geometry": poly(ring(76.0, 10.0, 0.002, 0.001))})

    def plant(self, uid, lon, lat, what="Mango", day="2024-06-01"):
        return shapes.plant_here(self.con, {"planting_uid": uid, "species": what, "lon": lon, "lat": lat, "planted_on": day})

    def test_split_gives_two_areas_whose_sizes_add_up_and_refiles_plants(self):
        self.plant("p-west-0001", 76.0005, 10.0005)
        self.plant("p-east-0001", 76.0015, 10.0005)
        before = shapes.measure(shapes._row(self.con, "areas", "plot-000001")["geometry"])["area_m2"]
        r = mapedit.split_area(self.con, "plot-000001", {"type": "LineString", "coordinates": [[76.0012, 9.9995], [76.0012, 10.0015]]})
        self.assertEqual(r["kept"], "plot-000001")                  # the bigger part keeps the area
        self.assertAlmostEqual(r["kept_m2"] + r["new_m2"], before, delta=1)
        self.assertGreater(r["kept_m2"], r["new_m2"])
        new = shapes._row(self.con, "areas", r["new"])
        self.assertEqual(new["layer"], "plot")
        self.assertEqual(new["name"], "Top, part 2")
        self.assertEqual(new["attrs"]["split_from"], "plot-000001")
        area = dict(self.con.execute("SELECT uid, area_uid FROM plantings").fetchall())
        self.assertEqual(area["p-west-0001"], "plot-000001")
        self.assertEqual(area["p-east-0001"], r["new"])
        self.assertEqual(mapedit.history(self.con, "areas", "plot-000001")[0]["why"], "split")

    def test_split_needs_a_line_right_across(self):
        with self.assertRaises(ValueError):    # starts inside: crosses once
            mapedit.split_area(self.con, "plot-000001", {"type": "LineString", "coordinates": [[76.001, 10.0005], [76.001, 10.002]]})
        with self.assertRaises(ValueError):    # misses it
            mapedit.split_area(self.con, "plot-000001", {"type": "LineString", "coordinates": [[76.01, 9.99], [76.01, 10.01]]})

    def test_merge_joins_touching_areas_and_can_be_put_back(self):
        shapes.save_shape(self.con, {"uid": "bed-a-00001", "layer": "bed", "name": "A", "geometry": poly(ring(76.0, 10.0, 0.0006, 0.0005))})
        shapes.save_shape(self.con, {"uid": "bed-b-00001", "layer": "bed", "name": "B", "geometry": poly(ring(76.0006, 10.0, 0.0004, 0.0005))})
        self.plant("p-in-b-0001", 76.0008, 10.0002)
        joined = poly(ring(76.0, 10.0, 0.001, 0.0005))
        with self.assertRaises(ValueError):
            mapedit.merge_areas(self.con, ["bed-a-00001", "bed-b-00001"], poly(ring(76.0, 10.0, 0.0006, 0.0005)))  # leaves B out
        r = mapedit.merge_areas(self.con, ["bed-a-00001", "bed-b-00001"], joined)
        self.assertEqual(r["kept"], "bed-a-00001")
        self.assertEqual(r["removed"], ["bed-b-00001"])
        b = shapes._row(self.con, "areas", "bed-b-00001")
        self.assertTrue(b["deleted_at"])
        self.assertEqual(b["attrs"]["merged_into"], "bed-a-00001")
        self.assertEqual(self.con.execute("SELECT area_uid FROM plantings WHERE uid='p-in-b-0001'").fetchone()[0], "bed-a-00001")
        # Put B back as it was.
        v = mapedit.history(self.con, "areas", "bed-b-00001")[0]
        self.assertTrue(v["why"].startswith("merged into"))
        back = mapedit.revert(self.con, "areas", "bed-b-00001", v["uid"])
        self.assertIsNone(back["deleted_at"])
        self.assertAlmostEqual(shapes.measure(back["geometry"])["area_m2"], v["area_m2"], delta=0.5)

    def test_every_change_keeps_a_version_and_put_back_restores_it(self):
        shapes.save_shape(self.con, {"uid": "plot-000001", "name": "Top", "geometry": poly(ring(76.0, 10.0, 0.003, 0.001)), "table": "areas"})
        shapes.save_shape(self.con, {"uid": "plot-000001", "name": "Top", "table": "areas"})      # nothing changed: no version
        shapes.save_shape(self.con, {"uid": "plot-000001", "name": "Upper", "table": "areas"})
        h = mapedit.history(self.con, "areas", "plot-000001")
        self.assertEqual([x["why"] for x in h], ["details", "reshaped"])
        first = h[-1]
        self.assertAlmostEqual(first["area_m2"], 24000, delta=1500)
        r = mapedit.revert(self.con, "areas", "plot-000001", first["uid"])
        self.assertEqual(r["name"], "Top")
        self.assertAlmostEqual(shapes.measure(r["geometry"])["area_m2"], first["area_m2"], delta=0.5)
        self.assertEqual(mapedit.history(self.con, "areas", "plot-000001")[0]["why"], "before putting back")

    def test_reshaping_an_area_refiles_only_the_plants_it_gained_or_lost(self):
        shapes.save_shape(self.con, {"uid": "grove-00001", "layer": "grove", "name": "G", "geometry": poly(ring(76.0, 10.0, 0.0005))})
        self.plant("p-inside-001", 76.0002, 10.0002)
        self.plant("p-outside-01", 76.0008, 10.0002)
        area = lambda u: self.con.execute("SELECT area_uid FROM plantings WHERE uid=?", (u,)).fetchone()[0]  # noqa: E731
        self.assertEqual(area("p-inside-001"), "grove-00001")
        self.assertEqual(area("p-outside-01"), "plot-000001")
        shapes.save_shape(self.con, {"uid": "grove-00001", "table": "areas", "geometry": poly(ring(76.0005, 10.0, 0.0006, 0.0005))})
        self.assertEqual(area("p-inside-001"), "plot-000001")      # left behind: back to the plot
        self.assertEqual(area("p-outside-01"), "grove-00001")      # now inside the smaller grove
        # An irrigation zone over it changes nothing.
        shapes.save_shape(self.con, {"layer": "irrigation_zone", "geometry": poly(ring(76.0, 10.0, 0.002, 0.001))})
        self.assertEqual(area("p-outside-01"), "grove-00001")
        # Removing the grove files its plant under the plot again.
        shapes.remove_shape(self.con, "areas", "grove-00001")
        self.assertEqual(area("p-outside-01"), "plot-000001")

    def test_moving_a_plant_moves_its_planting_to_the_area_it_lands_in(self):
        shapes.save_shape(self.con, {"uid": "grove-00001", "layer": "grove", "geometry": poly(ring(76.0, 10.0, 0.0005))})
        r = self.plant("p-mover-001", 76.0015, 10.0005)
        shapes.save_shape(self.con, {"uid": r["spot_uid"], "table": "spots", "geometry": {"type": "Point", "coordinates": [76.0002, 10.0002]}})
        self.assertEqual(self.con.execute("SELECT area_uid FROM plantings WHERE uid='p-mover-001'").fetchone()[0], "grove-00001")

    def test_area_tree_finds_parents_sizes_and_what_is_left(self):
        shapes.save_shape(self.con, {"uid": "grove-00001", "layer": "grove", "name": "G", "geometry": poly(ring(76.0, 10.0, 0.0005))})
        self.con.execute("INSERT INTO areas (uid, created_at, updated_at, layer, name, attrs) VALUES "
                         "('grove-paper1', 'x', 'x', 'grove', 'Paper grove', ?)", (json.dumps({"plot": "Top Plot"}),))
        self.plant("p-tree-0001", 76.0002, 10.0002)
        t = mapedit.area_tree(self.con)
        rows = {r["uid"]: r for r in t["areas"]}
        self.assertEqual(rows["plot-000001"]["parent"], "land-000001")
        self.assertEqual(rows["grove-00001"]["parent"], "plot-000001")
        self.assertEqual(rows["grove-paper1"]["parent"], "plot-000001")   # from its details, not drawn yet
        self.assertFalse(rows["grove-paper1"]["drawn"])
        self.assertEqual(rows["grove-00001"]["plants"], 1)
        self.assertAlmostEqual(rows["plot-000001"]["share"], 50, delta=1)
        plot = rows["plot-000001"]
        self.assertAlmostEqual(plot["free_m2"], plot["m2"] - rows["grove-00001"]["m2"], delta=1)
        self.assertEqual(t["farm"]["from"], "boundary")
        self.assertIn({"uid": "grove-paper1", "layer": "grove", "name": "Paper grove"}, t["not_drawn"])

    def test_shape_info_warns_when_outside_the_farm_or_overlapping(self):
        shapes.save_shape(self.con, {"uid": "grove-00001", "layer": "grove", "name": "G", "geometry": poly(ring(76.0, 10.0, 0.0005))})
        shapes.save_shape(self.con, {"uid": "grove-00002", "layer": "grove", "name": "H", "geometry": poly(ring(76.0003, 10.0003, 0.0005))})
        shapes.save_shape(self.con, {"uid": "grove-00003", "layer": "grove", "name": "Out", "geometry": poly(ring(76.0018, 10.0018, 0.001))})
        shapes.save_shape(self.con, {"uid": "grove-00004", "layer": "grove", "name": "Next", "geometry": poly(ring(76.0005, 10.0, 0.0005))})
        w = mapedit.shape_info(self.con, "areas", "grove-00001")["warnings"]
        self.assertEqual(len([x for x in w if "overlaps H" in x]), 1)
        self.assertFalse([x for x in w if "Next" in x])       # sharing an edge is not overlapping
        self.assertTrue([x for x in mapedit.shape_info(self.con, "areas", "grove-00003")["warnings"] if "outside" in x])
        self.assertFalse(mapedit.shape_info(self.con, "areas", "grove-00004")["warnings"][1:])

    def test_fields_per_kind_and_their_values(self):
        f = mapedit.set_fields(self.con, "plot", [{"label": "Soil"}, {"label": "Irrigated", "type": "yesno"},
                                                  {"label": "Crop", "type": "choice", "choices": ["Paddy", "Millet"]}])
        self.assertEqual([x["key"] for x in f], ["soil", "irrigated", "crop"])
        with self.assertRaises(ValueError):
            mapedit.set_fields(self.con, "plot", [{"label": "Soil"}, {"label": "soil"}])
        s = shapes.save_shape(self.con, {"uid": "plot-000001", "table": "areas", "fields": {"soil": "Red loam", "irrigated": True}})
        self.assertEqual(s["attrs"]["fields"], {"soil": "Red loam", "irrigated": True})
        s = shapes.save_shape(self.con, {"uid": "plot-000001", "table": "areas", "fields": {"soil": ""}, "planned": True})
        self.assertEqual(s["attrs"]["fields"], {"irrigated": True})
        self.assertTrue(s["attrs"]["planned"])
        self.assertEqual(mapedit.shape_info(self.con, "areas", "plot-000001")["fields"][2]["choices"], ["Paddy", "Millet"])
        self.assertEqual(mapedit.set_fields(self.con, "pond_edge", [{"label": "Depth", "type": "number", "unit": "m"}])[0]["unit"], "m")

    def test_timeline_replays_a_reshaped_area(self):
        shapes.save_shape(self.con, {"uid": "bed-a-00001", "layer": "bed", "how": "drawn", "made_on": "2025-01-01",
                                     "geometry": poly(ring(76.0, 10.0, 0.0002))})
        shapes.save_shape(self.con, {"uid": "bed-a-00001", "table": "areas", "geometry": poly(ring(76.0, 10.0, 0.0004))})
        spans = [s for s in mapedit.timeline(self.con)["spans"] if s["uid"] == "bed-a-00001"]
        self.assertEqual(len(spans), 2)
        self.assertEqual(spans[0]["from"], "2025-01-01")
        self.assertEqual(spans[0]["to"], spans[1]["from"])
        self.assertIsNone(spans[1]["to"])

    def test_crowns_grow_with_age_and_by_layer(self):
        today = dt.date(2026, 12, 9)
        young = export.crown("Canopy", "Tree", "2025-12-09", "alive", None, today)
        old = export.crown("Canopy", "Tree", "2010-01-01", "alive", None, today)
        self.assertEqual(old, (8.0, 12.0))
        self.assertLess(young[0], old[0])
        self.assertLess(export.crown("Understory", None, "2010-01-01", "alive", None, today)[0], old[0])
        self.assertEqual(export.crown(None, "Shrub", "2010-01-01", "alive", None, today), (2.0, 2.0))
        self.assertEqual(export.crown("Canopy", "Tree", "2026-01-01", "alive", 6.0, today), (4.0, 6.0))   # measured: half height
        self.assertLess(export.crown("Canopy", "Tree", None, "planned", None, today)[0], young[0] + 0.01)

    def test_map_data_gives_each_plant_its_crown_and_gone_plants_their_dates(self):
        self.plant("p-tree-0001", 76.0002, 10.0002, "Jackfruit", "2020-01-01")
        r = self.plant("p-gone-0001", 76.0004, 10.0002, "Papaya", "2021-01-01")
        self.con.execute("UPDATE plantings SET status='dead', ended_on='2023-05-05' WHERE uid='p-gone-0001'")
        feats = {f["properties"].get("last_planting_uid"): f["properties"] for f in export.build_all(self.con)["spots.geojson"]["features"]}
        self.assertGreater(feats["p-tree-0001"]["crown_m"], 0)
        self.assertEqual(feats["p-tree-0001"]["planted_year"], 2020)
        self.assertEqual(feats["p-gone-0001"]["status"], "dead")   # died: its stump stays on the map
        self.assertEqual(feats["p-gone-0001"]["until"], "2023-05-05")
        self.assertEqual(feats["p-gone-0001"]["from"], "2021-01-01")
        self.assertIsNone(feats["p-gone-0001"]["planting_uid"])
        self.assertEqual(r["spot_uid"], feats["p-gone-0001"]["uid"])
        self.con.execute("UPDATE plantings SET status='removed' WHERE uid='p-gone-0001'")
        feats = {f["properties"].get("last_planting_uid"): f["properties"] for f in export.build_all(self.con)["spots.geojson"]["features"]}
        self.assertEqual(feats["p-gone-0001"]["status"], "gone")   # taken out: gone from the map unless asked for


    def area_of(self, uid, table="plantings", col="area_uid"):
        return self.con.execute("SELECT %s FROM %s WHERE uid=?" % (col, table), (uid,)).fetchone()[0]

    def size(self, r):
        return shapes.measure(shapes.clean_geometry("areas", poly(r)))["area_m2"]

    def two_beds(self):
        """Beds A and B side by side in the plot; B holds a plant with no place of its own, a line and a smaller bed."""
        shapes.save_shape(self.con, {"uid": "bed-a-00001", "layer": "bed", "name": "A", "geometry": poly(ring(76.0, 10.0, 0.0006, 0.0005))})
        shapes.save_shape(self.con, {"uid": "bed-b-00001", "layer": "bed", "name": "B", "geometry": poly(ring(76.0006, 10.0, 0.0004, 0.0005))})
        shapes.save_shape(self.con, {"uid": "bed-in-b-01", "layer": "bed", "name": "Corner", "parent_uid": "bed-b-00001",
                                     "geometry": poly(ring(76.0007, 10.0001, 0.0001))})
        shapes.save_shape(self.con, {"uid": "line-in-b-1", "table": "lines", "layer": "pipe", "area_uid": "bed-b-00001",
                                     "geometry": {"type": "LineString", "coordinates": [[76.0007, 10.0004], [76.0009, 10.0004]]}})
        self.plant("p-nospot-01", 76.0009, 10.0002)
        self.con.execute("UPDATE plantings SET spot_uid=NULL, area_uid='bed-b-00001' WHERE uid='p-nospot-01'")
        self.con.commit()

    def links(self):
        return (self.area_of("p-nospot-01"), self.area_of("line-in-b-1", "lines"), self.area_of("bed-in-b-01", "areas", "parent_uid"))

    def test_joined_area_takes_what_was_filed_under_the_other_by_name(self):
        self.two_beds()
        r = mapedit.merge_areas(self.con, ["bed-a-00001", "bed-b-00001"], poly(ring(76.0, 10.0, 0.001, 0.0005)))
        self.assertEqual(r["kept"], "bed-a-00001")
        self.assertEqual(self.links(), ("bed-a-00001",) * 3)
        mapedit.revert(self.con, "areas", "bed-b-00001", mapedit.history(self.con, "areas", "bed-b-00001")[0]["uid"])
        self.assertEqual(self.links(), ("bed-b-00001",) * 3)

    def test_removed_area_put_back_gets_back_what_was_filed_under_it(self):
        self.two_beds()
        shapes.remove_shape(self.con, "areas", "bed-b-00001")
        self.assertIsNone(self.area_of("p-nospot-01"))
        row = mapedit.revert(self.con, "areas", "bed-b-00001", mapedit.history(self.con, "areas", "bed-b-00001")[0]["uid"])
        self.assertEqual(self.links(), ("bed-b-00001",) * 3)
        self.assertNotIn("held", row["attrs"])
        # what has been filed elsewhere since stays there
        shapes.remove_shape(self.con, "areas", "bed-b-00001")
        self.con.execute("UPDATE plantings SET area_uid='bed-a-00001' WHERE uid='p-nospot-01'")
        mapedit.revert(self.con, "areas", "bed-b-00001", mapedit.history(self.con, "areas", "bed-b-00001")[0]["uid"])
        self.assertEqual(self.area_of("p-nospot-01"), "bed-a-00001")

    def test_plant_moved_back_is_filed_where_its_spot_is(self):
        shapes.save_shape(self.con, {"uid": "bed-a-00001", "layer": "bed", "name": "A", "geometry": poly(ring(76.0, 10.0, 0.0005))})
        shapes.save_shape(self.con, {"uid": "bed-b-00001", "layer": "bed", "name": "B", "geometry": poly(ring(76.001, 10.0, 0.0005))})
        spot = self.plant("p-moved-001", 76.0002, 10.0002)["spot_uid"]
        shapes.save_shape(self.con, {"uid": spot, "table": "spots", "geometry": {"type": "Point", "coordinates": [76.0012, 10.0002]}})
        self.assertEqual(self.area_of("p-moved-001"), "bed-b-00001")
        mapedit.revert(self.con, "spots", spot, mapedit.history(self.con, "spots", spot)[0]["uid"])
        self.assertEqual((self.area_of(spot, "spots"), self.area_of("p-moved-001")), ("bed-a-00001", "bed-a-00001"))

    def test_changing_an_areas_kind_files_its_plants_again(self):
        self.plant("p-kind-0001", 76.0002, 10.0002)
        zone = {"uid": "area-x-0001", "layer": "irrigation_zone", "name": "X", "geometry": poly(ring(76.0, 10.0, 0.0005))}
        shapes.save_shape(self.con, zone)
        self.assertEqual(self.area_of("p-kind-0001"), "plot-000001")     # a zone holds no plants
        shapes.save_shape(self.con, {"uid": "area-x-0001", "table": "areas", "layer": "bed"})
        self.assertEqual(self.area_of("p-kind-0001"), "area-x-0001")
        shapes.save_shape(self.con, {"uid": "area-x-0001", "table": "areas", "layer": "irrigation_zone"})
        self.assertEqual(self.area_of("p-kind-0001"), "plot-000001")
        mapedit.revert(self.con, "areas", "area-x-0001", mapedit.history(self.con, "areas", "area-x-0001")[0]["uid"])
        self.assertEqual(self.area_of("p-kind-0001"), "area-x-0001")

    def test_holes_are_kept_and_tools_that_would_lose_them_refuse(self):
        outer, hole = ring(76.0, 10.0, 0.001), ring(76.0004, 10.0004, 0.0002)
        g = {"type": "Polygon", "coordinates": [outer, hole]}
        full, cut = self.size(outer), self.size(hole)
        shapes.save_shape(self.con, {"uid": "grove-hole1", "layer": "grove", "name": "G", "geometry": g})
        row = shapes.save_shape(self.con, {"uid": "grove-hole1", "table": "areas", "name": "Grove", "geometry": g})
        self.assertEqual(len(row["geometry"]["coordinates"]), 2)
        self.assertAlmostEqual(row["attrs"]["area_m2"], full - cut, delta=1)
        with self.assertRaisesRegex(ValueError, "hole"):
            mapedit.split_area(self.con, "grove-hole1", {"type": "LineString", "coordinates": [[76.0001, 9.999], [76.0001, 10.002]]})
        with self.assertRaisesRegex(ValueError, "hole"):
            shapes.save_shape(self.con, {"uid": "grove-hole1", "table": "areas", "geometry": poly(ring(76.0, 10.0, 0.0011))})
        # joined to its neighbour, the hole stays
        shapes.save_shape(self.con, {"uid": "grove-next1", "layer": "grove", "name": "N", "geometry": poly(ring(76.001, 10.0, 0.0005, 0.001))})
        joined = {"type": "Polygon", "coordinates": [ring(76.0, 10.0, 0.0015, 0.001), hole]}
        mapedit.merge_areas(self.con, ["grove-hole1", "grove-next1"], joined)
        self.assertEqual(len(shapes._row(self.con, "areas", "grove-hole1")["geometry"]["coordinates"]), 2)

    def test_an_area_in_pieces_is_refused_in_plain_words_and_one_piece_reads_as_a_plain_area(self):
        a, b = ring(76.0, 10.0, 0.0003), ring(76.001, 10.0, 0.0003)
        for uid, rings in (("area-two-01", [[a + a[:1]], [b + b[:1]]]), ("area-one-01", [[a + a[:1]]])):
            con_g = {"type": "MultiPolygon", "coordinates": rings}
            shapes.save_shape(self.con, {"uid": uid, "layer": "grove", "name": "G", "geometry": poly(a)})
            self.con.execute("UPDATE areas SET geom=? WHERE uid=?", (gpkg.make_blob(gpkg.geojson_to_wkb(con_g)), uid))
        self.assertEqual(shapes._row(self.con, "areas", "area-one-01")["geometry"], shapes.clean_geometry("areas", poly(a)))
        line = {"type": "LineString", "coordinates": [[76.0001, 9.999], [76.0001, 10.002]]}
        with self.assertRaisesRegex(ValueError, "2 separate pieces"):
            mapedit.split_area(self.con, "area-two-01", line)
        with self.assertRaisesRegex(ValueError, "separate pieces"):
            shapes.save_shape(self.con, {"uid": "area-two-01", "table": "areas", "geometry": poly(a)})
        with self.assertRaisesRegex(ValueError, "separate pieces"):
            mapedit.merge_areas(self.con, ["area-two-01", "area-one-01"], poly(a))
        self.assertTrue(mapedit.split_area(self.con, "area-one-01", line)["new"])

    def test_saving_with_nothing_changed_writes_nothing(self):
        self.con.execute("UPDATE areas SET updated_at='2026-01-01T00:00:00Z' WHERE uid='plot-000001'")
        shapes.save_shape(self.con, {"uid": "plot-000001", "table": "areas", "name": "Top"})
        self.assertEqual(self.area_of("plot-000001", "areas", "updated_at"), "2026-01-01T00:00:00Z")

    def test_a_row_of_plants_counts_each_plant(self):
        self.plant("p-row-00001", 76.0002, 10.0002)
        self.con.execute("UPDATE plantings SET count=20 WHERE uid='p-row-00001'")
        self.plant("p-one-00001", 76.0003, 10.0002)
        t = mapedit.area_tree(self.con)
        self.assertEqual(t["farm"]["plants"], 21)
        self.assertEqual(next(a for a in t["areas"] if a["uid"] == "plot-000001")["plants"], 21)
        i = mapedit.shape_info(self.con, "areas", "plot-000001")["inside"]
        self.assertEqual((i["plants"], i["kinds"][0][1]), (21, 21))

    def test_the_farms_size_adds_its_parcels_but_counts_an_outline_drawn_twice_once(self):
        one = mapedit.area_tree(self.con)["farm"]["m2"]
        shapes.save_shape(self.con, {"uid": "land-000002", "layer": "land", "name": "Far field", "geometry": poly(ring(76.01, 10.0, 0.001))})
        far = self.size(ring(76.01, 10.0, 0.001))
        shapes.save_shape(self.con, {"uid": "land-000003", "layer": "land", "name": "Part", "geometry": poly(ring(76.0005, 10.0005, 0.0005))})
        self.assertAlmostEqual(mapedit.area_tree(self.con)["farm"]["m2"], one + far, delta=1)

    def test_health_set_on_the_plants_card_shows_on_the_map(self):
        self.plant("p-sick-0001", 76.0002, 10.0002)
        for n, (kind, at, h) in enumerate([("measured", "2025-01-01T00:00:00Z", "Stressed"), ("observation", "2025-02-01T00:00:00Z", "Healthy")]):
            self.con.execute("INSERT INTO events (uid, created_at, updated_at, at, kind, subject_type, subject_uid, origin, attrs) "
                             "VALUES (?,?,?,?,?,'planting','p-sick-0001','manual',?)", ("ev-%d" % n, at, at, at, kind, '{"health_status": "%s"}' % h))
        p = next(f["properties"] for f in export.build_all(self.con)["spots.geojson"]["features"] if f["properties"].get("last_planting_uid") == "p-sick-0001")
        self.assertNotIn("stressed", json.dumps(p).lower())

if __name__ == "__main__":
    unittest.main()
