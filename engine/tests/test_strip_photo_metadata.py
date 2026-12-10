"""scripts/strip_photo_metadata.py takes a published picture's metadata out, and nothing it needs to look as it did:
which way up it goes, its colour profile and Adobe's colour transform stay; a second picture after its end goes.

The JPEGs are made up here, segment by segment (no real photos): the stripper never decodes the picture, so its
pieces only need to be in the right order.
"""
import importlib.util
import os
import struct
import unittest

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "strip_photo_metadata.py")
spec = importlib.util.spec_from_file_location("strip_photo_metadata", SCRIPT)
sp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sp)


def seg(marker, body):
    return bytes([0xFF, marker]) + struct.pack(">H", len(body) + 2) + body


def exif(turn=None, gps=False, artist=None, order=">"):
    """An APP1 EXIF segment: Orientation, a GPS directory and an Artist, as asked, in either byte order."""
    tags = sorted(t for t in ((0x0112, turn), (0x013B, artist), (0x8825, gps)) if t[1])
    at = 8 + 2 + 12 * len(tags) + 4
    entries, extra = b"", b""
    for tag, v in tags:
        if tag == 0x0112:
            entries += struct.pack(order + "HHIHH", tag, 3, 1, v, 0)
        elif tag == 0x013B:
            a = v.encode() + b"\x00"
            entries += struct.pack(order + "HHII", tag, 2, len(a), at + len(extra))
            extra += a
        else:
            entries += struct.pack(order + "HHII", tag, 4, 1, at + len(extra))
            extra += struct.pack(order + "HHHI", 1, 0x0001, 2, 2) + b"N\x00\x00\x00" + struct.pack(order + "I", 0)
    head = (b"MM\x00*" if order == ">" else b"II*\x00") + struct.pack(order + "IH", 8, len(tags))
    return seg(0xE1, b"Exif\x00\x00" + head + entries + struct.pack(order + "I", 0) + extra)


JFIF = seg(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
ICC = seg(0xE2, b"ICC_PROFILE\x00\x01\x01" + b"made-up Display P3 profile" * 4)
ADOBE = seg(0xEE, b"Adobe\x00\x64\x00\x00\x00\x00\x01")            # transform 1: YCbCr
TABLES = seg(0xDB, b"\x00" + bytes(range(64))) + seg(0xC0, b"\x08\x00\x10\x00\x10\x01\x01\x11\x00") + \
    seg(0xC4, b"\x00" + b"\x01" * 16 + b"\x05")
SCAN = seg(0xDA, b"\x01\x01\x00\x00\x3f\x00") + b"\x12\xff\x00\x34\xff\xd0\x56\xff\xff\xd1\x78"   # FF00, restarts, a fill
EOI = b"\xff\xd9"
OTHERS = [seg(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta>a place</x:xmpmeta>"),   # XMP
          seg(0xE2, b"MPF\x00II*\x00 index of the pictures after the end"),
          seg(0xED, b"Photoshop 3.0\x00 IPTC: a name"),
          seg(0xFE, b"a comment with a name")]


def photo(turn=6, order=">", after=b""):
    return (b"\xff\xd8" + JFIF + exif(turn, gps=True, artist="Someone", order=order) + b"".join(OTHERS) + ICC + ADOBE
            + TABLES + SCAN + EOI + after)


class StripPhotoMetadataTest(unittest.TestCase):
    def test_what_it_needs_to_look_the_same_stays(self):
        out = sp.strip(photo())
        self.assertEqual(out, b"\xff\xd8" + JFIF + sp.orientation_exif(6) + ICC + ADOBE + TABLES + SCAN + EOI)
        self.assertEqual(sp.orientation(out[2 + len(JFIF) + 4:]), 6)       # still on its side, so shown upright

    def test_the_place_names_and_the_rest_go(self):
        out = sp.strip(photo())
        for gone in (b"Someone", b"xmpmeta", b"MPF", b"Photoshop", b"a comment"):
            self.assertNotIn(gone, out)
        self.assertEqual(out.count(b"Exif"), 1)
        self.assertNotIn(struct.pack(">H", 0x8825), out[:out.index(b"\xff\xdb")])   # no GPS directory

    def test_a_second_picture_after_the_end_goes(self):
        second = b"\xff\xd8" + exif(1, gps=True) + TABLES + SCAN + EOI
        out = sp.strip(photo(after=second + b"and a video"))
        self.assertTrue(out.endswith(SCAN + EOI))
        self.assertEqual(out, sp.strip(photo()))

    def test_upright_photos_get_no_exif_at_all(self):
        for turn in (None, 1):
            out = sp.strip(photo(turn))
            self.assertNotIn(b"Exif", out)
            self.assertEqual(out, b"\xff\xd8" + JFIF + ICC + ADOBE + TABLES + SCAN + EOI)

    def test_little_endian_exif_and_every_turn(self):
        for turn in range(2, 9):
            out = sp.strip(photo(turn, order="<"))
            self.assertIn(sp.orientation_exif(turn), out)
            self.assertEqual(sp.orientation(sp.orientation_exif(turn)[4:]), turn)

    def test_progressive_scans_all_stay(self):
        more = seg(0xC4, b"\x10" + b"\x02" * 16 + b"\x06") + seg(0xDA, b"\x01\x01\x00\x01\x3f\x00") + b"\x9a\xff\x00\xbc"
        out = sp.strip(photo()[:-2] + more + EOI)
        self.assertTrue(out.endswith(SCAN + more + EOI))

    def test_stripping_again_changes_nothing(self):
        once = sp.strip(photo())
        self.assertEqual(sp.strip(once), once)

    def test_broken_files_are_refused_not_cut(self):
        with self.assertRaises(ValueError):
            sp.strip(b"\x89PNG\r\n")
        with self.assertRaises(ValueError):
            sp.strip(photo()[:-2])                                         # no end marker
        with self.assertRaises(ValueError):
            sp.strip(b"\xff\xd8" + JFIF[:6])


if __name__ == "__main__":
    unittest.main()
