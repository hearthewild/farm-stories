#!/usr/bin/env python3
"""Remove EXIF, XMP and other metadata (APP1-APP15 and comment segments) from JPEG files, in place.

    python3 scripts/strip_photo_metadata.py docs/images/*.jpg site/images/*.jpg

Pictures published on the website or in the docs must never carry a place (GPS), a camera serial or a date. The
picture itself is not re-encoded: only the metadata segments are dropped, so nothing about how it looks changes.
"""
import sys


def strip(data: bytes) -> bytes:
    if data[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG")
    out, i = bytearray(b"\xff\xd8"), 2
    while i < len(data):
        if data[i] != 0xFF:
            raise ValueError("broken JPEG at byte %d" % i)
        marker = data[i + 1]
        if marker == 0xDA:              # start of the picture itself: copy the rest as it is
            out += data[i:]
            break
        size = int.from_bytes(data[i + 2:i + 4], "big")
        seg = data[i:i + 2 + size]
        if not (0xE1 <= marker <= 0xEF or marker == 0xFE):   # keep APP0 (JFIF), tables, frame; drop APPn and comments
            out += seg
        i += 2 + size
    return bytes(out)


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
