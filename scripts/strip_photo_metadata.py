#!/usr/bin/env python3
"""Remove EXIF, XMP, comments and other metadata from JPEG files, in place.

    python3 scripts/strip_photo_metadata.py docs/images/*.jpg site/images/*.jpg

Pictures published on the website or in the docs must never carry a place (GPS), a camera serial or a date. The
picture itself is not re-encoded, and what it needs to look as it did is kept: which way up it goes (the EXIF
Orientation, alone in a new, minimal EXIF), its colour profile (APP2 ICC_PROFILE: a Display P3 or Adobe RGB photo would
shift colour without it) and Adobe's colour transform (APP14). Everything else goes: the rest of EXIF and XMP (APP1),
the other APPn segments, comments, and whatever follows the picture's end marker (phones add a second picture there,
with its own EXIF, or a short video).
"""
import struct
import sys

KEEP = {0xE0, 0xEE}   # APP0 (JFIF), APP14 (Adobe); APP2 only as ICC_PROFILE (not MPF, whose pictures are cut off)


def orientation(app1: bytes) -> int:
    """The Orientation (2-8) an APP1 segment's EXIF gives, or 0 for none, 1 (as it is) or one that can't be read."""
    if app1[:6] != b"Exif\x00\x00":
        return 0
    t = app1[6:]
    order = {b"II": "<", b"MM": ">"}.get(t[:2])
    try:
        if not order or struct.unpack(order + "H", t[2:4])[0] != 42:
            return 0
        at = struct.unpack(order + "I", t[4:8])[0]
        for k in range(struct.unpack(order + "H", t[at:at + 2])[0]):
            tag, kind, count, value = struct.unpack(order + "HHIH", t[at + 2 + 12 * k:at + 12 + 12 * k])
            if tag == 0x0112 and kind == 3 and count == 1:
                return value if 2 <= value <= 8 else 0
    except struct.error:
        return 0
    return 0


def orientation_exif(value: int) -> bytes:
    """A whole APP1 segment: EXIF holding the Orientation and nothing else."""
    tiff = b"MM\x00*" + struct.pack(">IH", 8, 1) + struct.pack(">HHIHH", 0x0112, 3, 1, value, 0) + struct.pack(">I", 0)
    return b"\xff\xe1" + struct.pack(">H", 8 + len(tiff)) + b"Exif\x00\x00" + tiff


def strip(data: bytes) -> bytes:
    if data[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG")
    out, i, turned = bytearray(b"\xff\xd8"), 2, False
    while True:
        if i + 2 > len(data):
            raise ValueError("the JPEG ends before its end marker")
        if data[i] != 0xFF:
            raise ValueError("broken JPEG at byte %d" % i)
        marker = data[i + 1]
        if marker == 0xFF:                       # a fill byte before a marker
            i += 1
            continue
        if marker == 0xD9:                       # the picture's end: nothing after it is kept
            out += b"\xff\xd9"
            return bytes(out)
        if 0xD0 <= marker <= 0xD7 or marker == 0x01:   # markers with no length
            out += data[i:i + 2]
            i += 2
            continue
        size = int.from_bytes(data[i + 2:i + 4], "big")
        if size < 2 or i + 2 + size > len(data):
            raise ValueError("broken JPEG segment at byte %d" % i)
        seg, body = data[i:i + 2 + size], data[i + 4:i + 2 + size]
        if marker == 0xE1:                       # EXIF or XMP: only the first EXIF's orientation stays
            turn = orientation(body)
            if turn and not turned:
                out += orientation_exif(turn)
                turned = True
        elif marker == 0xE2:
            if body[:12] == b"ICC_PROFILE\x00":
                out += seg
        elif marker in KEEP or not (0xE0 <= marker <= 0xEF or marker == 0xFE):   # tables, frame, scans
            out += seg
        i += 2 + size
        if marker == 0xDA:                       # a scan's data runs to the next marker (FF00 and restarts are in it)
            j = i
            while True:
                j = data.find(b"\xff", j)
                if j < 0 or j + 1 >= len(data):
                    raise ValueError("the JPEG ends inside its picture")
                nxt = data[j + 1]
                if nxt == 0x00 or 0xD0 <= nxt <= 0xD7:
                    j += 2
                elif nxt == 0xFF:
                    j += 1
                else:
                    break
            out += data[i:j]
            i = j


def main(paths) -> int:
    for p in paths:
        with open(p, "rb") as f:
            data = f.read()
        new = strip(data)
        if new != data:
            with open(p, "wb") as f:
                f.write(new)
        print("%s: %d bytes of metadata removed" % (p, len(data) - len(new)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
