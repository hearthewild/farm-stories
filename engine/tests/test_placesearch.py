"""Place search for the map: what it sends, what it gives back, and how it keeps to Nominatim's rules."""
import unittest
import urllib.error
import urllib.parse

from farmstories import placesearch as ps

ANSWER = [
    {"display_name": "Mudigere, Chikkamagaluru, Karnataka, India", "lat": "13.1365", "lon": "75.6403",
     "addresstype": "town", "boundingbox": ["13.10", "13.17", "75.60", "75.68"]},
    {"display_name": "Mudigere Taluk", "lat": "13.2", "lon": "75.6", "type": "administrative"},
    {"display_name": "broken", "lat": "not a number", "lon": "1"},
]


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def now(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


class PlaceSearchTest(unittest.TestCase):
    def setUp(self):
        ps._kept.clear()
        ps._last[0] = 0.0
        self.urls = []

    def fetch(self, url):
        self.urls.append(url)
        return ANSWER

    def test_places_come_back_west_south_east_north(self):
        got = ps.search("Mudigere", fetch=self.fetch)
        self.assertEqual(len(got), 2)   # the broken one is left out
        self.assertEqual(got[0]["name"], "Mudigere, Chikkamagaluru, Karnataka, India")
        self.assertAlmostEqual(got[0]["lat"], 13.1365)
        self.assertEqual(got[0]["kind"], "town")
        self.assertEqual(got[0]["bbox"], [75.60, 13.10, 75.68, 13.17])
        self.assertNotIn("bbox", got[1])

    def test_only_the_words_are_sent(self):
        ps.search("  Mudigere   town ", fetch=self.fetch)
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.urls[0]).query)
        self.assertEqual(q["q"], ["Mudigere town"])
        self.assertEqual(set(q), {"q", "format", "limit", "addressdetails"})   # no viewbox, no location

    def test_answers_are_kept(self):
        ps.search("Mudigere", fetch=self.fetch)
        ps.search("mudigere", fetch=self.fetch)
        self.assertEqual(len(self.urls), 1)

    def test_one_request_a_second(self):
        c = Clock()
        ps.search("Mudigere", fetch=self.fetch, now=c.now, sleep=c.sleep)
        ps.search("Kalasa", fetch=self.fetch, now=c.now, sleep=c.sleep)
        self.assertEqual(len(c.slept), 1)
        self.assertAlmostEqual(c.slept[0], ps.GAP_S)

    def test_too_short_or_long(self):
        with self.assertRaises(ps.PlaceSearchError):
            ps.search(" a ", fetch=self.fetch)
        with self.assertRaises(ps.PlaceSearchError):
            ps.search("x" * 300, fetch=self.fetch)
        self.assertEqual(self.urls, [])

    def test_plain_messages_when_it_fails(self):
        def offline(url):
            raise urllib.error.URLError("no network")

        def busy(url):
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)

        with self.assertRaisesRegex(ps.PlaceSearchError, "online"):
            ps.search("Mudigere", fetch=offline)
        with self.assertRaisesRegex(ps.PlaceSearchError, "busy"):
            ps.search("Kalasa", fetch=busy)
        self.assertNotIn("kalasa", ps._kept)   # a failure is not kept


if __name__ == "__main__":
    unittest.main()
