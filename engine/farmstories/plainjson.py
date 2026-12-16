"""JSON every app can read. Python writes "NaN" and "Infinity" for numbers that are no number; a browser and a phone then
refuse the whole answer, and the page that asked stays empty. Such a number goes out as null (not known), and comes
in as null."""
from __future__ import annotations

import json
import math
from typing import Any, Optional


def _plain(x: Any) -> Any:
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {(k if not isinstance(k, float) or math.isfinite(k) else "null"): _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    return x


def dumps(body: Any) -> str:
    try:
        return json.dumps(body, ensure_ascii=False, allow_nan=False)
    except ValueError:
        return json.dumps(_plain(body), ensure_ascii=False)


def _float(s: str) -> Optional[float]:
    f = float(s)
    return f if math.isfinite(f) else None


def loads(raw: Any) -> Any:
    """json.loads, where NaN, Infinity and a number too large to keep (1e400) are null."""
    return json.loads(raw, parse_constant=lambda _s: None, parse_float=_float)


def number(v: Any) -> float:
    """float(v), with a ValueError for "nan", "inf" and 1e400."""
    f = float(v)
    if not math.isfinite(f):
        raise ValueError("not a number")
    return f
