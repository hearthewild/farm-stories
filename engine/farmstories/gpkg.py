"""Minimal GeoPackage helpers using only the Python standard library.

A GeoPackage is a SQLite file. Geometries are stored as a small "GP" header
followed by standard WKB. We only need to read WKB (to link points to plots and
to export GeoJSON) and to create new GeoPackage files, so no GDAL is required.
"""
from __future__ import annotations

import sqlite3
import struct
from typing import Any, Dict, List, Optional, Tuple

GPKG_APPLICATION_ID = 0x47504B47  # "GPKG"
GPKG_USER_VERSION = 10400

WGS84_WKT = (
    'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563,'
    'AUTHORITY["EPSG","7030"]],AUTHORITY["EPSG","6326"]],PRIMEM["Greenwich",0,'
    'AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,'
    'AUTHORITY["EPSG","9122"]],AUTHORITY["EPSG","4326"]]'
)

_ENVELOPE_BYTES = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}


def split_blob(blob: Optional[bytes]) -> Tuple[Optional[int], Optional[bytes]]:
    """Return (srs_id, wkb) from a GeoPackage geometry blob."""
    if not blob or len(blob) < 8 or blob[:2] != b"GP":
        return None, None
    flags = blob[3]
    little = flags & 1
    env = _ENVELOPE_BYTES.get((flags >> 1) & 7, 0)
    empty = (flags >> 4) & 1
    srs_id = struct.unpack("<i" if little else ">i", blob[4:8])[0]
    if empty:
        return srs_id, None
    return srs_id, bytes(blob[8 + env:])


def make_blob(wkb: bytes, srs_id: int = 4326) -> bytes:
    """Wrap WKB in a GeoPackage header (little endian, no envelope)."""
    return b"GP" + bytes([0, 1]) + struct.pack("<i", srs_id) + wkb


def geojson_to_wkb(g: Dict[str, Any]) -> bytes:
    """GeoJSON Point, LineString, Polygon (and their Multi forms) to 2D little-endian WKB."""
    t = g["type"]
    pt = lambda c: struct.pack("<dd", float(c[0]), float(c[1]))  # noqa: E731
    seq = lambda cs: struct.pack("<I", len(cs)) + b"".join(pt(c) for c in cs)  # noqa: E731
    if t == "Point":
        return struct.pack("<BI", 1, 1) + pt(g["coordinates"])
    if t == "LineString":
        return struct.pack("<BI", 1, 2) + seq(g["coordinates"])
    if t == "Polygon":
        return struct.pack("<BII", 1, 3, len(g["coordinates"])) + b"".join(seq(r) for r in g["coordinates"])
    if t in ("MultiPoint", "MultiLineString", "MultiPolygon"):
        sub = {"MultiPoint": "Point", "MultiLineString": "LineString", "MultiPolygon": "Polygon"}[t]
        code = {"MultiPoint": 4, "MultiLineString": 5, "MultiPolygon": 6}[t]
        return struct.pack("<BII", 1, code, len(g["coordinates"])) + \
            b"".join(geojson_to_wkb({"type": sub, "coordinates": c}) for c in g["coordinates"])
    raise ValueError("geometry type %s isn't kept" % t)


# ---------------------------------------------------------------- WKB reading

def parse_wkb(wkb: bytes) -> Optional[Dict[str, Any]]:
    """Parse WKB (ISO or EWKB, 2D/Z/M/ZM) into a GeoJSON geometry dict."""
    if not wkb:
        return None
    geom, _ = _read(wkb, 0)
    return geom


def _read(b: bytes, o: int) -> Tuple[Dict[str, Any], int]:
    end = "<" if b[o] == 1 else ">"
    o += 1
    (t,) = struct.unpack_from(end + "I", b, o)
    o += 4
    has_z = has_m = False
    if t & 0x80000000:  # EWKB Z
        has_z = True
    if t & 0x40000000:  # EWKB M
        has_m = True
    if t & 0x20000000:  # EWKB SRID
        o += 4
    t &= 0x0FFFFFFF
    if 1000 <= t < 4000:
        mod = t // 1000
        has_z = has_z or mod in (1, 3)
        has_m = has_m or mod in (2, 3)
        t %= 1000
    dims = 2 + has_z + has_m
    fmt = end + "d" * dims

    def point(off: int) -> Tuple[List[float], int]:
        vals = struct.unpack_from(fmt, b, off)
        coords = [vals[0], vals[1]] + ([vals[2]] if has_z else [])
        return coords, off + 8 * dims

    def ring(off: int) -> Tuple[List[List[float]], int]:
        (n,) = struct.unpack_from(end + "I", b, off)
        off += 4
        pts = []
        for _ in range(n):
            p, off = point(off)
            pts.append(p)
        return pts, off

    if t == 1:
        c, o = point(o)
        return {"type": "Point", "coordinates": c}, o
    if t == 2:
        c, o = ring(o)
        return {"type": "LineString", "coordinates": c}, o
    if t == 3:
        (n,) = struct.unpack_from(end + "I", b, o)
        o += 4
        rings = []
        for _ in range(n):
            r, o = ring(o)
            rings.append(r)
        return {"type": "Polygon", "coordinates": rings}, o
    if t in (4, 5, 6, 7):
        (n,) = struct.unpack_from(end + "I", b, o)
        o += 4
        parts = []
        for _ in range(n):
            g, o = _read(b, o)
            parts.append(g)
        if t == 7:
            return {"type": "GeometryCollection", "geometries": parts}, o
        name = {4: "MultiPoint", 5: "MultiLineString", 6: "MultiPolygon"}[t]
        return {"type": name, "coordinates": [p["coordinates"] for p in parts]}, o
    raise ValueError("Unsupported WKB geometry type %d" % t)


def blob_to_geojson(blob: Optional[bytes]) -> Optional[Dict[str, Any]]:
    _, wkb = split_blob(blob)
    g = parse_wkb(wkb) if wkb else None
    # QGIS keeps most shapes as "multi" ones holding a single part: read as the plain shape they are, or the map and its
    # tools would pass them by
    if g and g["type"] in ("MultiPoint", "MultiLineString", "MultiPolygon") and len(g["coordinates"]) == 1:
        return {"type": g["type"][5:], "coordinates": g["coordinates"][0]}
    return g


def geometry_kind(geom: Optional[Dict[str, Any]]) -> str:
    """'point', 'line', 'area' or 'none'."""
    if not geom:
        return "none"
    t = geom["type"]
    if t in ("Point", "MultiPoint"):
        return "point"
    if t in ("LineString", "MultiLineString"):
        return "line"
    return "area"


# ---------------------------------------------------------------- geometry ops

def _ring_contains(ring: List[List[float]], x: float, y: float) -> bool:
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-30) + xi:
            inside = not inside
        j = i
    return inside


def polygon_contains(geom: Optional[Dict[str, Any]], x: float, y: float) -> bool:
    if not geom:
        return False
    polys = []
    if geom["type"] == "Polygon":
        polys = [geom["coordinates"]]
    elif geom["type"] == "MultiPolygon":
        polys = geom["coordinates"]
    for rings in polys:
        if rings and _ring_contains(rings[0], x, y) and not any(
            _ring_contains(h, x, y) for h in rings[1:]
        ):
            return True
    return False


# ---------------------------------------------------------------- writing

def init_geopackage(con: sqlite3.Connection) -> None:
    """Create the core GeoPackage tables in an empty SQLite database."""
    con.execute("PRAGMA application_id = %d" % GPKG_APPLICATION_ID)
    con.execute("PRAGMA user_version = %d" % GPKG_USER_VERSION)
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS gpkg_spatial_ref_sys (
          srs_name TEXT NOT NULL, srs_id INTEGER PRIMARY KEY,
          organization TEXT NOT NULL, organization_coordsys_id INTEGER NOT NULL,
          definition TEXT NOT NULL, description TEXT);
        CREATE TABLE IF NOT EXISTS gpkg_contents (
          table_name TEXT NOT NULL PRIMARY KEY, data_type TEXT NOT NULL,
          identifier TEXT UNIQUE, description TEXT DEFAULT '',
          last_change DATETIME NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
          min_x DOUBLE, min_y DOUBLE, max_x DOUBLE, max_y DOUBLE,
          srs_id INTEGER REFERENCES gpkg_spatial_ref_sys(srs_id));
        CREATE TABLE IF NOT EXISTS gpkg_geometry_columns (
          table_name TEXT NOT NULL, column_name TEXT NOT NULL,
          geometry_type_name TEXT NOT NULL, srs_id INTEGER NOT NULL,
          z TINYINT NOT NULL, m TINYINT NOT NULL,
          CONSTRAINT pk_geom_cols PRIMARY KEY (table_name, column_name),
          CONSTRAINT fk_gc_tn FOREIGN KEY (table_name) REFERENCES gpkg_contents(table_name),
          CONSTRAINT fk_gc_srs FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys(srs_id));
        """
    )
    con.executemany(
        "INSERT OR IGNORE INTO gpkg_spatial_ref_sys VALUES (?,?,?,?,?,?)",
        [
            ("Undefined cartesian SRS", -1, "NONE", -1, "undefined", None),
            ("Undefined geographic SRS", 0, "NONE", 0, "undefined", None),
            ("WGS 84 geodetic", 4326, "EPSG", 4326, WGS84_WKT, "longitude/latitude WGS 84"),
        ],
    )


def register_table(con: sqlite3.Connection, table: str, spatial: bool, description: str = "") -> None:
    con.execute(
        "INSERT OR REPLACE INTO gpkg_contents (table_name, data_type, identifier, description, srs_id) "
        "VALUES (?,?,?,?,?)",
        (table, "features" if spatial else "attributes", table, description, 4326 if spatial else None),
    )
    if spatial:
        # GEOMETRY + optional Z: one table can hold points, lines and areas.
        con.execute(
            "INSERT OR REPLACE INTO gpkg_geometry_columns VALUES (?,?,?,?,?,?)",
            (table, "geom", "GEOMETRY", 4326, 2, 0),
        )
