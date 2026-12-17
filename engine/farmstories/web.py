"""The farm's web of life, drawn from its own records, and the one number that sums up the farm's nature.

Hear The Wild draws a web of life whose parts light up when its microphone hears them. Farm Stories builds the same
kind of web from everything the farm file holds about the last 12 months: birds heard (by the job they do, from
AVONET traits), wildlife seen or written down on the farm (iNaturalist and the journal; around-the-farm sightings
don't count), the living plants and what their kinds give (flowers, fruit, nitrogen), the weather station's rain,
ponds and drip lines on the map, compost, mulch and soil tests, harvests, and the work people did.

A part is "found" when those records show it; a link is "working" when both its ends are found. How connected the
web is: working links out of all links. It measures what has been recorded, not everything that lives on the farm:
a part with no record may be there unseen, and each missing part says how to look for it.

What a plant gives comes from its kind's genus, from the short list of well-known genera below; a kind's own
attrs.roles (a list of "flowers", "fruit", "nitrogen", "crop") replaces it. Insects are sorted into pollinators,
bug hunters, crop pests and the rest by their names, the same way. Threatened species are never named (the farm file
holds them only as unnamed counts).

The nature score: the plain average of three parts, each 0-100, each shown on its own so the number can always be
taken apart: the biodiversity meter (biodiversity.py), how connected the web is, and progress towards nature
positive (the pact's targets with evidence on the land, the starting year of listening, and the direction once two
full years can be compared). Wording: "measured progress towards nature positive", never a claim to be nature
positive (nature.py).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
from collections import Counter
from typing import Any, Dict, List, Optional, Set, Tuple

from . import biodiversity as _bio
from . import nature as _nature
from . import sightings as _sight

# ------------------------------------------------------------------ what plants give, by genus (general botany)
GENUS_ROLES: Dict[str, Tuple[str, ...]] = {
    # fruit (for birds, bats, people) and their flowers
    "Persea": ("fruit", "crop", "flowers"), "Citrus": ("fruit", "crop", "flowers"), "Annona": ("fruit", "crop"),
    "Syzygium": ("fruit", "flowers"), "Artocarpus": ("fruit", "crop"), "Phyllanthus": ("fruit",),
    "Manilkara": ("fruit", "crop"), "Carica": ("fruit", "crop"), "Mangifera": ("fruit", "crop", "flowers"),
    "Muntingia": ("fruit", "flowers"), "Malus": ("fruit", "crop", "flowers"), "Punica": ("fruit", "flowers"),
    "Synsepalum": ("fruit",), "Musa": ("fruit", "crop", "flowers"), "Prunus": ("fruit", "crop", "flowers"),
    "Tamarindus": ("fruit", "flowers"), "Ficus": ("fruit",), "Ziziphus": ("fruit", "flowers"), "Psidium": ("fruit", "crop"),
    "Morus": ("fruit",), "Garcinia": ("fruit",), "Averrhoa": ("fruit",), "Nephelium": ("fruit", "crop"),
    "Litchi": ("fruit", "crop"), "Durio": ("fruit", "crop"), "Passiflora": ("fruit", "flowers"), "Vitis": ("fruit", "crop"),
    "Rubus": ("fruit",), "Elaeocarpus": ("fruit",), "Terminalia": ("fruit",), "Aegle": ("fruit",), "Limonia": ("fruit",),
    "Coffea": ("fruit", "crop", "flowers"), "Theobroma": ("crop", "flowers"), "Cocos": ("fruit", "crop", "flowers"),
    "Areca": ("crop", "flowers"), "Piper": ("crop",), "Elettaria": ("crop", "flowers"), "Vanilla": ("crop", "flowers"),
    "Myristica": ("crop", "fruit"), "Cinnamomum": ("crop",), "Moringa": ("crop", "flowers", "fruit"),
    # flowers for bees, butterflies and sunbirds
    "Grevillea": ("flowers",), "Plumeria": ("flowers",), "Salvia": ("flowers",), "Cuphea": ("flowers",),
    "Hibiscus": ("flowers",), "Lavandula": ("flowers",), "Catharanthus": ("flowers",), "Nerium": ("flowers",),
    "Bougainvillea": ("flowers",), "Tabebuia": ("flowers",), "Handroanthus": ("flowers",), "Couroupita": ("flowers",),
    "Spathodea": ("flowers",), "Butea": ("flowers", "nitrogen"), "Bombax": ("flowers",), "Ceiba": ("flowers",),
    "Callistemon": ("flowers",), "Melaleuca": ("flowers",), "Ixora": ("flowers",), "Murraya": ("flowers", "fruit"),
    "Azadirachta": ("flowers", "fruit"), "Nyctanthes": ("flowers",), "Wrightia": ("flowers",), "Ocimum": ("flowers",),
    "Tagetes": ("flowers",), "Helianthus": ("flowers",), "Zinnia": ("flowers",), "Cosmos": ("flowers",),
    "Jasminum": ("flowers",), "Lantana": ("flowers",), "Leucas": ("flowers",), "Michelia": ("flowers",),
    "Magnolia": ("flowers",), "Saraca": ("flowers", "nitrogen"), "Lagerstroemia": ("flowers",), "Delonix": ("flowers", "nitrogen"),
    "Peltophorum": ("flowers", "nitrogen"), "Cassia": ("flowers", "nitrogen"), "Senna": ("flowers", "nitrogen"),
    # nitrogen fixers (legumes and a few others)
    "Gliricidia": ("nitrogen", "flowers"), "Millettia": ("nitrogen", "flowers"), "Pongamia": ("nitrogen", "flowers"),
    "Erythrina": ("nitrogen", "flowers"), "Sesbania": ("nitrogen", "flowers"), "Leucaena": ("nitrogen",),
    "Acacia": ("nitrogen", "flowers"), "Vachellia": ("nitrogen", "flowers"), "Albizia": ("nitrogen", "flowers"),
    "Samanea": ("nitrogen", "flowers"), "Dalbergia": ("nitrogen",), "Pterocarpus": ("nitrogen", "flowers"),
    "Inga": ("nitrogen", "fruit"), "Cajanus": ("nitrogen", "crop"), "Crotalaria": ("nitrogen", "flowers"),
    "Mucuna": ("nitrogen",), "Vigna": ("nitrogen", "crop"), "Arachis": ("nitrogen", "crop"), "Casuarina": ("nitrogen",),
    "Alnus": ("nitrogen",), "Calliandra": ("nitrogen", "flowers"), "Desmodium": ("nitrogen",),
}

# insects and other small life, by name (common or scientific, lower case)
POLLINATORS = re.compile(r"\bbees?\b|honey ?bee|bumble|\bapis\b|xylocopa|amegilla|tetragonula|trigona|hover ?fl|syrphid|"
                         r"episyrphus|bee ?fl|bombyli|exoprosop|butterfl|\bmoths?\b|hawkmoth|sphing|macroglossum|skipper|"
                         r"hesperi|nymphal|papilio|pierid|lycaen|danaus|tirumala|euploea|junonia|lampides|ypthima|eurema|"
                         r"catopsilia|graphium|jamides|pansy|\bjezebel|mormon|swallowtail|\bblues?\b|grass yellow|emigrant")
BUG_HUNTERS = re.compile(r"lady ?beetle|ladybird|coccinell|cheilomenes|propylea|menochilus|mantis|mantid|mantod|odonat|"
                         r"dragonfl|damselfl|percher|skimmer|dropwing|dartlet|darter|diplacodes|orthetrum|pantala|crocothemis|"
                         r"trithemis|neurothemis|wasp|ropalidia|polistes|vespa|spider|arane|centipede|scolopend|robber ?fl|"
                         r"asilid|assassin|reduvi|lacewing|chrysop")
PESTS = re.compile(r"borer|weevil|stink ?bug|mealybug|aphid|whitefl|thrip|scale insect|leaf ?beetle|chrysolina|batocera|"
                   r"alcidodes|blosyrus|erthesina|looper|army ?worm|cutworm|fruit ?fl|bactrocera|locust|leaf ?miner|"
                   r"bark beetle|termite")
DECOMPOSERS = re.compile(r"millipede|diplopod|phyllogonostreptus|earthworm|woodlouse|isopod|springtail|dung beetle")
WATER_LIFE = re.compile(r"crab|gecarcinuc|shrimp|prawn|tadpole|water ?strider|diving beetle")

# ------------------------------------------------------------------ the web's parts and links
# id: (label, what it is made of, how to find it when nothing is recorded yet)
NODES: Dict[str, Tuple[str, str, str]] = {
    "rain": ("Rain", "Rain the weather station measured", "Link the weather station, or write the rain in the journal."),
    "water": ("Ponds & water", "Ponds and tanks on the map, drip lines and watering", "Draw the ponds, tanks or drip lines on the farm map."),
    "soil": ("Soil & compost", "Compost heaps, mulching and soil tests", "Record a compost heap, a mulching or a soil test."),
    "nitrogen": ("Nitrogen fixers", "Living plants whose roots feed the soil nitrogen", "Plant a nitrogen fixer such as Gliricidia, Sesbania or Erythrina."),
    "trees": ("Trees & shrubs", "Living trees, shrubs, palms and bamboo", "Add the farm's trees to the map."),
    "flowers": ("Flowering plants", "Living plants whose flowers feed bees, butterflies and sunbirds", "Plant flowers that bloom in different months."),
    "fruit": ("Fruit & seeds", "Living fruiting plants", "Plant fruit trees: figs, jamun and other native fruit feed birds most."),
    "decomposers": ("Fungi & recyclers", "Fungi, snails, millipedes and the clean-up crew", "Photograph mushrooms and snails after rain, with iNaturalist."),
    "pollinators": ("Pollinators", "Bees, butterflies, moths, hoverflies and nectar birds", "Photograph the bees and butterflies on flowers, with iNaturalist."),
    "insects": ("Insects & small life", "Every insect, spider and small creature recorded", "Photograph insects on the farm, with iNaturalist."),
    "bughunters": ("Bug hunters", "Ladybirds, mantises, dragonflies, wasps and spiders", "Look for ladybirds, mantises and dragonflies, and photograph them."),
    "pests": ("Crop pests", "Borers, weevils, stink bugs and other crop eaters recorded", "Write down the pests you see: they are part of the web too."),
    "insectbirds": ("Insect-eating birds", "Birds that hunt insects, heard or seen", "Link a microphone, or record the birds you see."),
    "fruitbirds": ("Fruit & seed birds", "Birds that eat fruit and seeds, and spread them", "Link a microphone, or record the birds you see."),
    "frogs": ("Frogs & water birds", "Frogs, toads, wetland birds and water life", "Listen at the pond after rain, or photograph the frogs."),
    "small": ("Lizards & small mammals", "Lizards, snakes, squirrels, rats and other animals", "Photograph lizards and other animals you see, with iNaturalist."),
    "hunters": ("Owls & hawks", "Birds that hunt rats, snakes and lizards", "Listen at night: owls are easiest to hear."),
    "crops": ("Crops & harvest", "Harvests in the last 12 months, and living crop plants", "Record a harvest on the Harvests page."),
    "people": ("People", "Planting, compost, mulching, harvests, work and the journal", "Write in the journal what was done."),
}
LINKS: List[Tuple[str, str, str]] = [
    ("rain", "water", "fills"), ("rain", "trees", "waters"), ("rain", "soil", "soaks"),
    ("water", "frogs", "home for"), ("water", "crops", "waters"),
    ("soil", "trees", "feeds"), ("soil", "crops", "feeds"), ("nitrogen", "soil", "adds nitrogen"),
    ("decomposers", "soil", "make"), ("trees", "decomposers", "drop leaves for"),
    ("trees", "insects", "shelter"), ("flowers", "pollinators", "nectar"), ("pollinators", "fruit", "pollinate"),
    ("pollinators", "crops", "pollinate"), ("fruit", "fruitbirds", "feeds"), ("fruitbirds", "trees", "plant seeds"),
    ("insects", "insectbirds", "feed"), ("insects", "frogs", "feed"), ("insects", "small", "feed"),
    ("insects", "bughunters", "feed"), ("bughunters", "pests", "keep down"), ("insectbirds", "pests", "eat"),
    ("frogs", "pests", "eat"), ("pests", "crops", "damage"), ("hunters", "small", "hunt"),
    ("crops", "people", "feed"), ("people", "trees", "plant"), ("people", "soil", "compost & mulch"),
]
# How much of a part counts as "well found": kinds recorded in 12 months (records, for rain, water, soil and
# people). Judgement calls for a small, tree-covered farm, as the biodiversity meter's are; farm_meta "web_refs"
# can change them. A part's depth is found/reference, at most 1; a link is as strong as its weaker end.
REFS: Dict[str, float] = {
    "rain": 1, "water": 1, "soil": 6, "nitrogen": 4, "trees": 25, "flowers": 20, "fruit": 15, "decomposers": 15,
    "pollinators": 25, "insects": 60, "bughunters": 12, "pests": 1, "insectbirds": 40, "fruitbirds": 15, "frogs": 10,
    "small": 15, "hunters": 8, "crops": 6, "people": 4,
}
JOB_NODE = {"insects": "insectbirds", "fruit": "fruitbirds", "seeds": "fruitbirds", "nectar": "pollinators",
            "hunters": "hunters", "wetland": "frogs", "cleanup": "decomposers"}
WOODY = {"tree", "shrub", "palm", "bamboo/grass"}


def _genus(name: Optional[str]) -> str:
    return (name or "").strip().split(" ")[0].capitalize()


def plant_roles(sci: Optional[str], attrs: Dict[str, Any]) -> Set[str]:
    """What a plant kind gives: its own attrs.roles if set, else its genus's."""
    own = attrs.get("roles")
    if isinstance(own, list):
        return {str(r) for r in own}
    return set(GENUS_ROLES.get(_genus(sci), ()))


class _Node:
    def __init__(self) -> None:
        self.kinds: Dict[str, str] = {}      # key -> name shown ("" when it must not be named)
        self.how: Dict[str, int] = {}        # heard / seen / planted ... -> records
        self.extra: List[str] = []

    def add(self, key: str, name: Optional[str], how: str, n: int = 1) -> None:
        if key not in self.kinds or (name and not self.kinds[key]):
            self.kinds[key] = name or ""
        self.how[how] = self.how.get(how, 0) + n


_ONE = {"ponds and tanks": "pond or tank", "drip and water lines": "drip or water line", "watering runs": "watering run",
        "compost heaps": "compost heap", "mulchings": "mulching", "soil tests": "soil test", "plantings": "planting",
        "harvests": "harvest", "work days": "work day", "journal entries": "journal entry"}


def _count(n: int, label: str) -> str:
    """ "1 watering run", "3 watering runs". """
    return "%d %s" % (n, _ONE.get(label, label) if n == 1 else label)


def refs(con: sqlite3.Connection) -> Dict[str, float]:
    R = dict(REFS)
    try:
        r = con.execute("SELECT value FROM farm_meta WHERE key = 'web_refs'").fetchone()
        if r and r[0]:
            R.update({k: float(v) for k, v in json.loads(r[0]).items() if k in R and float(v) > 0})
    except (sqlite3.OperationalError, ValueError, TypeError, AttributeError):
        pass
    return R


def web(con: sqlite3.Connection, today: Optional[str] = None) -> Dict[str, Any]:
    """The web of life over the 12 months to today: each part with what was found, each link working or not, and
    how connected the web is."""
    end = dt.date.fromisoformat(today) if today else dt.date.today()
    first = (end - dt.timedelta(days=365)).isoformat()
    last = end.isoformat()
    N = {k: _Node() for k in NODES}
    tr = _nature.traits(con)

    def q(sql: str, *a: Any) -> List[tuple]:
        try:
            return con.execute(sql, a).fetchall()
        except sqlite3.OperationalError:   # an older farm file without that table
            return []

    # birds and others heard by the microphone
    for bid, sci, common, grp, calls, best in q(
            "SELECT bid, scientific, max(common), max(grp), sum(calls), max(best) FROM sound_hours "
            "WHERE day BETWEEN ? AND ? GROUP BY bid", first, last):
        t = tr.get(sci or "", {})
        if t.get("domestic") or _nature.sureness(best or 0, calls or 0) == "check":
            continue
        name = common if sci else None    # a threatened species has no name in the file
        node = JOB_NODE.get(t.get("job") or "")
        if grp == "Amphibia":
            node = "frogs"
        elif grp in ("Mammalia", "Reptilia"):
            node = "small"
        if node:
            N[node].add("h:" + str(bid), name, "heard")

    # wildlife seen or written down on the farm
    from . import counts as _c   # the farm's own day (a time kept in UTC is still the day before before 05:30)
    # `at` a day either side first, so the index leaves out the other years; then the farm's own day exactly
    near = ((end - dt.timedelta(days=366)).isoformat(), (end + dt.timedelta(days=2)).isoformat())
    said: Counter = Counter()     # the same kind comes again and again: its words are sorted once, and count for each
    for inat, words in con.execute(       # not q(): a sighting that can't be read is an error, not a web without wildlife
            "SELECT substr(uid, 1, 5) = 'inat-', json_extract(COALESCE(NULLIF(attrs, ''), '{}'), '$.where', "
            "'$.scientific', '$.what', '$.group') FROM events e WHERE kind='observation' AND e.at >= ? AND e.at < ? AND %s "
            "AND uid NOT LIKE 'htw-%%' AND %s BETWEEN ? AND ? ORDER BY e.fid"
            % (_c.live_event_sql("e"), _c.local_day_sql("e.at", _c.tz_minutes(con))), (*near, first, last)):
        said[(inat, words)] += 1
    for (inat, words), n in said.items():
        where, sci, what, grp = json.loads(words)
        if where == "around":
            continue
        key = (sci or what or "").strip().lower()
        if not key:
            continue
        name = what or sci
        text = " ".join(x for x in (what, sci) if x).lower()
        how = "seen" if inat else "noted"
        node = None
        if grp == "Aves":
            node = JOB_NODE.get((tr.get(sci or "", {}) or {}).get("job") or "")
        elif grp == "Amphibia" or WATER_LIFE.search(text):
            node = "frogs"
        elif grp in ("Reptilia", "Mammalia"):
            node = "small"
        elif grp in ("Fungi", "Mollusca") or DECOMPOSERS.search(text):
            node = "decomposers"
        elif grp in ("Insecta", "Arachnida", "Animalia", "Chilopoda", "Diplopoda"):
            node = ("pollinators" if POLLINATORS.search(text) and not re.search(r"beetle", text) else
                    "bughunters" if BUG_HUNTERS.search(text) else "pests" if PESTS.search(text) else None)
            N["insects"].add("o:" + key, name, how, n)
        if node:
            N[node].add("o:" + key, name, how, n)

    # living plants, by what their kind gives
    for uid, sci, common, form, attrs, pattrs, n, hidden in q(
            "SELECT sp.uid, sp.scientific_name, sp.common_name, sp.growth_form, sp.attrs, p.attrs, COALESCE(p.count, 1), "
            "COALESCE(sp.sensitive, 0) FROM plantings p JOIN species sp ON sp.uid = p.species_uid "
            "WHERE p.status = 'alive' AND p.deleted_at IS NULL"):
        # one kind per scientific name (counts.py: a kind entered twice under two common names counts once), or the
        # kind's own record when it has no scientific name; a kind marked sensitive counts but is never named
        name = None if hidden else (common or sci)
        key = "k:" + ((sci or "").strip().lower() or str(uid))
        sa = json.loads(attrs or "{}") if (attrs or "").startswith("{") else {}
        pa = json.loads(pattrs or "{}") if (pattrs or "").startswith("{") else {}
        roles = plant_roles(sci, sa)
        if "nitrogen_fixer" in (pa.get("functions") or []):
            roles.add("nitrogen")
        nodes = (["trees"] if (form or "").lower() in WOODY else []) + \
            [node for r, node in (("flowers", "flowers"), ("fruit", "fruit"), ("nitrogen", "nitrogen"), ("crop", "crops")) if r in roles]
        for node in nodes:
            N[node].add(key, name, "planted", n)
            if hidden:
                N[node].kinds[key] = ""

    # rain, water, soil, harvests and people's work
    try:   # one record a day (the station's own first): the file can hold two for the same day
        rain = sum(float(w.get("rain_mm") or 0) for w in _sight.weather(con, first, (end + dt.timedelta(days=1)).isoformat()))
    except sqlite3.OperationalError:
        rain = 0.0
    if rain > 0:
        N["rain"].add("rain", None, "measured")
        N["rain"].extra.append("%s mm" % format(round(rain), ","))
    water = q("SELECT count(*) FROM areas WHERE layer = 'water' AND deleted_at IS NULL")[0][0] if q("SELECT 1 FROM areas LIMIT 1") else 0
    lines = q("SELECT count(*) FROM lines WHERE layer LIKE 'irrigation%' AND deleted_at IS NULL")
    runs = q("SELECT count(*) FROM irrigation_runs WHERE substr(COALESCE(started_at, ''), 1, 10) BETWEEN ? AND ?", first, last) or \
        q("SELECT count(*) FROM irrigation_runs")
    for label, n in (("ponds and tanks", water), ("drip and water lines", lines[0][0] if lines else 0),
                     ("watering runs", runs[0][0] if runs else 0)):
        if n:
            N["water"].add(label, None, label, n)
            N["water"].extra.append(_count(n, label))
    compost = q("SELECT count(*) FROM compost_batches WHERE deleted_at IS NULL")
    from . import counts as _c
    mulch = q("SELECT count(*) FROM events e WHERE kind = 'mulched' AND %s AND %s BETWEEN ? AND ?"
              % (_c.live_event_sql("e"), _c.local_day_sql("e.at", _c.tz_minutes(con))), first, last)
    soil = q("SELECT count(*) FROM soil_tests WHERE deleted_at IS NULL") or q("SELECT count(*) FROM soil_tests")
    for label, rows in (("compost heaps", compost), ("mulchings", mulch), ("soil tests", soil)):
        n = rows[0][0] if rows else 0
        if n:
            N["soil"].add(label, None, label, n)
            N["soil"].extra.append(_count(n, label))
    kg = 0.0
    # a kind marked sensitive is counted but never named
    for crop, w in q("SELECT CASE WHEN COALESCE(sp.sensitive, 0) = 1 THEN 'a sensitive kind' ELSE COALESCE(sp.common_name, h.attrs) END, "
                     "h.weight_kg FROM harvest_lots h LEFT JOIN species sp ON sp.uid = h.species_uid "
                     "WHERE h.deleted_at IS NULL AND h.day BETWEEN ? AND ?", first, last):
        kg += float(w or 0)
        N["crops"].add("h:" + str(crop), crop if crop and not str(crop).startswith("{") else None, "harvested")
    if kg:
        N["crops"].extra.append("%s kg harvested" % format(round(kg, 1), "g"))
    # plants put in (counts.planted_between: the plant rows by planting day, a row of several counting each)
    planted = [(sum(_c.planted_between(con, first, (dt.date.fromisoformat(last) + dt.timedelta(days=1)).isoformat()).values()),)]
    # entries people wrote in the window, on the farm's own day (the farm's daily entries are not people's work)
    journal = q("SELECT count(*) FROM journal WHERE deleted_at IS NULL AND kind IS NULL AND %s BETWEEN ? AND ?"
                % _c.local_day_sql("at", _c.tz_minutes(con)), first, last)
    work = q("SELECT count(*) FROM work_days WHERE day BETWEEN ? AND ?", first, last)
    lots = q("SELECT count(*) FROM harvest_lots WHERE deleted_at IS NULL AND day BETWEEN ? AND ?", first, last)
    for label, rows in (("plantings", planted), ("compost heaps", compost), ("mulchings", mulch), ("harvests", lots),
                        ("work days", work), ("journal entries", journal)):
        n = rows[0][0] if rows else 0
        if n:
            N["people"].add(label, None, label, n)
            N["people"].extra.append(_count(n, label))

    R = refs(con)
    nodes = []
    for k, (label, about, hint) in NODES.items():
        x = N[k]
        found = bool(x.kinds)
        amount = (sum(x.how.values()) if k == "soil" else len(x.how) if k == "people" else len(x.kinds))
        depth = round(min(1.0, amount / R[k]), 2) if found else 0.0
        named = sorted({v for v in x.kinds.values() if v}, key=str.lower)
        if k in ("rain", "water", "soil", "people"):
            note = ", ".join(x.extra)
            kinds = None
        else:
            kinds = len(x.kinds)
            if k in ("trees", "flowers", "fruit", "nitrogen"):
                plants = x.how.get("planted", 0)
                note = "%d %s · %d %s" % (kinds, "kind" if kinds == 1 else "kinds", plants, "plant" if plants == 1 else "plants") if found else ""
            elif k == "crops":
                note = ", ".join(x.extra + (["%d %s" % (kinds, "crop" if kinds == 1 else "crops")] if found and not x.extra else []))
            else:
                hw = [("%d heard" % x.how["heard"]) if x.how.get("heard") else "",
                      ("%d seen" % x.how["seen"]) if x.how.get("seen") else "",
                      ("%d written down" % x.how["noted"]) if x.how.get("noted") else ""]
                note = "%d %s" % (kinds, "kind" if kinds == 1 else "kinds") + (" · " + ", ".join(h for h in hw if h) if any(hw) else "") if found else ""
        nodes.append({"id": k, "label": label, "about": about, "found": found, "kinds": kinds, "note": note,
                      "depth": depth, "ref": R[k],
                      "names": named[:40], "more": max(0, len(named) - 40), "unnamed": sum(1 for v in x.kinds.values() if not v) if kinds else 0,
                      "hint": None if found else hint})
    found = {n["id"] for n in nodes if n["found"]}
    depth = {n["id"]: n["depth"] for n in nodes}
    links = []
    for a, b, v in LINKS:
        st = min(depth[a], depth[b])
        links.append({"from": a, "to": b, "verb": v, "working": a in found and b in found, "strength": st,
                      "grade": "strong" if st >= 0.67 else "growing" if st >= 0.34 else "thin" if st > 0 else "missing"})
    working = sum(1 for l in links if l["working"])
    weakest = sorted((l for l in links if l["strength"] < 0.67), key=lambda l: l["strength"])[:3]
    return {"from": first, "to": last, "nodes": nodes, "links": links,
            "connected": {"working": working, "of": len(links), "strong": sum(1 for l in links if l["grade"] == "strong"),
                          "score": round(100 * sum(l["strength"] for l in links) / len(links)) if links else 0,
                          "found": len(found), "parts": len(nodes),
                          "weakest": [{"from": l["from"], "to": l["to"], "verb": l["verb"], "grade": l["grade"]} for l in weakest]},
            "wording": "From the farm's own records of the last 12 months. A part is found when something was heard, "
                       "seen, planted or done, and is as deep as what was found against a modest reference (see "
                       "each part). A link is as strong as its weaker end, and the web's score is the average "
                       "strength of its links. A part with no record may still be there, unseen."}


# ------------------------------------------------------------------ the nature score
POSITIVE_WORD = {"up": "Heading up", "down": "Heading down", "steady": "Holding steady",
                 "starting": "The starting point", "too_early": "Too early to call"}


def positive(con: sqlite3.Connection, n: Optional[Dict[str, Any]] = None, today: Optional[str] = None) -> Dict[str, Any]:
    """Progress towards nature positive, 0-100: the pact's targets with evidence on the land (started counts half),
    the starting year of listening (months with 20+ full days, of 12), and, once two full years of listening can be
    compared, the direction (up 100, steady 50, down 0)."""
    n = n or _nature.overview(con, today)
    ts = n["targets"]["targets"]
    t_score = 100 * sum(1 if t["status"] == "evidence" else 0.5 if t["status"] == "started" else 0 for t in ts) / max(1, len(ts))
    sc = n.get("scorecard")
    ready = sc["starting_year"]["months_ready"] if sc else 0
    base = 100 * ready / 12
    d = n["by_year"]["direction"]
    dir_score = {"up": 100, "steady": 50, "down": 0}.get(d["status"])
    parts = [{"key": "targets", "label": "The pact's targets", "score": round(t_score),
              "note": "%d of %d with evidence on the land, %d started" % (
                  sum(t["status"] == "evidence" for t in ts), len(ts), sum(t["status"] == "started" for t in ts))},
             {"key": "baseline", "label": "The starting year", "score": round(base),
              "note": "%d of 12 months with 20+ full days of listening" % ready},
             {"key": "direction", "label": "Direction", "score": dir_score, "note": d["text"]}]
    got = [p["score"] for p in parts if p["score"] is not None]
    return {"score": round(sum(got) / len(got)) if got else None, "status": d["status"],
            "word": POSITIVE_WORD.get(d["status"], d["status"]), "parts": parts,
            "wording": "Measured progress towards nature positive, never a claim to be nature positive."}


def score(con: sqlite3.Connection, today: Optional[str] = None) -> Dict[str, Any]:
    """The nature score: biodiversity, the web of life and progress towards nature positive, each 0-100, and their
    plain average (parts not measured yet are left out, never counted as zero)."""
    day = dt.date.fromisoformat(today) if today else dt.date.today()
    m = _bio.meter(con, day)
    w = web(con, day.isoformat())
    p = positive(con, _nature.overview(con, day.isoformat()), day.isoformat())
    parts = [
        {"key": "biodiversity", "label": "Biodiversity", "score": m["index"], "band": m["band"],
         "note": "%d of 5 parts measured" % m["measured"], "parts": m["parts"]},
        {"key": "web", "label": "Web of life", "score": w["connected"]["score"],
          "note": "%d of %d links strong, %d working" % (w["connected"]["strong"], w["connected"]["of"], w["connected"]["working"])},
        {"key": "positive", "label": "Towards nature positive", "score": p["score"], "word": p["word"],
         "status": p["status"], "note": p["parts"][0]["note"], "parts": p["parts"]},
    ]
    got = [x["score"] for x in parts if x["score"] is not None]
    idx = round(sum(got) / len(got)) if got else None
    return {"day": day.isoformat(), "score": idx, "band": _bio.band(idx), "parts": parts, "web": w,
            "wording": "One number for the farm's nature: the plain average of its three parts, each shown on its own. "
                       "Measured from the farm's records; a claim of nothing."}
