"""A smaller copy of a photo for the phone, so it doesn't pull a 3 MB picture over Wi-Fi to show it in a plant's story.

Pillow (HPND licence) is optional: without it the full photo is sent, as before. Copies are kept in the media folder's
`.small/` and made again only when the photo is newer than its copy.
"""
from __future__ import annotations

import os
from typing import Optional

SIZES = (240, 480, 960)


def small(media_dir: str, name: str, width: int) -> Optional[str]:
    """The path of a copy of photo `name` at most `width` wide (snapped to SIZES), or None to send the full file."""
    try:
        from PIL import Image, ImageOps  # optional
    except ImportError:
        return None
    w = min(SIZES, key=lambda s: abs(s - width))
    src = os.path.join(media_dir, name)
    if not name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) or not os.path.isfile(src):
        return None
    out_dir = os.path.join(media_dir, ".small")
    out = os.path.join(out_dir, "%d-%s.jpg" % (w, os.path.splitext(name)[0]))
    if os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(src):
        return out
    try:
        os.makedirs(out_dir, exist_ok=True)
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im)
            if im.width <= w:
                return None              # already small: send it as it is
            im.thumbnail((w, w * 4))
            tmp = out + ".part"
            im.convert("RGB").save(tmp, "JPEG", quality=80, optimize=True)
        os.replace(tmp, out)
        return out
    except Exception:                    # a photo Pillow can't read: the full file still works
        return None
