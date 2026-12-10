"""Reads InfluxDB 1.x portable backups, the kind Solar Assistant's "Download backup" gives: a zip holding, per shard
(a week of data), a .manifest, a .meta and a .tar.gz with the shard's TSM files.

Only the standard library is used, so nothing new to install or license. A TSM file is: a 5-byte header, the data
blocks (each a CRC32 and the block), an index (per series key: its blocks' time span, offset and size) and the index's
offset in the last 8 bytes. A series key is "measurement,tags#!~#field". A block holds the timestamps and then the
values, each compressed: timestamps as deltas (raw, simple8b-packed or run-length), floats with Gorilla XOR
compression, integers as zigzag deltas (raw, simple8b or run-length). Booleans, strings and unsigned integers are not
read (Solar Assistant's power, voltage and charge readings are floats and integers).

Every block's checksum is checked and its first and last timestamps must match the index, so a misread block is
caught rather than imported."""
import io
import os
import struct
import tarfile
import zipfile
import zlib
from typing import Callable, Iterator, List, Optional, Tuple

MAGIC = b"\x16\xd1\x16\xd1"
FIELD_SEP = b"#!~#"
UVNAN = 0x7FF8000000000001   # the float that ends a Gorilla stream
# simple8b selectors: (values in the word, bits per value); 0 bits means runs of the value 1
SEL = [(240, 0), (120, 0), (60, 1), (30, 2), (20, 3), (15, 4), (12, 5), (10, 6), (8, 7), (7, 8), (6, 10), (5, 12),
       (4, 15), (3, 20), (2, 30), (1, 60)]
FLOAT, INTEGER = 0, 1
MAX_TSM = 512 * 1024 * 1024   # a shard file bigger than this is refused rather than read into memory


class TSMError(ValueError):
    pass


def _uvarint(b: bytes, i: int) -> Tuple[int, int]:
    x = s = 0
    while True:
        if i >= len(b):
            raise TSMError("block ends inside a number")
        c = b[i]
        i += 1
        x |= (c & 0x7F) << s
        if c < 0x80:
            return x, i
        s += 7
        if s > 63:
            raise TSMError("number too long")


def _simple8b(b: bytes, i: int, out: List[int]) -> List[int]:
    unpack = struct.unpack_from
    for j in range(i, len(b) - 7, 8):
        v = unpack(">Q", b, j)[0]
        n, bits = SEL[v >> 60]
        if bits == 0:
            out.extend([1] * n)
        else:
            mask = (1 << bits) - 1
            out.extend([(v >> (k * bits)) & mask for k in range(n)])
    return out


def _zz(v: int) -> int:
    return (v >> 1) ^ -(v & 1)


def times(b: bytes) -> List[int]:
    """Nanoseconds since 1970, UTC."""
    if not b:
        return []
    enc, div = b[0] >> 4, 10 ** (b[0] & 0xF)
    if enc == 0:      # raw: first timestamp, then deltas, 8 bytes each
        out, t = [], 0
        for k, v in enumerate(struct.unpack_from(">%dQ" % ((len(b) - 1) // 8), b, 1)):
            t = v if k == 0 else t + v
            out.append(t)
        return out
    first = struct.unpack_from(">Q", b, 1)[0]
    if enc == 2:      # run-length: first, the one delta (scaled down), how many timestamps
        d, i = _uvarint(b, 9)
        n, _ = _uvarint(b, i)
        d *= div
        return [first + k * d for k in range(n)]
    if enc == 1:      # simple8b-packed deltas (scaled down)
        out, t = [first], first
        for d in _simple8b(b, 9, []):
            t += d * div
            out.append(t)
        return out
    raise TSMError("unknown timestamp encoding %d" % enc)


def integers(b: bytes) -> List[int]:
    if not b:
        return []
    enc = b[0] >> 4
    if enc == 2:      # run-length: first value, the one delta, how many more
        first = _zz(struct.unpack_from(">Q", b, 1)[0])
        d, i = _uvarint(b, 9)
        n, _ = _uvarint(b, i)
        d = _zz(d)
        return [first + k * d for k in range(n + 1)]
    if enc == 0:
        raw = list(struct.unpack_from(">%dQ" % ((len(b) - 1) // 8), b, 1))
    elif enc == 1:    # the first value stands alone, the rest are simple8b-packed
        raw = _simple8b(b, 9, [struct.unpack_from(">Q", b, 1)[0]])
    else:
        raise TSMError("unknown integer encoding %d" % enc)
    out, v = [], 0
    for z in raw:
        v += _zz(z)
        out.append(v)
    return out


def floats(b: bytes, n: int) -> List[float]:
    """Gorilla XOR compression: each value is the previous one XOR a run of meaningful bits."""
    if len(b) < 9:
        return []
    big = int.from_bytes(b[1:], "big")
    size = 8 * (len(b) - 1)
    p = 64
    val = big >> (size - 64)
    if val == UVNAN:
        return []
    out = [val]
    lead = trail = 0
    while len(out) < n:
        if p >= size:
            raise TSMError("float block ends early")
        if not (big >> (size - p - 1)) & 1:          # 0: same as before
            p += 1
            out.append(val)
            continue
        if (big >> (size - p - 2)) & 1:              # 11: new leading-zero count and length
            hdr = (big >> (size - p - 13)) & 0x7FF
            p += 13
            lead, m = hdr >> 6, (hdr & 0x3F) or 64
            trail = 64 - lead - m
        else:                                        # 10: same window as before
            p += 2
        m = 64 - lead - trail
        bits = (big >> (size - p - m)) & ((1 << m) - 1)
        p += m
        val ^= bits << trail
        if val == UVNAN:
            break
        out.append(val)
    return list(struct.unpack(">%dd" % len(out), struct.pack(">%dQ" % len(out), *out)))


def _block(data: bytes) -> Tuple[int, List[int], bytes]:
    typ = data[0]
    n, i = _uvarint(data, 1)
    return typ, times(data[i:i + n]), data[i + n:]


def series(buf: bytes, want: Callable[[bytes, bytes], bool],
           keep: Optional[Callable[[bytes, bytes, int, int], bool]] = None) -> Iterator[Tuple[bytes, bytes, List[int], list]]:
    """(series key, field, timestamps, values) for each block of the wanted series in one TSM file. keep(series key,
    field, first, last time) can pass over a block without decoding it (e.g. days already imported)."""
    if buf[:4] != MAGIC or len(buf) < 13:
        raise TSMError("not a TSM file")
    p = struct.unpack(">Q", buf[-8:])[0]
    end = len(buf) - 8
    if not 5 <= p <= end:
        raise TSMError("bad index offset")
    while p < end:
        kl = struct.unpack_from(">H", buf, p)[0]
        key = buf[p + 2:p + 2 + kl]
        typ, cnt = buf[p + 2 + kl], struct.unpack_from(">H", buf, p + 3 + kl)[0]
        p += 5 + kl
        sk, _, field = key.partition(FIELD_SEP)
        take = typ in (FLOAT, INTEGER) and want(sk, field)
        for _ in range(cnt):
            tmin, tmax, off, size = struct.unpack_from(">qqQI", buf, p)
            p += 28
            if not take or (keep is not None and not keep(sk, field, tmin, tmax)):
                continue
            if off + size > end or size < 5:
                raise TSMError("block outside the file")
            crc, data = struct.unpack_from(">I", buf, off)[0], buf[off + 4:off + size]
            if zlib.crc32(data) != crc:
                raise TSMError("block checksum doesn't match (%s)" % key.decode(errors="replace"))
            btyp, ts, vb = _block(data)
            if btyp != typ or not ts or ts[0] != tmin or ts[-1] != tmax:
                raise TSMError("block doesn't match its index (%s)" % key.decode(errors="replace"))
            vals = floats(vb, len(ts)) if typ == FLOAT else integers(vb)
            if len(vals) != len(ts):
                raise TSMError("block has %d times but %d values (%s)" % (len(ts), len(vals), key.decode(errors="replace")))
            yield sk, field, ts, vals


def measurement(series_key: bytes) -> str:
    """The measurement name of a series key, unescaped ("PV\\ power" -> "PV power"); tags are dropped."""
    out, i, s = [], 0, series_key
    while i < len(s):
        c = s[i:i + 1]
        if c == b"\\" and i + 1 < len(s):
            out.append(s[i + 1:i + 2])
            i += 2
            continue
        if c == b",":
            break
        out.append(c)
        i += 1
    return b"".join(out).decode("utf-8", "replace")


def _shards_in(tf: tarfile.TarFile) -> Iterator[bytes]:
    for m in tf.getmembers():
        if m.isfile() and m.name.endswith(".tsm"):
            if m.size > MAX_TSM:
                raise TSMError("a shard file is too big to read")
            f = tf.extractfile(m)
            if f is not None:
                yield f.read()


def is_backup_zip(path: str) -> bool:
    """A zip that holds an InfluxDB portable backup (manifests and shard archives)."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
    except (zipfile.BadZipFile, OSError):
        return False
    return any(n.endswith(".manifest") for n in names) and any(n.endswith(".tar.gz") for n in names)


def is_backup_dir(path: str) -> bool:
    try:
        names = os.listdir(path)
    except OSError:
        return False
    return any(n.endswith(".manifest") for n in names) and any(n.endswith(".tar.gz") for n in names)


def tsm_files(path: str) -> Iterator[Tuple[str, bytes]]:
    """(shard archive name, TSM file bytes) for each TSM file in a backup zip or an unzipped backup folder. Nothing is
    written to disk: the archives are read in memory, so a crafted path inside them can't land anywhere."""
    if os.path.isdir(path):
        for n in sorted(os.listdir(path)):
            if n.endswith(".tar.gz"):
                with tarfile.open(os.path.join(path, n), "r:gz") as tf:
                    for b in _shards_in(tf):
                        yield n, b
        return
    with zipfile.ZipFile(path) as z:
        for n in sorted(z.namelist()):
            if n.endswith(".tar.gz"):
                with z.open(n) as raw, tarfile.open(fileobj=io.BytesIO(raw.read()), mode="r:gz") as tf:
                    for b in _shards_in(tf):
                        yield os.path.basename(n), b

