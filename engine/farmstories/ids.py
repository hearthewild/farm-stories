"""New ids for the farm's rows: random, except inside a request that carries X-Id-Seed.

A computer's copy of the farm makes a change at once and sends the same request to the server later
(homecopy.Front). Both engines must give the rows they make the same ids, or a later change to such a row would
miss on the server. So a request with X-Id-Seed gets ids worked out from the seed: the n-th id it asks for is
uuid5(seed, n), the same on both. Without a seed, ids are random as always.

Never for secrets: sign-in tokens and pairing codes use `uuid.uuid4()` or `secrets` directly.
"""
from __future__ import annotations

import re
import threading
import uuid as _uuid
from typing import Optional

_SEED = re.compile(r"^[0-9a-zA-Z_-]{8,80}$")
_here = threading.local()


def set_seed(seed: Optional[str]) -> None:
    """For this thread's request: ids from this seed (None: random). A seed that isn't a plain id is ignored."""
    _here.ns = _uuid.uuid5(_uuid.NAMESPACE_URL, "farmstories:" + seed) if seed and _SEED.match(seed) else None
    _here.n = 0


def uuid4() -> _uuid.UUID:
    """A new id: as uuid.uuid4(), or the next id from this request's seed."""
    ns = getattr(_here, "ns", None)
    if ns is None:
        return _uuid.uuid4()
    _here.n += 1
    return _uuid.uuid5(ns, str(_here.n))
