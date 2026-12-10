"""Drone photo maps: the farm seen from a few tens of metres up, a few centimetres a dot.

Fly the farm with any drone, stitch the photos into a photo map (orthophoto) in OpenDroneMap, WebODM or any
drone-mapping app, and export it as a GeoTIFF. Import that here, with the surface model (DSM) or terrain model
(DTM) GeoTIFF too if the app made one. Each import is a "flight", kept for good in the farm's media folder
(drone/<date>/), so flights can be compared over the years:
- photo.tif: the photo map cut to the farm and a margin, on its own grid at full sharpness (JPEG inside, with a mask);
- photo.webp: the picture the map shows, on the map's own grid (web mercator), at most MAX_PX a side, see-through
  outside the farm and its margin;
- surface.tif: the surface model cut to the farm, at ARCHIVE_DEM_M a cell (or the drone's, if coarser);
- ground.json / ground.f32: a 1 m grid of the ground, which contours.py draws its lines from. A terrain model is
  used as it is. A surface model has trees, sheds and the like taken out first (a grey-scale "opening": anything
  narrower than GROUND_WINDOW_M is cut back to the ground around it), then both are lightly smoothed.
- flight.json: when it was flown, where the picture goes on the map, and what was imported.

Needs rasterio (BSD-3-Clause; its wheels carry GDAL and PROJ, both MIT) and numpy (BSD-3-Clause), imported only
here, so the rest of the engine runs without them. Listing flights needs neither."""
import json
import math
import os
import re
import shutil
import warnings
from datetime import date, datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .contours import Grid, farm_box

MARGIN_M = 20.0            # land kept around the farm's outline
MAX_PX = 4096              # longest side of the picture the map shows (well inside what any GPU takes)
ARCHIVE_DEM_M = 0.2        # the surface model is kept this fine (or as the drone made it, if coarser)
GROUND_CELL_M = 1.0        # the ground grid contours are drawn from
GROUND_MAX_CELLS = 1500    # cells a side, at most: bigger land gets a coarser ground grid
GROUND_WINDOW_M = 11.0     # a DSM's trees and buildings narrower than this are taken out to find the ground
FLIGHT_ID = re.compile(r"^\d{4}-\d{2}-\d{2}(-\d{1,2})?$")
R = 6378137.0
Rings = Sequence[Sequence[Tuple[float, float]]]


def available() -> Optional[str]:
    """None when drone photo maps can be imported on this computer, else what is missing."""
    try:
        import numpy  # noqa: F401
        import rasterio  # noqa: F401
    except ImportError:
        return ("Importing drone photo maps needs two free add-ons, rasterio and numpy. On the farm computer run: "
                "pip install rasterio numpy (in the engine's Python), then restart the farm.")
    return None


def drone_dir(media_dir: str) -> str:
    return os.path.join(media_dir, "drone")


def flight_dir(media_dir: str, fid: str) -> str:
    if not FLIGHT_ID.match(fid):
        raise ValueError("no such flight")
    return os.path.join(drone_dir(media_dir), fid)


def flights(media_dir: str) -> List[Dict[str, Any]]:
    """Every kept flight, oldest first."""
    d = drone_dir(media_dir)
    out = []
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not FLIGHT_ID.match(name):
            continue
        try:
            with open(os.path.join(d, name, "flight.json"), encoding="utf-8") as f:
                fl = json.load(f)
        except (OSError, ValueError):
            continue
        if fl.get("id") == name:
            out.append(fl)
    out.sort(key=lambda x: (x.get("date", ""), x["id"]))
    return out


def _save_flight(folder: str, fl: Dict[str, Any]) -> None:
    tmp = os.path.join(folder, "flight.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(fl, f, indent=1)
    os.replace(tmp, os.path.join(folder, "flight.json"))


def _day(s: Any) -> str:
    try:
        d = date.fromisoformat(str(s))
    except ValueError:
        raise ValueError("give the day the drone flew, like 2026-12-01")
    if d > date.today():
        raise ValueError("the flight's day is in the future")
    return d.isoformat()


def set_date(media_dir: str, fid: str, day: str) -> Dict[str, Any]:
    """Corrects a flight's day (its folder keeps the name it was imported with)."""
    folder = flight_dir(media_dir, fid)
    fl = next((x for x in flights(media_dir) if x["id"] == fid), None)
    if not fl:
        raise ValueError("no such flight")
    fl["date"] = _day(day)
    _save_flight(folder, fl)
    return fl


def remove(media_dir: str, fid: str) -> Dict[str, Any]:
    """Takes a flight off the map. Nothing is erased: its folder moves to drone/removed/."""
    folder = flight_dir(media_dir, fid)
    if not os.path.isdir(folder):
        raise ValueError("no such flight")
    away = os.path.join(drone_dir(media_dir), "removed")
    os.makedirs(away, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    os.replace(folder, os.path.join(away, "%s-removed-%s" % (fid, stamp)))
    return {"removed": fid}


# ------------------------------------------------------------------ looking at a GeoTIFF
def _metres_per_unit(crs: Any, lat: float) -> float:
    if crs.is_geographic:
        return 111320 * math.cos(math.radians(lat))
    try:
        return float(crs.linear_units_factor[1])
    except Exception:  # noqa: BLE001 - unknown units: take metres
        return 1.0


def _centre_lat(src: Any) -> float:
    from rasterio.warp import transform
    cx, cy = (src.bounds.left + src.bounds.right) / 2, (src.bounds.bottom + src.bounds.top) / 2
    _, ys = transform(src.crs, "EPSG:4326", [cx], [cy])
    return ys[0]


def _kind(src: Any, name: str) -> str:
    """photo, dsm or dtm."""
    ci = [getattr(c, "name", "") for c in src.colorinterp]
    colour = [k for k, c in enumerate(ci) if not c.endswith("alpha")]
    dt = src.dtypes[0]
    if len(colour) >= 3 and dt in ("uint8", "uint16"):
        return "photo"
    if len(colour) == 1 and dt.startswith("float"):
        return "dtm" if re.search(r"dtm|terrain|bare", name.lower()) else "dsm"
    if len(colour) == 1 and dt == "uint8":
        return "photo"                      # a grey picture
    if len(colour) == 1:
        return "dsm"                        # heights stored as whole numbers
    raise ValueError("%s doesn't look like a photo map or a surface model (%d bands of %s)" % (name, src.count, dt))


def _date_of(src: Any, name: str) -> Optional[str]:
    t = src.tags().get("TIFFTAG_DATETIME") or ""
    m = re.match(r"(\d{4})[:-](\d{2})[:-](\d{2})", t)
    if not m:
        m = re.search(r"(20\d{2})[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])(?!\d)", name)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return None
    return None


def _covers(src: Any, rings: Rings) -> float:
    """How much of the farm's box the GeoTIFF covers, 0 to 1."""
    from rasterio.warp import transform_bounds
    box = farm_box(rings, 0)
    b = transform_bounds("EPSG:4326", src.crs, *box, densify_pts=21)
    sb = src.bounds
    w = max(0.0, min(b[2], sb.right) - max(b[0], sb.left))
    h = max(0.0, min(b[3], sb.top) - max(b[1], sb.bottom))
    area = (b[2] - b[0]) * (b[3] - b[1])
    return round(w * h / area, 3) if area > 0 else 0.0


def inspect(path: str, rings: Optional[Rings] = None, name: Optional[str] = None) -> Dict[str, Any]:
    """What a GeoTIFF is: a photo map or a surface model, how sharp, which day, and how much of the farm it covers."""
    import rasterio
    name = name or os.path.basename(path)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            src = rasterio.open(path)
        except rasterio.errors.RasterioIOError:
            raise ValueError("%s isn't a GeoTIFF that can be read" % name)
    with src:
        if not src.crs:
            raise ValueError("%s has no map position. Export the photo map from the drone app as a GeoTIFF "
                             "(with its coordinate system), not as a plain picture." % name)
        kind = _kind(src, name)
        lat = _centre_lat(src)
        gsd_m = abs(src.res[0]) * _metres_per_unit(src.crs, lat)
        out = {"name": name, "kind": kind, "bands": src.count, "dtype": src.dtypes[0], "width": src.width,
               "height": src.height, "gsd_cm": round(gsd_m * 100, 1), "date": _date_of(src, name),
               "crs": src.crs.to_string()}
        if rings:
            out["covers"] = _covers(src, rings)
    return out


# ------------------------------------------------------------------ the farm's shape on a grid
def _mercator(lon: float, lat: float) -> Tuple[float, float]:
    return R * math.radians(lon), R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def _lonlat(x: float, y: float) -> List[float]:
    return [round(math.degrees(x / R), 7), round(math.degrees(2 * math.atan(math.exp(y / R)) - math.pi / 2), 7)]


def _farm_mask(rings: Rings, transform: Any, shape: Tuple[int, int], margin: float) -> Any:
    """1 on the farm and within `margin` (grid units) of it, else 0: the outline filled, plus a band along every
    edge and a disc at every corner (the outline grown by the margin, without needing a geometry library)."""
    from rasterio.features import rasterize
    shapes = []
    for ring in rings:
        pts = [_mercator(x, y) for x, y in ring]
        if len(pts) < 3:
            continue
        if pts[0] != pts[-1]:
            pts.append(pts[0])
        shapes.append(({"type": "Polygon", "coordinates": [pts]}, 1))
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            L = math.hypot(x1 - x0, y1 - y0)
            if L == 0:
                continue
            nx, ny = -(y1 - y0) / L * margin, (x1 - x0) / L * margin
            shapes.append(({"type": "Polygon", "coordinates": [[(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                                                                (x1 - nx, y1 - ny), (x0 - nx, y0 - ny), (x0 + nx, y0 + ny)]]}, 1))
        for x0, y0 in pts[:-1]:
            disc = [(x0 + margin * math.cos(a * math.pi / 12), y0 + margin * math.sin(a * math.pi / 12)) for a in range(25)]
            shapes.append(({"type": "Polygon", "coordinates": [disc]}, 1))
    if not shapes:
        raise ValueError("draw the farm's boundary or plots on the map first, so the photo can be cut to the farm")
    return rasterize(shapes, out_shape=shape, transform=transform, fill=0, dtype="uint8", all_touched=True)


def _box_3857(rings: Rings, margin_m: float) -> Tuple[float, float, float, float, float]:
    """The farm's box with a margin, in web-mercator metres, and the latitude in its middle."""
    w, s, e, n = farm_box(rings, margin_m)
    x0, y0 = _mercator(w, s)
    x1, y1 = _mercator(e, n)
    return x0, y0, x1, y1, (s + n) / 2


def _stretch(a: Any, lo: float, hi: float) -> Any:
    import numpy as np
    return np.clip((a.astype("float32") - lo) * (255.0 / max(1e-6, hi - lo)), 0, 255).astype("uint8")


def _levels(src: Any, bands: List[int]) -> Optional[Tuple[float, float]]:
    """For 16-bit photos: the darkest and brightest (2nd and 98th percentile) values, from a small copy."""
    import numpy as np
    if src.dtypes[0] == "uint8":
        return None
    k = max(1, max(src.width, src.height) // 1024)
    small = src.read(bands, out_shape=(len(bands), max(1, src.height // k), max(1, src.width // k)), masked=True)
    vals = small.compressed()
    if not vals.size:
        return 0.0, 65535.0
    return float(np.percentile(vals, 2)), float(np.percentile(vals, 98))


def _colour_bands(src: Any) -> List[int]:
    ci = [getattr(c, "name", "") for c in src.colorinterp]
    colour = [k + 1 for k, c in enumerate(ci) if not c.endswith("alpha")]
    return colour[:3] if len(colour) >= 3 else colour[:1] * 3


# ------------------------------------------------------------------ importing a flight
def _archive_photo(src: Any, win: Any, out: str, bands: List[int], levels: Optional[Tuple[float, float]]) -> None:
    """The photo map cut to the window, on its own grid, JPEG inside a GeoTIFF with a mask, a block at a time."""
    import numpy as np
    import rasterio
    from rasterio.windows import Window
    w, h = int(win.width), int(win.height)
    prof = {"driver": "GTiff", "width": w, "height": h, "count": 3, "dtype": "uint8", "crs": src.crs,
            "transform": src.window_transform(win), "tiled": True, "blockxsize": 512, "blockysize": 512,
            "compress": "JPEG", "photometric": "YCBCR", "jpeg_quality": 90, "bigtiff": "IF_SAFER"}
    with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True), rasterio.open(out, "w", **prof) as dst:
        step = 1024
        for r in range(0, h, step):
            n = min(step, h - r)
            part = Window(win.col_off, win.row_off + r, w, n)
            rgb = src.read(bands, window=part)
            if levels:
                rgb = _stretch(rgb, *levels)
            mask = src.read_masks(bands[0], window=part)
            rgb = np.where(mask[None, :, :] > 0, rgb, 0).astype("uint8")
            dst.write(rgb, window=Window(0, r, w, n))
            dst.write_mask(mask, window=Window(0, r, w, n))


def _map_picture(src: Any, rings: Rings, out: str, bands: List[int], levels: Optional[Tuple[float, float]],
                 gsd_m: float) -> Dict[str, Any]:
    """The picture the map shows: on web mercator over the farm and its margin, see-through elsewhere."""
    import numpy as np
    import rasterio
    import rasterio.shutil
    from affine import Affine
    from rasterio.enums import Resampling
    from rasterio.io import MemoryFile
    from rasterio.vrt import WarpedVRT
    x0, y0, x1, y1, lat = _box_3857(rings, MARGIN_M)
    k = 1 / math.cos(math.radians(lat))                     # web-mercator metres per ground metre here
    res = max(gsd_m * k, max(x1 - x0, y1 - y0) / MAX_PX)
    w, h = int(math.ceil((x1 - x0) / res)), int(math.ceil((y1 - y0) / res))
    tr = Affine(res, 0, x0, 0, -res, y1)
    shrink = res / (gsd_m * k)
    # Where the photo has no picture: its own alpha band (OpenDroneMap's way) if it has one, else one GDAL adds from
    # its no-data value or mask.
    own = [k + 1 for k, c in enumerate(src.colorinterp) if getattr(c, "name", "") == "alpha"]
    with WarpedVRT(src, crs="EPSG:3857", transform=tr, width=w, height=h, add_alpha=not own,
                   resampling=Resampling.average if shrink > 1.5 else Resampling.bilinear) as vrt:
        rgb = vrt.read(bands)
        alpha = vrt.read(own[0] if own else vrt.count)
    if levels:
        rgb = _stretch(rgb, *levels)
    farm = _farm_mask(rings, tr, (h, w), MARGIN_M * k)
    alpha = np.where(farm > 0, alpha, 0).astype("uint8")
    if not alpha.any():
        raise ValueError("the photo map doesn't reach the farm's mapped land")
    rgb = np.where(alpha[None, :, :] > 0, rgb, 0).astype("uint8")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")               # a picture with no map position, on purpose
        with rasterio.Env(GDAL_PAM_ENABLED="NO"), MemoryFile() as mf:
            with mf.open(driver="GTiff", width=w, height=h, count=4, dtype="uint8") as tmp:
                tmp.write(np.concatenate([rgb, alpha[None, :, :]]))
                rasterio.shutil.copy(tmp, out, driver="WEBP", QUALITY=85)
    return {"corners": [_lonlat(x0, y1), _lonlat(x1, y1), _lonlat(x1, y0), _lonlat(x0, y0)], "px": [w, h],
            "shown_cm": round(res / k * 100, 1)}


def _filter(a: Any, k: int, fn: str) -> Any:
    """Minimum or maximum over a k x k square around each cell (two passes, one per direction)."""
    import numpy as np
    from numpy.lib.stride_tricks import sliding_window_view
    p = k // 2
    b = np.pad(a, p, mode="edge")
    red = np.min if fn == "min" else np.max
    b = red(sliding_window_view(b, k, axis=1), axis=-1)
    return red(sliding_window_view(b, k, axis=0), axis=-1)


def _mean3(a: Any) -> Any:
    """Each cell the mean of the 3 x 3 cells around it that have a height (NaN stays NaN)."""
    import numpy as np
    from numpy.lib.stride_tricks import sliding_window_view
    ok = ~np.isnan(a)
    v = np.pad(np.where(ok, a, 0.0), 1, mode="edge")
    n = np.pad(ok.astype("float32"), 1, mode="edge")
    s = sliding_window_view(v, (3, 3)).sum(axis=(-1, -2))
    c = sliding_window_view(n, (3, 3)).sum(axis=(-1, -2))
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(ok, s / np.maximum(c, 1), np.nan).astype("float32")


def ground_from(z: Any, kind: str, cell_m: float) -> Any:
    """The ground under a height grid: a DSM's trees and buildings cut back (grey-scale opening), then smoothed."""
    import numpy as np
    z = z.astype("float32")
    gaps = np.isnan(z)
    if kind == "dsm":
        k = max(3, int(round(GROUND_WINDOW_M / cell_m)) | 1)
        low = _filter(np.where(gaps, np.inf, z), k, "min")
        low = np.where(np.isinf(low), -np.inf, low)
        z = _filter(low, k, "max")
        z = np.where(gaps | np.isinf(z), np.nan, z).astype("float32")
    return _mean3(_mean3(z))


def _heights(dem: Any, crs: Any, tr: Any, w: int, h: int) -> Any:
    """The surface model on another grid (averaging when the new cells are bigger), NaN where it has no height."""
    import numpy as np
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT
    with WarpedVRT(dem, crs=crs, transform=tr, width=w, height=h, nodata=float("nan"), resampling=Resampling.average) as vrt:
        z = vrt.read(1).astype("float32")
        z[vrt.read_masks(1) == 0] = np.nan
    z[~np.isfinite(z)] = np.nan
    return z


def _surface(dem: Any, rings: Rings, folder: str, kind: str) -> Dict[str, Any]:
    """Keeps the surface model cut to the farm, and the ground grid made from it."""
    import numpy as np
    import rasterio
    from affine import Affine
    from rasterio.warp import transform_bounds
    lat = _centre_lat(dem)
    unit = _metres_per_unit(dem.crs, lat)
    # 1. the surface model itself, cut to the farm, no finer than ARCHIVE_DEM_M
    b = transform_bounds("EPSG:4326", dem.crs, *farm_box(rings, MARGIN_M), densify_pts=21)
    res = max(abs(dem.res[0]), ARCHIVE_DEM_M / unit)
    w, h = int(math.ceil((b[2] - b[0]) / res)), int(math.ceil((b[3] - b[1]) / res))
    tr = Affine(res, 0, b[0], 0, -res, b[3])
    z = _heights(dem, dem.crs, tr, w, h)
    if np.isnan(z).all():
        raise ValueError("the surface model doesn't reach the farm's mapped land")
    prof = {"driver": "GTiff", "width": w, "height": h, "count": 1, "dtype": "float32", "crs": dem.crs, "transform": tr,
            "nodata": float("nan"), "tiled": True, "blockxsize": 256, "blockysize": 256, "compress": "DEFLATE", "predictor": 3}
    with rasterio.open(os.path.join(folder, "surface.tif"), "w", **prof) as dst:
        dst.write(z, 1)
    # 2. the ground, on a web-mercator grid of about GROUND_CELL_M
    x0, y0, x1, y1, lat = _box_3857(rings, MARGIN_M)
    k = 1 / math.cos(math.radians(lat))
    cell_m = max(GROUND_CELL_M, max(x1 - x0, y1 - y0) / k / GROUND_MAX_CELLS)
    gres = cell_m * k
    gw, gh = int(math.ceil((x1 - x0) / gres)), int(math.ceil((y1 - y0) / gres))
    gtr = Affine(gres, 0, x0, 0, -gres, y1)
    g = _heights(dem, "EPSG:3857", gtr, gw, gh)
    ground = ground_from(g, kind, cell_m)
    # cut to the farm like the photo (after the trees are taken out, so the edges still see their neighbours)
    ground[_farm_mask(rings, gtr, (gh, gw), MARGIN_M * k) == 0] = np.nan
    Grid("EPSG:3857", x0, y1, gres, -gres, gw, gh, ground.ravel().tolist()).save(
        folder, "ground", {"source": "drone", "kind": kind, "cell_m": round(cell_m, 2),
                           "made": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    return {"kind": kind, "cell_m": round(cell_m, 2)}


def import_flight(paths: Sequence[str], rings: Rings, media_dir: str, flown_on: Optional[str] = None,
                  names: Optional[Sequence[str]] = None, progress: Callable[[str], None] = lambda s: None) -> Dict[str, Any]:
    """Imports one flight: a photo map GeoTIFF, and its surface or terrain model if given. Returns the flight."""
    import rasterio
    from rasterio.warp import transform_bounds
    from rasterio.windows import Window, from_bounds
    if not rings:
        raise ValueError("draw the farm's boundary or plots on the map first, so the photo can be cut to the farm")
    names = list(names or [os.path.basename(p) for p in paths])
    progress("Looking at the files")
    info = [inspect(p, rings, n) for p, n in zip(paths, names)]
    photos = [k for k, i in enumerate(info) if i["kind"] == "photo"]
    if len(photos) != 1:
        raise ValueError("choose one photo map (the orthophoto GeoTIFF)" if not photos else
                         "choose just one photo map per flight (%s)" % ", ".join(names[k] for k in photos))
    pk = photos[0]
    if info[pk]["covers"] < 0.05:
        raise ValueError("%s doesn't cover the farm: it is somewhere else, or the farm's outline is" % names[pk])
    dems = [k for k, i in enumerate(info) if i["kind"] in ("dsm", "dtm")]
    dk = next((k for k in dems if info[k]["kind"] == "dtm"), dems[0] if dems else None)
    day = _day(flown_on or info[pk]["date"] or "")
    root = drone_dir(media_dir)
    os.makedirs(root, exist_ok=True)
    fid, n = day, 1
    while os.path.exists(os.path.join(root, fid)):
        n += 1
        fid = "%s-%d" % (day, n)
    part = os.path.join(root, "." + fid + ".part")
    shutil.rmtree(part, ignore_errors=True)
    os.makedirs(part)
    try:
        with rasterio.open(paths[pk]) as src:
            bands = _colour_bands(src)
            levels = _levels(src, bands)
            gsd_m = info[pk]["gsd_cm"] / 100
            b = transform_bounds("EPSG:4326", src.crs, *farm_box(rings, MARGIN_M), densify_pts=21)
            win = from_bounds(*b, transform=src.transform).round_offsets().round_lengths()
            win = win.intersection(Window(0, 0, src.width, src.height))
            progress("Keeping the photo map, cut to the farm")
            _archive_photo(src, win, os.path.join(part, "photo.tif"), bands, levels)
            progress("Making the map picture")
            pic = _map_picture(src, rings, os.path.join(part, "photo.webp"), bands, levels, gsd_m)
        ground = None
        if dk is not None:
            progress("Finding the lie of the land")
            with rasterio.open(paths[dk]) as dem:
                ground = _surface(dem, rings, part, info[dk]["kind"])
        fl = {"id": fid, "date": day, "imported": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "photo": {"from": names[pk], "gsd_cm": info[pk]["gsd_cm"], "covers": info[pk]["covers"]},
              "picture": "photo.webp", **pic, "archive": "photo.tif",
              "surface": {"from": names[dk], "kind": info[dk]["kind"], "gsd_cm": info[dk]["gsd_cm"]} if dk is not None else None,
              "ground": ground}
        _save_flight(part, fl)
        os.replace(part, os.path.join(root, fid))
    except BaseException:
        shutil.rmtree(part, ignore_errors=True)
        raise
    return fl
