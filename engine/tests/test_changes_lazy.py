"""A saving request's connection makes a table's undo triggers when it is first written to (changes.Recorded): every way
of writing is still recorded, also after a rollback took the triggers away."""
import os
import sqlite3
import tempfile
import unittest

from farmstories import changes as ch


class RecordedTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.file = os.path.join(self.dir.name, "x.gpkg")
        con = sqlite3.connect(self.file)
        con.executescript("CREATE TABLE a (uid TEXT, v); CREATE TABLE b (uid TEXT, v); CREATE TABLE c (uid TEXT, v);"
                          # a trigger of the file's own: a write to a writes to c too
                          "CREATE TRIGGER t AFTER INSERT ON a BEGIN INSERT INTO c VALUES (NEW.uid, 'by a'); END;"
                          "INSERT INTO b VALUES ('b1', 1), ('b2', 2), ('b3', 3);")
        ch.schema(con)
        con.commit()
        sql = ch.trigger_sql(ch.watch(con))
        con.close()
        ch.start("desk", "test")
        self.addCleanup(ch.stop)
        self.con = sqlite3.connect(self.file, factory=ch.Recorded)
        self.addCleanup(self.con.close)
        ch.arm(self.con, sql)

    def logged(self):
        return [tuple(r) for r in self.con.execute("SELECT tbl, k, op FROM change_rows ORDER BY id")]

    def made(self):
        return {r[0] for r in self.con.execute("SELECT DISTINCT tbl_name FROM sqlite_temp_master WHERE type='trigger'")}

    def test_only_the_tables_written_to_get_triggers(self):
        self.con.execute("SELECT * FROM a").fetchall()
        self.assertEqual(self.made(), set())
        self.con.execute("UPDATE b SET v=9 WHERE uid='b1'")
        self.assertEqual((self.logged(), self.made()), ([("b", "b1", "u")], {"b"}))

    def test_a_write_made_by_the_files_own_trigger_is_recorded(self):
        self.con.execute("INSERT INTO a VALUES ('a1', 1)")
        self.assertEqual(sorted(self.logged()), [("a", "a1", "i"), ("c", "a1", "i")])

    def test_every_way_of_writing(self):
        self.con.executemany("INSERT INTO b VALUES (?, 0)", (("m%d" % i,) for i in range(2)))
        self.con.cursor().execute("DELETE FROM b WHERE uid='b1'")
        self.con.commit()
        self.con.executescript("UPDATE c SET v=1; INSERT INTO a VALUES ('a1', 1);")
        with self.con:
            self.con.execute("REPLACE INTO c VALUES ('c9', 1)")
        self.assertEqual(sorted(self.logged()), [("a", "a1", "i"), ("b", "b1", "d"), ("b", "m0", "i"), ("b", "m1", "i"),
                                                 ("c", "a1", "i"), ("c", "c9", "i")])

    def test_after_a_rollback(self):
        self.con.execute("UPDATE b SET v=5 WHERE uid='b1'")     # makes c's triggers inside this transaction
        self.con.execute("UPDATE c SET v=5")
        self.con.execute("INSERT INTO c VALUES ('c1', 1)")
        self.con.rollback()
        self.con.execute("INSERT INTO c VALUES ('c2', 1)")
        self.con.commit()
        self.assertEqual(self.logged(), [("c", "c2", "i")])

    def test_many_rows_after_a_rollback(self):
        for k in ("m", "n"):
            self.con.execute("BEGIN")
            self.con.executemany("INSERT INTO c VALUES (?, 0)", (("%s%d" % (k, i),) for i in range(3)))
            self.con.rollback() if k == "m" else self.con.commit()
        self.assertEqual(self.logged(), [("c", "n%d" % i, "i") for i in range(3)])

    def test_after_going_back_to_a_savepoint(self):
        put = "INSERT INTO c VALUES (?, 1)"
        self.con.execute("SAVEPOINT s")
        self.con.execute(put, ("c1",))
        self.con.execute("ROLLBACK TO s")
        self.con.execute(put, ("c2",))
        self.con.execute("RELEASE s")
        self.con.commit()
        self.con.execute(put, ("c3",))
        self.assertEqual(self.logged(), [("c", "c2", "i"), ("c", "c3", "i")])

    def test_writing_while_reading(self):
        for (uid,) in self.con.execute("SELECT uid FROM b ORDER BY uid"):
            self.con.execute("INSERT INTO a VALUES (?, 1)", (uid,))
            self.con.execute("UPDATE b SET v=0 WHERE uid=?", (uid,))
        self.assertEqual(len(self.logged()), 9)

    def test_a_statement_that_is_wrong_still_says_so(self):
        with self.assertRaises(sqlite3.OperationalError):
            self.con.execute("INSERT INTO nowhere VALUES (1)")


if __name__ == "__main__":
    unittest.main()
