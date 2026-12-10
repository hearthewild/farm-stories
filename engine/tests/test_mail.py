import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from farmstories import mail, schema, tasks


class FakeSMTP:
    sent = []

    def __init__(self, host, port, context=None, timeout=None):
        self.host, self.port = host, port

    def starttls(self, context=None):
        pass

    def login(self, user, pw):
        FakeSMTP.login_as = (user, pw)

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)

    def quit(self):
        pass


class MailTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.env = mock.patch.dict(os.environ, {"FARMSTORIES_KEYDIR": os.path.join(self.dir, "keys")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.con = sqlite3.connect(os.path.join(self.dir, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")
        FakeSMTP.sent = []
        mail.save_settings(self.con, {"host": "smtp.example.org", "user": "me@example.org", "to": "me@example.org",
                                      "password": "app-pass-1234", "on": True})

    def test_password_is_sealed_and_never_returned(self):
        raw = self.con.execute("SELECT value FROM farm_meta WHERE key='mail_pw'").fetchone()[0]
        self.assertNotIn("app-pass-1234", raw)
        s = mail.settings(self.con)
        self.assertTrue(s["has_password"])
        self.assertNotIn("app-pass-1234", json.dumps(s))
        if os.name != "nt":   # Windows has no Unix modes: the key is private by sitting in the user's own %APPDATA%
            self.assertEqual(oct(os.stat(mail._keyfile()).st_mode & 0o777), "0o600")
        mail.test(self.con, FakeSMTP)
        self.assertEqual(FakeSMTP.login_as, ("me@example.org", "app-pass-1234"))

    def test_morning_digest_sent_once(self):
        tasks.add(self.con, {"title": "mulch the pepper", "due": "2026-12-09"}, dt.date(2026, 12, 9))
        early = dt.datetime(2026, 12, 9, 5, 0)
        self.assertEqual(mail.run(self.con, early, FakeSMTP), [])
        morning = dt.datetime(2026, 12, 9, 7, 0)
        self.assertEqual(mail.run(self.con, morning, FakeSMTP), ["tasks:2026-12-09"])
        self.assertIn("mulch the pepper", FakeSMTP.sent[0].get_content())
        self.assertEqual(mail.run(self.con, morning, FakeSMTP), [])

    def test_kinds_can_be_turned_off(self):
        tasks.add(self.con, {"title": "x", "due": "2026-12-09"}, dt.date(2026, 12, 9))
        mail.save_settings(self.con, {"kinds": {"tasks": False}})
        self.assertEqual(mail.alerts(self.con, dt.datetime(2026, 12, 9, 7)), [])

    def test_certificate_running_out(self):
        self.con.execute("INSERT INTO certifications (uid, standard, name, status, expires_on, created_at, updated_at, device_uid) "
                         "VALUES ('c1', 'PGS-India', 'PGS-India Organic', 'Certified', '2026-12-30', 'x', 'x', 'd')")
        keys = [a["key"] for a in mail.alerts(self.con, dt.datetime(2026, 12, 9, 7))]
        self.assertIn("cert:c1:2026-12-30:30", keys)


if __name__ == "__main__":
    unittest.main()
