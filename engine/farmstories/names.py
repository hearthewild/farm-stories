"""Nickname ideas for plants: neutral, nature-inspired, with pairs for a
climber and the tree it climbs on. The list lives in names.json so the desktop
and phone apps use exactly the same names."""
from __future__ import annotations

import json
import os
import random
import re
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Optional

MAX_LEN = 40
_CLEAN = re.compile(r"[\x00-\x1f<>]")


@lru_cache(maxsize=1)
def catalogue() -> Dict[str, Any]:
    with open(os.path.join(os.path.dirname(__file__), "names.json"), encoding="utf-8") as f:
        return json.load(f)


def clean(name: Any) -> Optional[str]:
    """A safe nickname, or None if it is empty."""
    if name is None:
        return None
    s = _CLEAN.sub("", str(name)).strip()
    s = re.sub(r"\s+", " ", s)[:MAX_LEN].strip()
    return s or None


def themes() -> List[Dict[str, str]]:
    return [{"id": t["id"], "title": t["title"]} for t in catalogue()["themes"]]


def suggest(seed: str, used: Iterable[str], support_nickname: Optional[str] = None,
            is_climber: bool = False, n: int = 4, theme: Optional[str] = None) -> List[Dict[str, str]]:
    """Name ideas for one plant, skipping names already used on this farm.

    A climber whose tree already has a nickname from a pair gets that pair's
    partner first. A climber on an un-named tree gets whole pairs (name both).
    theme limits ideas to one theme (see themes()); None mixes them all.
    """
    cat = catalogue()
    taken = {u.lower() for u in used if u}
    out: List[Dict[str, str]] = []
    rnd = random.Random(seed)
    if is_climber:
        pairs = [p for p in cat["pairs"] if not theme or p.get("theme") == theme or support_nickname]
        rnd.shuffle(pairs)
        if support_nickname:
            for p in pairs:
                if p["support"].lower() == support_nickname.lower() and p["climber"].lower() not in taken:
                    out.append({"name": p["climber"], "means": p["means"], "pair_with": p["support"]})
        else:
            for p in pairs:
                if p["climber"].lower() not in taken and p["support"].lower() not in taken:
                    out.append({"name": p["climber"], "means": p["means"], "pair_with": p["support"]})
                if len(out) >= 2:
                    break
    pool = [x for t in cat["themes"] if not theme or t["id"] == theme
            for x in t["names"] if x["name"].lower() not in taken]
    rnd.shuffle(pool)
    for x in pool:
        if len(out) >= n:
            break
        if all(o["name"] != x["name"] for o in out):
            out.append({"name": x["name"], "means": x["means"]})
    return out
