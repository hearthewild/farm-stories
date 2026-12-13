"""A made-up demo farm, to show what Farm Stories does without anyone's real farm in it.

    python -m farmstories demo "Sunbird Hollow (demo).gpkg"

Everything in it is invented: the farm, its place on the map (a hillside in the coffee and pepper country of the
Western Ghats, at coordinates picked for the demo), the people, their pay, the money, the harvests, the weather and
the wildlife. Only common, non-threatened wild species are named. It is written through the engine's own functions
(shapes, plants, the registers, the journal, the station's day roll-up, the bird days, the planner), so it stays a
valid farm file as the schema grows. It is built from a seed, so the same day gives the same farm, and everything is
dated back from `today`: the demo always looks lived in up to yesterday.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import random
import sqlite3
import uuid
from typing import Any, Dict, List, Optional, Tuple

from . import birds as _birds
from . import controls as _controls
from . import boards as _boards
from . import book as _book
from . import daybook as _daybook
from . import expenses as _ex
from . import farmwork as _fw
from . import journal as _journal
from . import location as _location
from . import planner as _planner
from . import places as _places
from . import plants as _plants
from . import schema as _schema
from . import shapes as _shapes
from . import solar as _solar
from . import sightings as _sight
from . import station as _station
from . import tasks as _tasks
from . import water as _water
from .sync import FarmSync, _set_farm_numbers

FARM_NAME = "Sunbird Hollow (demo farm)"
FILE_NAME = "Sunbird Hollow (demo).gpkg"
DEVICE = "demo"
# Raise when the demo gains something people should see at once (pictures, the write-up): the app makes a demo farm made
# by an older version again, without waiting for --refresh's days.
VERSION = 4
OWNER = "Asha"
# Made up for the demo: a hillside in the coffee country of the Western Ghats, about 940 m up. Not anyone's farm.
LAT0, LON0, ALT_M = 12.9137, 75.8264, 940
KX = 111320.0 * math.cos(math.radians(LAT0))
KY = 110574.0
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NOTE = ("A made-up demo farm. Everything in it (the place, the people, the money, the harvests, the weather and the "
        "wildlife) is invented to show what Farm Stories does.")


# ------------------------------------------------------------------ places in metres from the south-west corner
def ll(x: float, y: float) -> List[float]:
    return [round(LON0 + x / KX, 7), round(LAT0 + y / KY, 7)]


def poly(pts: List[Tuple[float, float]]) -> Dict[str, Any]:
    ring = [ll(*p) for p in pts]
    return {"type": "Polygon", "coordinates": [ring + [ring[0]]]}


def rect(x0: float, y0: float, x1: float, y1: float) -> Dict[str, Any]:
    return poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def circle(x: float, y: float, r: float, n: int = 14) -> Dict[str, Any]:
    return poly([(x + r * math.cos(2 * math.pi * i / n), y + r * math.sin(2 * math.pi * i / n)) for i in range(n)])


def line(pts: List[Tuple[float, float]]) -> Dict[str, Any]:
    return {"type": "LineString", "coordinates": [ll(*p) for p in pts]}


def point(x: float, y: float) -> Dict[str, Any]:
    return {"type": "Point", "coordinates": ll(x, y)}


BOUNDARY = [(0, 0), (255, -5), (262, 95), (245, 190), (130, 205), (10, 190), (-8, 90)]
BLOCKS = {   # name: (layer, rectangle, notes)
    "Pepper and coffee": ("grove", (10, 10, 140, 100), "Robusta coffee under silver oak, coral tree and jackfruit shade; "
                          "black pepper climbs the shade trees."),
    "Fruit grove": ("grove", (150, 5, 250, 95), "Mixed fruit trees with a Gliricidia hedge on the south side."),
    "Spice garden": ("grove", (150, 105, 240, 180), "Arecanut with pepper, nutmeg, clove, cinnamon, cardamom and vanilla."),
    "Mini forest": ("wild", (15, 105, 80, 180), "Native trees planted close together, left to grow wild. A swale "
                    "across the slope holds the monsoon water."),
    "Kitchen garden": ("plot", (90, 110, 140, 150), "Four vegetable beds by the house."),
}
BEDS = [("Bed %d" % (i + 1), (92 + 12 * i, 112, 102 + 12 * i, 148)) for i in range(4)]


# The farm's own few lines, shown at the top of the dashboard (Settings › Your farm, or the card's pencil).
ABOUT = ("A made-up farm of about 12.7 acres on a hillside in the coffee and pepper country of the Western Ghats. "
         "Robusta coffee grows in the shade of jackfruit, silver oak and native trees, with black pepper climbing "
         "the trees and cardamom, fruit and vegetables in between. It is farmed without chemical sprays, works "
         "towards organic (PGS-India) and Bird Friendly certification, and keeps a mini forest of native trees "
         "left to grow wild. Water comes from a borewell and a farm pond, through a header tank and gravity drip, "
         "and the sun runs the pump. Everything here is invented, to show what Farm Stories can do.")

# ------------------------------------------------------------------ the wild things (common ones only: never a
# threatened species). Birds heard by the farm's sound recorder: (common, scientific, job, family, when, how common,
# movement, first heard (years after listening began, 0 = from the start), calling season (months) or None)
BIRDS = [
    ("Red-whiskered Bulbul", "Pycnonotus jocosus", "fruit", "Pycnonotidae", "day", 9, "resident", 0, None),
    ("Red-vented Bulbul", "Pycnonotus cafer", "fruit", "Pycnonotidae", "day", 6, "resident", 0, None),
    ("Asian Koel", "Eudynamys scolopaceus", "fruit", "Cuculidae", "dawn", 7, "resident", 0, (3, 4, 5, 6)),
    ("Greater Coucal", "Centropus sinensis", "hunters", "Cuculidae", "dawn", 5, "resident", 0, None),
    ("White-cheeked Barbet", "Psilopogon viridis", "fruit", "Megalaimidae", "day", 9, "resident", 0, None),
    ("Malabar Whistling Thrush", "Myophonus horsfieldii", "insects", "Muscicapidae", "dawn", 5, "resident", 0, None),
    ("Puff-throated Babbler", "Pellorneum ruficeps", "insects", "Pellorneidae", "dawn", 4, "resident", 0.4, None),
    ("Jungle Babbler", "Argya striata", "insects", "Leiothrichidae", "day", 5, "resident", 0, None),
    ("Oriental Magpie-Robin", "Copsychus saularis", "insects", "Muscicapidae", "dawn", 7, "resident", 0, None),
    ("Common Tailorbird", "Orthotomus sutorius", "insects", "Cisticolidae", "day", 6, "resident", 0, None),
    ("Purple-rumped Sunbird", "Leptocoma zeylonica", "nectar", "Nectariniidae", "day", 7, "resident", 0, None),
    ("Purple Sunbird", "Cinnyris asiaticus", "nectar", "Nectariniidae", "day", 4, "resident", 0, None),
    ("Loten's Sunbird", "Cinnyris lotenius", "nectar", "Nectariniidae", "day", 3, "resident", 0.6, None),
    ("Crimson-backed Sunbird", "Leptocoma minima", "nectar", "Nectariniidae", "day", 2, "resident", 2.15, None),
    ("Pale-billed Flowerpecker", "Dicaeum erythrorhynchos", "fruit", "Dicaeidae", "day", 5, "resident", 0, None),
    ("Indian White-eye", "Zosterops palpebrosus", "insects", "Zosteropidae", "day", 4, "resident", 0.3, None),
    ("Greater Racket-tailed Drongo", "Dicrurus paradiseus", "insects", "Dicruridae", "dawn", 4, "resident", 0.5, None),
    ("Black Drongo", "Dicrurus macrocercus", "insects", "Dicruridae", "dawn", 5, "resident", 0, None),
    ("Ashy Drongo", "Dicrurus leucophaeus", "insects", "Dicruridae", "dawn", 4, "migrant", 0, "winter"),
    ("Rufous Treepie", "Dendrocitta vagabunda", "allround", "Corvidae", "day", 4, "resident", 0, None),
    ("House Crow", "Corvus splendens", "cleanup", "Corvidae", "day", 3, "resident", 0, None),
    ("Large-billed Crow", "Corvus macrorhynchos", "cleanup", "Corvidae", "day", 5, "resident", 0, None),
    ("Common Myna", "Acridotheres tristis", "insects", "Sturnidae", "day", 4, "resident", 0, None),
    ("Jungle Myna", "Acridotheres fuscus", "insects", "Sturnidae", "day", 3, "resident", 0, None),
    ("Spotted Dove", "Spilopelia chinensis", "seeds", "Columbidae", "dawn", 6, "resident", 0, None),
    ("Asian Emerald Dove", "Chalcophaps indica", "seeds", "Columbidae", "dawn", 2, "resident", 1.9, None),
    ("Rose-ringed Parakeet", "Psittacula krameri", "seeds", "Psittaculidae", "day", 4, "resident", 0, None),
    ("Plum-headed Parakeet", "Psittacula cyanocephala", "seeds", "Psittaculidae", "day", 3, "resident", 0.5, None),
    ("Malabar Parakeet", "Psittacula columboides", "seeds", "Psittaculidae", "day", 2, "resident", 1.95, None),
    ("Vernal Hanging Parrot", "Loriculus vernalis", "nectar", "Psittaculidae", "day", 3, "resident", 0.8, None),
    ("Malabar Grey Hornbill", "Ocyceros griseus", "fruit", "Bucerotidae", "day", 2, "resident", 2.0, None),
    ("White-throated Kingfisher", "Halcyon smyrnensis", "hunters", "Alcedinidae", "dawn", 5, "resident", 0, None),
    ("Common Kingfisher", "Alcedo atthis", "wetland", "Alcedinidae", "day", 2, "resident", 0.7, None),
    ("Indian Pond Heron", "Ardeola grayii", "wetland", "Ardeidae", "day", 2, "resident", 0.6, None),
    ("White-breasted Waterhen", "Amaurornis phoenicurus", "wetland", "Rallidae", "dusk", 3, "resident", 0.6, None),
    ("Shikra", "Accipiter badius", "hunters", "Accipitridae", "day", 3, "resident", 0, None),
    ("Crested Serpent Eagle", "Spilornis cheela", "hunters", "Accipitridae", "day", 3, "resident", 0, None),
    ("Black Kite", "Milvus migrans", "cleanup", "Accipitridae", "day", 2, "resident", 0, None),
    ("Spotted Owlet", "Athene brama", "hunters", "Strigidae", "night", 5, "resident", 0, None),
    ("Jungle Owlet", "Glaucidium radiatum", "hunters", "Strigidae", "dusk", 3, "resident", 0.3, None),
    ("Indian Scops Owl", "Otus bakkamoena", "hunters", "Strigidae", "night", 3, "resident", 1.0, None),
    ("Jerdon's Nightjar", "Caprimulgus atripennis", "insects", "Caprimulgidae", "night", 4, "resident", 0, None),
    ("Greater Flameback", "Chrysocolaptes guttacristatus", "insects", "Picidae", "day", 2, "resident", 1.2, None),
    ("Black-rumped Flameback", "Dinopium benghalense", "insects", "Picidae", "day", 3, "resident", 0, None),
    ("Heart-spotted Woodpecker", "Hemicircus canente", "insects", "Picidae", "day", 2, "resident", 2.05, None),
    ("Black-hooded Oriole", "Oriolus xanthornus", "fruit", "Oriolidae", "day", 4, "resident", 0, None),
    ("Indian Golden Oriole", "Oriolus kundoo", "fruit", "Oriolidae", "day", 3, "migrant", 0.5, "winter"),
    ("Orange-headed Thrush", "Geokichla citrina", "insects", "Turdidae", "dawn", 2, "resident", 2.25, None),
    ("Tickell's Blue Flycatcher", "Cyornis tickelliae", "insects", "Muscicapidae", "day", 3, "resident", 0.4, None),
    ("Indian Paradise Flycatcher", "Terpsiphone paradisi", "insects", "Monarchidae", "day", 2, "migrant", 1.0, "winter"),
    ("Verditer Flycatcher", "Eumyias thalassinus", "insects", "Muscicapidae", "day", 2, "migrant", 0.8, "winter"),
    ("Blyth's Reed Warbler", "Acrocephalus dumetorum", "insects", "Acrocephalidae", "day", 4, "migrant", 0, "winter"),
    ("Greenish Warbler", "Phylloscopus trochiloides", "insects", "Phylloscopidae", "day", 4, "migrant", 0, "winter"),
    ("Grey Wagtail", "Motacilla cinerea", "insects", "Motacillidae", "day", 2, "migrant", 0.6, "winter"),
    ("Indian Pitta", "Pitta brachyura", "insects", "Pittidae", "dawn", 2, "migrant", 2.62, "winter"),
    ("Blue-tailed Bee-eater", "Merops philippinus", "insects", "Meropidae", "day", 2, "migrant", 0, "winter"),
    ("Asian Green Bee-eater", "Merops orientalis", "insects", "Meropidae", "day", 3, "resident", 0, None),
    ("Common Hawk-Cuckoo", "Hierococcyx varius", "insects", "Cuculidae", "night", 5, "resident", 0, (3, 4, 5, 6, 7)),
    ("Indian Cuckoo", "Cuculus micropterus", "insects", "Cuculidae", "dawn", 3, "resident", 0.5, (4, 5, 6, 7)),
    ("Orange Minivet", "Pericrocotus flammeus", "insects", "Campephagidae", "day", 3, "resident", 0.7, None),
    ("Common Iora", "Aegithina tiphia", "insects", "Aegithinidae", "day", 4, "resident", 0, None),
    ("Indian Peafowl", "Pavo cristatus", "allround", "Phasianidae", "dawn", 3, "resident", 0, None),
    ("Grey Junglefowl", "Gallus sonneratii", "seeds", "Phasianidae", "dawn", 3, "resident", 0.9, None),
    ("Yellow-browed Bulbul", "Acritillas indica", "fruit", "Pycnonotidae", "day", 3, "resident", 2.3, None),
    ("Ashy Prinia", "Prinia socialis", "insects", "Cisticolidae", "day", 4, "resident", 0, None),
    ("Indian Swiftlet", "Aerodramus unicolor", "insects", "Apodidae", "day", 3, "resident", 0, None),
]
JOB_TEXT = {"insects": "Eats insects, many of them crop pests", "fruit": "Eats fruit and spreads the seeds",
            "seeds": "Eats seeds and grain", "nectar": "Drinks nectar and carries pollen from flower to flower",
            "hunters": "Hunts rats, lizards and large insects", "wetland": "Hunts fish, frogs and insects by water",
            "cleanup": "Cleans up waste and dead animals", "allround": "Eats a bit of everything"}
EATS = {"insects": "insects", "fruit": "fruit", "seeds": "seeds", "nectar": "nectar", "hunters": "rodents, reptiles, insects",
        "wetland": "fish, frogs", "cleanup": "carrion, scraps", "allround": "omnivore"}

# Seen and written down: (common, scientific, group, months when about (None = any), how often)
SEEN = [
    ("Common Mormon", "Papilio polytes", "Insecta", (8, 9, 10, 11, 12, 1), 6),
    ("Blue Mormon", "Papilio polymnestor", "Insecta", (9, 10, 11, 12), 3),
    ("Common Crow", "Euploea core", "Insecta", (10, 11, 12, 1, 2), 5),
    ("Plain Tiger", "Danaus chrysippus", "Insecta", (10, 11, 12, 1, 2, 3), 4),
    ("Blue Tiger", "Tirumala limniace", "Insecta", (10, 11, 12, 1), 4),
    ("Common Jezebel", "Delias eucharis", "Insecta", (11, 12, 1, 2), 3),
    ("Tailed Jay", "Graphium agamemnon", "Insecta", (9, 10, 11, 12, 1), 3),
    ("Common Emigrant", "Catopsilia pomona", "Insecta", (8, 9, 10, 11), 4),
    ("Common Grass Yellow", "Eurema hecabe", "Insecta", None, 4),
    ("Lemon Pansy", "Junonia lemonias", "Insecta", None, 3),
    ("Tamil Yeoman", "Cirrochroa thais", "Insecta", (9, 10, 11), 2),
    ("Asian honey bee", "Apis cerana", "Insecta", None, 7),
    ("Giant honey bee", "Apis dorsata", "Insecta", (1, 2, 3, 4, 11, 12), 3),
    ("Indian stingless bee", "Tetragonula iridipennis", "Insecta", None, 4),
    ("Carpenter bee", "Xylocopa latipes", "Insecta", (2, 3, 4, 5, 10, 11), 3),
    ("Ditch Jewel", "Brachythemis contaminata", "Insecta", (6, 7, 8, 9, 10), 4),
    ("Crimson Marsh Glider", "Trithemis aurora", "Insecta", (7, 8, 9, 10, 11), 3),
    ("Pied Paddy Skimmer", "Neurothemis tullia", "Insecta", (7, 8, 9, 10), 3),
    ("Green Marsh Hawk", "Orthetrum sabina", "Insecta", (6, 7, 8, 9, 10), 3),
    ("Transverse ladybird", "Coccinella transversalis", "Insecta", (9, 10, 11, 12, 1), 3),
    ("Praying mantis", "Mantis religiosa", "Insecta", (7, 8, 9, 10), 2),
    ("Paper wasp", "Ropalidia marginata", "Insecta", None, 2),
    ("Giant wood spider", "Nephila pilipes", "Arachnida", (8, 9, 10, 11, 12), 4),
    ("Signature spider", "Argiope anasuja", "Arachnida", (9, 10, 11), 2),
    ("Two-striped jumping spider", "Telamonia dimidiata", "Arachnida", None, 2),
    ("Coffee berry borer", "Hypothenemus hampei", "Insecta", (10, 11, 12, 1), 2),
    ("Coffee white stem borer", "Xylotrechus quadripes", "Insecta", (4, 5, 9, 10), 1),
    ("Citrus mealybug", "Planococcus citri", "Insecta", (2, 3, 4, 5), 2),
    ("Oriental fruit fly", "Bactrocera dorsalis", "Insecta", (4, 5, 6), 2),
    ("Giant African snail", "Lissachatina fulica", "Mollusca", (6, 7, 8, 9), 2),
    ("Common millipede", "Trigoniulus corallinus", "Diplopoda", (6, 7, 8, 9, 10), 4),
    ("Earthworm", "Perionyx excavatus", "Annelida", (6, 7, 8, 9, 10, 11), 3),
    ("Mound-building termite", "Odontotermes obesus", "Insecta", (4, 5, 6), 2),
    ("Bird's nest fungus", "Cyathus striatus", "Fungi", (7, 8, 9), 2),
    ("Split gill fungus", "Schizophyllum commune", "Fungi", (6, 7, 8, 9, 10), 2),
    ("Termite mushroom", "Termitomyces heimii", "Fungi", (6, 7), 2),
    ("Oriental garden lizard", "Calotes versicolor", "Reptilia", None, 5),
    ("Keeled grass skink", "Eutropis carinata", "Reptilia", (3, 4, 5, 6, 10, 11), 3),
    ("Indian rat snake", "Ptyas mucosa", "Reptilia", (4, 5, 6, 7, 8, 9, 10), 2),
    ("Green vine snake", "Ahaetulla nasuta", "Reptilia", (6, 7, 8, 9, 10, 11), 2),
    ("Common bronzeback", "Dendrelaphis tristis", "Reptilia", (3, 4, 5, 10, 11), 1),
    ("Bengal monitor", "Varanus bengalensis", "Reptilia", (3, 4, 5), 1),
    ("Common Indian toad", "Duttaphrynus melanostictus", "Amphibia", (5, 6, 7, 8, 9), 4),
    ("Indian bullfrog", "Hoplobatrachus tigerinus", "Amphibia", (6, 7, 8), 3),
    ("Malabar gliding frog", "Rhacophorus malabaricus", "Amphibia", (6, 7, 8), 2),
    ("Fungoid frog", "Hydrophylax malabaricus", "Amphibia", (6, 7, 8, 9), 2),
    ("Indian palm squirrel", "Funambulus palmarum", "Mammalia", None, 6),
    ("Malabar giant squirrel", "Ratufa indica", "Mammalia", None, 1),
    ("Indian flying fox", "Pteropus medius", "Mammalia", (3, 4, 5), 2),
    ("Indian grey mongoose", "Urva edwardsii", "Mammalia", None, 2),
    ("Wild boar", "Sus scrofa", "Mammalia", (9, 10, 11, 12), 1),
    ("Indian hare", "Lepus nigricollis", "Mammalia", (11, 12, 1, 2, 3), 2),
    ("Asian palm civet", "Paradoxurus hermaphroditus", "Mammalia", (1, 2, 3, 4, 5), 1),
    ("Indian crested porcupine", "Hystrix indica", "Mammalia", (11, 12, 1, 2), 1),
    ("Indian muntjac", "Muntiacus muntjak", "Mammalia", (10, 11, 12, 1, 2), 1),
    ("Stork-billed Kingfisher", "Pelargopsis capensis", "Aves", (6, 7, 8, 9, 10), 1),
    ("Malabar Trogon", "Harpactes fasciatus", "Aves", (9, 10, 11, 12, 1), 1),
]

# Weather by month: (rain mm, chance of a wet day, max temp, min temp)
CLIMATE = {1: (2, .03, 28, 15), 2: (4, .05, 30, 16), 3: (12, .10, 32, 18), 4: (70, .30, 32, 20), 5: (140, .45, 31, 20),
           6: (520, .85, 26, 20), 7: (780, .90, 24, 19.5), 8: (520, .85, 24, 19.5), 9: (250, .60, 26, 19),
           10: (230, .55, 27, 19), 11: (90, .30, 27, 18), 12: (20, .08, 27, 16)}

# The people: (name, gender, role, day wage then, from April next year, from April the year after (equal pay))
PEOPLE = [
    ("Lakshmi", "woman", "Farm hand", 400, 450, 600),
    ("Ravi", "man", "Farm hand", 500, 550, 600),
    ("Sunita", "woman", "Farm hand (part time)", 400, 450, 600),
    ("Manju", "man", "Tree climber, pepper and pruning", 700, 750, 800),
    ("Kavya", "woman", "Picker in the harvest season", 400, 450, 600),
    ("Ramesh", "man", "Farm hand (left for a job in town)", 500, None, None),
]
BUYERS = {"Black Pepper": ("Spice trader in town", "Pepper", (560, 660)),
          "Robusta Coffee": ("Coffee curing works", "Coffee", (190, 235)),
          "Cardamom": ("Spice trader in town", "Spices", (2100, 2600)),
          "Turmeric": ("Organic shop in the city", "Spices", (140, 180)),
          "Honey": ("Neighbours", "Honey", (550, 650))}
FRUIT_PRICE = {"Mango": 70, "Sapota": 50, "Guava": 45, "Papaya": 30, "Banana": 40, "Jackfruit": 30, "Lime / Lemon": 80,
               "Rambutan": 220, "Avocado": 180, "Amla": 60, "Brinjal": 40, "Tomato": 35, "Chilli": 90,
               "Malabar Spinach": 40}


def _uid(*parts: Any) -> str:
    return "demo-" + uuid.uuid5(uuid.NAMESPACE_URL, "farmstories-demo/" + "/".join(str(p) for p in parts)).hex[:24]


def _days(first: dt.date, last: dt.date):
    d = first
    while d <= last:
        yield d
        d += dt.timedelta(days=1)


class _Farm:
    def __init__(self, con: sqlite3.Connection, today: dt.date, seed: int):
        self.con, self.today, self.rng = con, today, random.Random(seed)
        self.yday = today - dt.timedelta(days=1)
        self.y0 = today.year - 5              # the year the farm began
        self.area: Dict[str, str] = {}
        self.spot: Dict[str, str] = {}
        self.line: Dict[str, str] = {}
        self.plants: List[Dict[str, Any]] = []
        self.rain: Dict[str, float] = {}      # day -> mm, from the station's records
        self.stock: Dict[str, str] = {}
        self.asset: Dict[str, str] = {}

    # ---------------------------------------------------------------- helpers
    def day(self, years_back: int, month: int, day: int) -> Optional[str]:
        """A day `years_back` years before this year, or None if it is not yet past."""
        try:
            d = dt.date(self.today.year - years_back, month, day)
        except ValueError:
            d = dt.date(self.today.year - years_back, month, 28)
        return d.isoformat() if d <= self.yday else None

    def past(self, d: dt.date) -> bool:
        return d <= self.yday

    def jitter(self, v: float, by: float = 0.8) -> float:
        return v + self.rng.uniform(-by, by)

    def bill(self, day: str, category: str, amount: float, what: str, supplier: str = "", kind: str = "expense",
             **more: Any) -> None:
        if dt.date.fromisoformat(day) > self.yday:
            return
        body = {"day": day, "kind": kind, "amount": round(amount), "category": category, "what": what,
                "supplier": supplier or None, "organic": more.pop("organic", ""), **more}
        _ex.add(self.con, body, fetch=lambda *a: None)

    def species(self, name: str) -> Optional[str]:
        return _journal._species(self.con, name, True, DEVICE)

    # ---------------------------------------------------------------- the map
    def map(self) -> None:
        con, s = self.con, _shapes.save_shape
        _location.save(con, {"lat": round(LAT0 + 100 / KY, 5), "lon": round(LON0 + 125 / KX, 5), "alt_m": ALT_M})
        land = s(con, {"table": "areas", "layer": "land", "name": "Sunbird Hollow", "geometry": poly(BOUNDARY),
                       "notes": NOTE}, DEVICE, commit=False)
        self.area["land"] = land["uid"]
        for name, (layer, r, notes) in BLOCKS.items():
            self.area[name] = s(con, {"table": "areas", "layer": layer, "name": name, "geometry": rect(*r), "notes": notes,
                                      "made_on": "%d-06-01" % (self.y0 + (2 if name in ("Spice garden", "Mini forest") else 0))},
                                DEVICE, commit=False)["uid"]
        for name, r in BEDS:
            self.area[name] = s(con, {"table": "areas", "layer": "bed", "name": name, "geometry": rect(*r),
                                      "parent_uid": self.area["Kitchen garden"]}, DEVICE, commit=False)["uid"]
        for name, layer, geom, notes in (
                ("Nursery", "nursery", rect(95, 153, 118, 160), "Shade net over raised benches."),
                ("Compost corner", "compost", rect(82, 152, 92, 162), "Two heaps, a vermicompost tank and the jeevamrutham drums."),
                ("Farmhouse", "building", rect(122, 165, 140, 178), "Old tiled house, repaired in the first year."),
                ("Tool shed", "building", rect(141, 180, 149, 188), None),
                ("Drying yard", "plot", rect(122, 152, 140, 162), "Concrete yard for drying coffee and pepper.")):
            self.area[name] = s(con, {"table": "areas", "layer": layer, "name": name, "geometry": geom, "notes": notes},
                                DEVICE, commit=False)["uid"]
        for name, layer, pts, notes in (
                ("Boundary fence", "fence", BOUNDARY + [BOUNDARY[0]], "Stone posts with barbed wire; live fence planted along it."),
                ("Main path", "path", [(145, -2), (145, 100), (145, 164)], "From the gate up to the house."),
                ("Gliricidia hedge", "hedge", [(152, 8), (248, 8)], "Cut back twice a year; the loppings are mulch.")):
            self.line[name] = s(con, {"table": "lines", "layer": layer, "name": name, "geometry": line(pts), "notes": notes},
                                DEVICE, commit=False)["uid"]
        for name, layer, (x, y), notes in (
                ("Main gate", "gate", (145, -2), None),
                ("Weather station", "sensor", (134, 186), "Temperature, humidity, rain, wind and sun, every hour."),
                ("Sound recorder", "sensor", (60, 150), "Listens for birds day and night in the mini forest."),
                ("Bee box 1", "hive", (100, 188), "Asian honey bees."),
                ("Bee box 2", "hive", (105, 189), "Asian honey bees."),
                ("Valve A", "valve", (142, 55), None), ("Valve B", "valve", (148, 50), None),
                ("Valve C", "valve", (148, 140), None)):
            self.spot[name] = s(con, {"table": "spots", "layer": layer, "name": name, "geometry": point(x, y), "notes": notes},
                                DEVICE, commit=False)["uid"]
        # map history: the mini forest and the kitchen garden began smaller and grew
        for name, r, when, why in (("Mini forest", (40, 140, 80, 180), "%d-06-01" % (self.y0 + 2), "made bigger"),
                                   ("Kitchen garden", (110, 125, 140, 150), "%d-11-15" % self.y0, "made bigger")):
            uid = self.area[name]
            _shapes._keep_version(con, "areas", {"uid": uid, "layer": BLOCKS[name][0], "name": name, "notes": BLOCKS[name][2],
                                                 "geometry": rect(*r)}, why, DEVICE)
            con.execute("UPDATE shape_versions SET at=? WHERE shape_uid=? AND at>?", (when + "T09:00:00Z", uid, when))
        con.commit()
        # water works
        w = _water.save_work
        self.spot["Open well"] = w(con, {"kind": "well", "name": "Open well", "geometry": circle(88, 178, 1.6, 10),
                                         "state": "built", "built_on": "%d-03-01" % self.y0, "depth_m": 12,
                                         "diameter_m": 3.2})["uid"]
        self.spot["Farm pond"] = w(con, {"kind": "pond", "name": "Farm pond", "geometry": circle(108, 172, 6),
                                         "state": "built", "built_on": "%d-04-20" % (self.y0 + 1), "depth_m": 2.2,
                                         "capacity_liters": 180000})["uid"]
        self.spot["Header tank"] = w(con, {"kind": "tank", "name": "Header tank", "geometry": point(146, 194),
                                           "state": "built", "built_on": "%d-02-10" % (self.y0 + 1),
                                           "capacity_liters": 5000})["uid"]
        self.spot["Rain tank"] = w(con, {"kind": "tank", "name": "Rain tank", "geometry": point(120, 170),
                                         "state": "built", "built_on": "%d-03-15" % (self.y0 + 2),
                                         "capacity_liters": 10000})["uid"]
        self.line["Mini forest swale"] = w(con, {"kind": "swale", "name": "Mini forest swale",
                                                 "geometry": line([(20, 132), (45, 130), (75, 131)]), "state": "built",
                                                 "built_on": "%d-05-10" % (self.y0 + 2), "depth_m": 0.6, "width_m": 1.2})["uid"]
        self.line["Fruit grove swale"] = w(con, {"kind": "swale", "name": "Fruit grove swale",
                                                 "geometry": line([(155, 60), (200, 58), (245, 61)]), "state": "planned",
                                                 "depth_m": 0.5, "width_m": 1})["uid"]
        for i, (x, y) in enumerate(((40, 40), (100, 70))):
            w(con, {"kind": "pit", "name": "Percolation pit %d" % (i + 1), "geometry": point(x, y), "state": "built",
                    "built_on": "%d-05-02" % (self.y0 + 1), "depth_m": 1, "width_m": 1})
        try:
            _water.save_work(con, {"uid": self.area["Farmhouse"], "harvest": True, "roof_surface": "tile"})
        except KeyError:
            pass
        _water.save_settings(con, {"cover": "orchard", "soil": "red_loam", "method": "drip"})
        for i in range(36):                      # the well's water level, read on the first of each month
            d = (self.today.replace(day=1) - dt.timedelta(days=30 * (35 - i))).replace(day=1)
            if self.past(d):
                m = d.month
                below = {1: 5.5, 2: 6.5, 3: 7.6, 4: 8.4, 5: 8.8, 6: 6.0, 7: 3.0, 8: 2.2, 9: 2.4, 10: 3.0, 11: 3.8, 12: 4.6}[m]
                _water.add_reading(con, self.spot["Open well"], {"metric": "water_depth_below_m",
                                                                 "value": round(below - 0.35 * i / 12 + self.rng.uniform(-.3, .3), 1),
                                                                 "at": d.isoformat()})
        # the drip system: a main line from the well, one zone per block
        pipe = lambda name, pts, body: _fw.set_pipe(con, _shapes.save_shape(con, {  # noqa: E731
            "table": "lines", "layer": "irrigation_line", "name": name, "geometry": line(pts)}, DEVICE)["uid"], body)
        pipe("Main line", [(88, 178), (120, 178), (145, 165), (145, 5)],
             {"state": "built", "built_on": "%d-02-15" % (self.y0 + 1), "pipe": "HDPE", "diameter_mm": 63,
              "from": "Open well", "to": "Valves A, B and C"})
        pipe("Spice garden line", [(145, 140), (150, 140), (238, 140)],
             {"state": "built", "built_on": "%d-03-01" % (self.y0 + 2), "pipe": "LLDPE", "diameter_mm": 16})
        pipe("Fruit grove line", [(145, 50), (150, 50), (248, 50)],
             {"state": "built", "built_on": "%d-02-20" % (self.y0 + 1), "pipe": "LLDPE", "diameter_mm": 16})
        pipe("Coffee line", [(145, 55), (140, 55), (12, 55)],
             {"state": "built", "built_on": "%d-02-20" % (self.y0 + 1), "pipe": "LLDPE", "diameter_mm": 16})
        pipe("Mini forest line", [(88, 176), (80, 160), (20, 160)], {"state": "planned", "pipe": "LLDPE", "diameter_mm": 16})
        for name, r, valve, flow, n in (("Zone A, coffee", (10, 10, 140, 100), "Valve A", 1600, 400),
                                        ("Zone B, fruit", (150, 5, 250, 95), "Valve B", 1200, 300),
                                        ("Zone C, spices", (150, 105, 240, 180), "Valve C", 900, 220)):
            z = _shapes.save_shape(con, {"table": "areas", "layer": "irrigation_zone", "name": name, "geometry": rect(*r)}, DEVICE)
            _fw.set_pipe(con, z["uid"], {"state": "built", "valve": valve, "flow_lph": flow, "drippers": n})
            self.area[name] = z["uid"]
        for a, b, carries in (("Open well", "Header tank", "water"), ("Header tank", "Zone A, coffee", "water"),
                              ("Header tank", "Zone B, fruit", "water"), ("Header tank", "Zone C, spices", "water"),
                              ("Farmhouse", "Rain tank", "rain"), ("Rain tank", "Kitchen garden", "rain"),
                              ("Farm pond", "Mini forest swale", "overflow")):
            _book.add(con, "water_links", {"from_uid": self.spot.get(a) or self.area.get(a) or self.line.get(a),
                                           "to_uid": self.spot.get(b) or self.area.get(b) or self.line.get(b),
                                           "carries": carries}, DEVICE)

    # ---------------------------------------------------------------- plants
    def plant(self, species: str, x: float, y: float, on: str, **more: Any) -> Dict[str, Any]:
        lon, lat = ll(self.jitter(x, .6), self.jitter(y, .6))
        r = _shapes.plant_here(self.con, dict({"species": species, "lon": lon, "lat": lat, "planted_on": on,
                                               "how": "tapped"}, **more), DEVICE, commit=False)
        p = {"uid": r["planting_uid"], "species": species, "x": x, "y": y, "on": on, "number": r["number"],
             "area": r.get("area_uid"), "alive": True, "label": "%s %s" % (species, r["number"])}
        self.plants.append(p)
        return p

    def monsoon(self, year: int) -> str:
        return dt.date(year, self.rng.choice((6, 7, 7, 8)), self.rng.randint(1, 28)).isoformat()

    def all_plants(self) -> None:
        y0, rng = self.y0, self.rng
        # Block A: shade trees on a 12 m grid, pepper on them a year later, robusta coffee between
        shade = []
        i = 0
        for x in range(16, 137, 12):
            for y in range(16, 97, 12):
                sp = "Jackfruit" if i % 7 == 3 else "Indian Coral Tree" if i % 5 == 0 else "Silver Oak"
                shade.append(self.plant(sp, x, y, self.monsoon(y0), source="Saplings from the forest department nursery"))
                i += 1
        varieties = ("Panniyur-1", "Karimunda", "Thevam")
        for j, t in enumerate(shade):
            if t["species"] != "Jackfruit" and j % 11 != 10:
                self.plant("Black Pepper", t["x"] + .7, t["y"], self.monsoon(y0 + 1), support_uid=t["uid"],
                           variety=varieties[j % 3], source="Rooted cuttings from a pepper nursery")
        for x in range(22, 131, 12):
            for y in range(22, 91, 12):
                if (x + y) % 5:
                    self.plant("Robusta Coffee", x, y, self.monsoon(y0 + 1), variety="CxR" if x % 24 else "S.274",
                               count=10, source="Seedlings from a coffee nursery", notes="A patch of ten bushes.")
        for x, y in ((12, 30), (12, 60), (12, 90), (138, 30), (138, 80), (70, 98), (40, 98), (100, 98)):
            self.plant("Banana", x, y, self.monsoon(y0 + 3), variety="Nendran" if x < 50 else "Elakki",
                       source="Suckers from a neighbour")
        # Block B: fruit trees, a row or two each year, and the Gliricidia hedge on the south side
        for x in range(152, 249, 8):
            self.plant("Gliricidia", x, 8, self.monsoon(y0), source="Cuttings from a neighbour's fence")
        fruit = (["Mango"] * 8 + ["Jackfruit"] * 3 + ["Sapota"] * 6 + ["Rambutan"] * 6 + ["Mangosteen"] * 4 +
                 ["Avocado"] * 6 + ["Amla"] * 4 + ["Jamun"] * 3 + ["Custard Apple"] * 4 + ["Guava"] * 8 + ["Papaya"] * 8 +
                 ["Lime / Lemon"] * 5 + ["Pomelo"] * 2 + ["Banana"] * 5)
        rng.shuffle(fruit)
        spots = [(x, y) for y in range(18, 91, 10) for x in range(158, 243, 10)]
        for k, (sp, (x, y)) in enumerate(zip(fruit, spots)):
            year = y0 + 1 + min(3, (y - 18) // 20) if sp not in ("Papaya", "Banana") else y0 + 3
            self.plant(sp, x, y, self.monsoon(year), source="Grafted saplings from a fruit nursery"
                       if sp in ("Mango", "Sapota", "Rambutan", "Avocado", "Mangosteen", "Amla") else "Bought as saplings")
        # Block C: arecanut rows with pepper, spice trees between, cardamom in the shade, vanilla on Gliricidia
        nuts = [(x, y) for y in (113, 131, 149, 167) for x in range(158, 231, 12)][:22]
        for k, (x, y) in enumerate(nuts):
            a = self.plant("Arecanut", x, y, self.monsoon(y0 + 2), source="Seedlings from a neighbour's nursery")
            if k % 2 == 0:
                self.plant("Black Pepper", x + .6, y, self.monsoon(y0 + 3), support_uid=a["uid"], variety="Panniyur-1",
                           source="Our own cuttings")
        mids = [(x, y) for y in (122, 140, 158) for x in range(164, 237, 12)]
        rng.shuffle(mids)
        for sp, n in (("Nutmeg", 8), ("Clove", 6), ("Cinnamon", 4)):
            for _ in range(n):
                if mids:
                    x, y = mids.pop()
                    self.plant(sp, x, y, self.monsoon(y0 + 2), source="Grafts from a spice nursery")
        for k in range(12):
            self.plant("Cardamom", 156 + 7 * k, 176 if k % 2 else 104 + 3, self.monsoon(y0 + 2), count=2,
                       source="Suckers from a spice nursery")
        for k in range(10):
            g = self.plant("Gliricidia", 162 + 8 * k, 177.5, self.monsoon(y0 + 3), source="Cuttings from our own hedge")
            if k < 8:
                self.plant("Vanilla", 162.5 + 8 * k, 177.5, self.monsoon(y0 + 4), support_uid=g["uid"],
                           source="Cuttings from a friend's farm")
        # Block D: the mini forest, planted close, and a few that came up by themselves this year
        natives = (["Honge"] * 5 + ["Arjuna"] * 4 + ["Kadamba"] * 4 + ["Champak"] * 3 + ["Fishtail Palm"] * 3 +
                   ["Bamboo"] * 3 + ["Neem"] * 3 + ["Jamun"] * 5 + ["Amla"] * 4 + ["Karonda"] * 5 + ["Curry Leaf"] * 4 +
                   ["Ixora"] * 4 + ["Hibiscus"] * 3)
        placed: List[Tuple[float, float]] = []
        for sp in natives:
            for _ in range(60):
                x, y = rng.uniform(19, 77), rng.uniform(108, 177)
                if all((x - a) ** 2 + (y - b) ** 2 > 16 for a, b in placed):
                    break
            placed.append((x, y))
            self.plant(sp, x, y, self.monsoon(y0 + 2), source="Saplings from the forest department nursery")
        for sp, back in (("Jamun", 300), ("Karonda", 220), ("Fishtail Palm", 160), ("Curry Leaf", 90), ("Neem", 40)):
            x, y = rng.uniform(19, 77), rng.uniform(108, 177)
            self.plant(sp, x, y, (self.today - dt.timedelta(days=back)).isoformat(),
                       source="Came up by itself (bird-sown)", notes="Found it growing under the trees; left it to grow.")
        # Ixora along the path, for the butterflies
        for y in range(108, 160, 8):
            self.plant("Ixora", 143.5, y, self.monsoon(y0 + 3), source="Cuttings")
        self.con.commit()

    def deaths(self) -> None:
        """Some plants die, as they do. Their story keeps the day and why."""
        rng = self.rng
        def kill(sp: str, n: int, why: str, year: int, months=(6, 7, 8)) -> None:
            xs = [p for p in self.plants if p["species"] == sp and p["alive"] and p["on"][:4] < str(year)]
            for p in rng.sample(xs, min(n, len(xs))):
                d = dt.date(year, rng.choice(months), rng.randint(1, 28))
                if self.past(d) and d.isoformat() > p["on"]:
                    _plants.edit(self.con, p["uid"], {"status": "dead", "ended_on": d.isoformat(), "end_reason": why}, DEVICE)
                    p["alive"] = False
        y0 = self.y0
        kill("Black Pepper", 4, "Quick wilt after a week of heavy rain: the vine yellowed and dropped its leaves.", y0 + 3)
        kill("Black Pepper", 2, "Quick wilt; the ground around it stayed waterlogged.", y0 + 4)
        kill("Papaya", 3, "Collar rot in the monsoon.", y0 + 4)
        kill("Silver Oak", 1, "Blown down in a monsoon storm; the wood went for fence posts.", y0 + 3, (7,))
        kill("Robusta Coffee", 2, "White stem borer; cut and burnt.", y0 + 4, (9, 10))
        kill("Kadamba", 1, "Dried up in its first summer.", y0 + 3, (4, 5))
        kill("Champak", 1, "Dried up in its first summer.", y0 + 3, (4, 5))
        kill("Mangosteen", 1, "Never took; too much sun in the first summer.", y0 + 3, (4, 5))
        kill("Banana", 2, "Bunchy top; pulled out and burnt.", y0 + 4, (2, 3))
        # replanted the next monsoon
        for sp in ("Black Pepper",):
            dead = [p for p in self.plants if p["species"] == sp and not p["alive"]][:3]
            for p in dead:
                sup = self.con.execute("SELECT support_uid FROM plantings WHERE uid=?", (p["uid"],)).fetchone()[0]
                if sup:
                    self.plant(sp, p["x"], p["y"], self.monsoon(y0 + 4), support_uid=sup, variety="Panniyur-1",
                               source="Our own cuttings", notes="Replanted where a vine died of quick wilt.")
        self.con.commit()

    # ---------------------------------------------------------------- weather, from the farm's own station
    def weather(self) -> None:
        con, rng = self.con, self.rng
        _station._table(con)
        first = dt.date(self.today.year - 3, 1, 1)
        gap0 = dt.date(self.today.year - 1, 8, 11)           # the station's battery died for five days
        years = {y: rng.uniform(.8, 1.2) for y in range(first.year, self.today.year + 1)}
        rows, days = [], []
        for d in _days(first, self.yday):
            mm, wet, tmax, tmin = CLIMATE[d.month]
            nd = 31
            is_wet = rng.random() < wet
            rain = rng.expovariate(1.0 / (mm * years[d.year] / (nd * wet))) if is_wet else 0.0
            rain = min(rain, 260.0)
            if gap0 <= d < gap0 + dt.timedelta(days=5):
                continue
            tmax_d = tmax + rng.uniform(-1.5, 1.5) - (2.0 if rain > 10 else 0)
            tmin_d = tmin + rng.uniform(-1.2, 1.2)
            self.rain[d.isoformat()] = round(rain, 1)
            hours_wet = [h for h in range(24) if rain and (d.month in (6, 7, 8, 9) or 13 <= h <= 20)]
            share = [rng.random() for _ in hours_wet]
            tot = sum(share) or 1
            r_by_h = {h: rain * s / tot for h, s in zip(hours_wet, share)}
            d0 = int(dt.datetime(d.year, d.month, d.day, tzinfo=IST).timestamp())
            monsoon = d.month in (6, 7, 8, 9)
            for h in range(24):
                shape = math.exp(-((h - 14) / 4.5) ** 2) if 6 <= h <= 23 else 0.0
                if h < 6:
                    shape = 0.0
                t = tmin_d + (tmax_d - tmin_d) * shape
                rh = min(99, max(35, (96 if monsoon else 92) - (40 if not monsoon else 12) * shape + rng.uniform(-3, 3)))
                sun = max(0.0, math.sin(math.pi * (h - 6) / 12.5)) if 6 <= h <= 18 else 0.0
                solar = round(950 * sun * (0.35 if monsoon else 0.85) * rng.uniform(.8, 1.1))
                wind = round(max(0.0, (3.8 if monsoon else 1.6) + 1.2 * shape + rng.uniform(-.8, .8)), 1)
                dew = round(t - (100 - rh) / 5, 1)
                rows.append((d0 + (h + 1) * 3600, 60, round(t, 1), round(rh), round(r_by_h.get(h, 0.0), 1), wind,
                             round(wind * 1.8, 1), round(912 + rng.uniform(-3, 3), 1), solar, round(solar / 95, 1), dew))
            days.append(d.isoformat())
        con.executemany("INSERT OR REPLACE INTO station_archive VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        _station.roll_days(con, days)
        con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('station', ?)", (json.dumps(
            {"name": "Weather station by the house", "note": "Demo records, made up."}),))
        # The demo has its own station for every day: no area estimates fetched from the internet.
        con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('wx_online', '0')")
        con.commit()

    # ---------------------------------------------------------------- birds heard
    def birds(self) -> None:
        con, rng = self.con, self.rng
        now = _sight._now()
        for common, sci, job, fam, when, n, move, since, season in BIRDS:
            tr = {"job": job, "job_text": JOB_TEXT[job], "eats": EATS[job], "family": fam, "status": "LC",
                  "movement": move, "pest_patrol": job in ("insects", "hunters"),
                  "movement_text": "Comes for the winter" if move == "migrant" else "Lives here all year",
                  "habitat": "woodland" if job != "wetland" else "wetland"}
            con.execute("INSERT OR REPLACE INTO species_traits VALUES (?,?,?,?)", (sci, common, json.dumps(tr), now))
        first = dt.date(self.today.year - 2, 3, 1)
        off0 = dt.date(self.today.year - 1, 7, 2)            # a power cut: the recorder was off for ten days
        span = max(1, (self.yday - first).days)
        for d in _days(first, self.yday):
            if off0 <= d < off0 + dt.timedelta(days=10) or rng.random() < 0.03:
                continue
            grown = (d - first).days / span                   # the farm gets livelier as the trees grow
            years_in = (d - first).days / 365.0
            day = []
            for common, sci, job, fam, when, n, move, since, season in BIRDS:
                if years_in < since:
                    continue
                if season == "winter" and d.month in (5, 6, 7, 8, 9):
                    continue
                if season == "winter" and d.month in (4, 10) and rng.random() < .5:
                    continue
                loud = season if isinstance(season, tuple) else None
                p = min(.97, n / 10 * (.65 + .45 * grown) * (1.4 if loud and d.month in loud else .4 if loud else 1))
                if d.month in (6, 7, 8) and when != "night":
                    p *= .75                                  # rain drowns out the calls
                if rng.random() > p:
                    continue
                hrs = {"dawn": range(5, 10), "day": range(6, 18), "dusk": range(17, 21),
                       "night": list(range(19, 24)) + list(range(0, 5))}[when]
                hours = [0] * 24
                for _ in range(max(1, int(rng.gauss(n * 2.2, n)))):
                    hours[rng.choice(list(hrs))] += 1
                day.append({"scientific": sci, "common": common, "hours": hours, "best": round(rng.uniform(.72, .97), 2)})
            _birds.write_day(con, d.isoformat(), day, "birdnet-go")
        con.commit()

    # ---------------------------------------------------------------- wildlife seen
    def seen(self) -> None:
        con, rng = self.con, self.rng
        first = dt.date(self.today.year - 3, 1, 1)
        blocks = [BLOCKS[k][1] for k in BLOCKS]
        n = 0
        for d in _days(first, self.yday):
            grown = (d - first).days / max(1, (self.yday - first).days)
            for common, sci, group, months, often in SEEN:
                if months and d.month not in months:
                    continue
                if rng.random() > often * (.0022 + .0028 * grown):
                    continue
                if common == "Malabar Trogon" and grown < .7:
                    continue
                x0, y0, x1, y1 = rng.choice(blocks)
                x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
                at = "%sT%02d:%02d:00+05:30" % (d.isoformat(), rng.choice((7, 8, 9, 10, 16, 17, 18)), rng.randint(0, 59))
                n += 1
                _sight._upsert(con, _uid("seen", d, sci), at, common, "manual",
                               {"source": "log", "how": "seen", "what": common, "scientific": sci, "group": group,
                                "day": d.isoformat()}, _sight._point(*ll(x, y)))
        con.commit()

    # ---------------------------------------------------------------- example cards and a report you build
    def boards(self) -> None:
        """A few cards of one's own on the dashboard and the phones' Farm screen, and one report made of blocks, to show
        what docs/DASHBOARD.md describes. Anyone can move, change or remove them, or go back to the built-in layout."""
        con = self.con
        home = _boards.default("home")
        at = next(i for i, c in enumerate(home) if c["name"] == "vitals") + 1
        home[at:at] = [
            {"uid": "demo-rain-months", "kind": "chart", "size": 2, "title": "Rain this year, month by month",
             "series": [{"key": "station.rain"}], "period": "this_year", "step": "month", "chart": "bar"},
            {"uid": "demo-spent-12m", "kind": "number", "size": 1, "title": "Spent on farming, last 12 months",
             "series": [{"key": "money.spent"}], "period": "12m"},
        ]
        _boards.save_layout(con, {"screen": "home", "cards": home})
        phone = _boards.default("phone")
        at = next(i for i, c in enumerate(phone) if c["name"] == "weather") + 1
        phone[at:at] = [{"uid": "demo-rain-30d", "kind": "chart", "title": "Rain, last 30 days", "series": [{"key": "station.rain"}],
                         "period": "30d", "step": "day", "chart": "bar"}]
        _boards.save_layout(con, {"screen": "phone", "cards": phone})
        _boards.save_report(con, {"uid": "demo-monsoon", "title": "Rain and harvests", "period": "this_year", "blocks": [
            {"kind": "heading", "text": "The rain"},
            {"kind": "note", "text": "The farm's own rain gauge, month by month. (On a real farm, NASA's record for its place since 1981 can go beside it: the demo stays offline.)"},
            {"kind": "chart", "size": 3, "series": [{"key": "station.rain"}], "step": "month", "chart": "bar"},
            {"kind": "heading", "text": "What came in"},
            {"kind": "chart", "size": 2, "title": "Harvest by month", "series": [{"key": "harvest.kg"}], "step": "month", "chart": "bar"},
            {"kind": "number", "size": 1, "title": "Days of work", "series": [{"key": "work.days"}]},
            {"kind": "builtin", "name": "harvest"},
        ]})

    # ---------------------------------------------------------------- a picture for each wild kind
    def pictures(self) -> None:
        """An openly licensed iNaturalist photo, with its credit, on every heard and seen record (demo_photos.json,
        made once from api.inaturalist.org: cc0, cc-by, cc-by-sa, cc-by-nc and cc-by-nc-sa only). A real farm's
        pictures come from its own sightings, Hear The Wild or iNaturalist."""
        with open(os.path.join(os.path.dirname(__file__), "demo_photos.json"), encoding="utf-8") as fh:
            pics = json.load(fh)
        rows = self.con.execute("SELECT uid, attrs FROM events WHERE kind='observation' AND deleted_at IS NULL").fetchall()
        for uid, attrs in rows:
            a = json.loads(attrs or "{}")
            ph = pics.get(a.get("scientific") or "")
            if ph and not a.get("photo"):
                a.update(photo=ph["url"], photo_credit=ph["credit"])
                self.con.execute("UPDATE events SET attrs=? WHERE uid=?", (json.dumps(a), uid))
        self.con.commit()

    # ---------------------------------------------------------------- people and their work
    def people(self) -> Dict[str, Dict[str, Any]]:
        con = self.con
        y1, y2 = self.today.year - 1, self.today.year
        start = "%d-01-01" % (self.today.year - 2)
        out = {}
        for name, gender, role, w0, w1, w2 in PEOPLE:
            w = _book.add(con, "workers", {"name": name, "role": role, "day_wage": w0, "active": True,
                                           "attrs": {"gender": gender, "rate_from": start}}, DEVICE)
            for wage, year in ((w1, y1), (w2, y2)):
                d = dt.date(year, 4, 1)
                if wage and self.past(d):
                    w = _book.update(con, "workers", w["uid"], {"day_wage": wage, "attrs": {"rate_from": d.isoformat()}})
            if name == "Ramesh":
                w = _book.update(con, "workers", w["uid"], {"active": False, "notes": "Left at the end of March %d." % y1})
            out[name] = dict(w, gender=gender)
        return out

    def work(self, people: Dict[str, Dict[str, Any]]) -> None:
        con, rng = self.con, self.rng
        A, B, C, D, E = (self.area[k] for k in ("Pepper and coffee", "Fruit grove", "Spice garden", "Mini forest", "Kitchen garden"))
        first = dt.date(self.today.year - 2, 1, 1)
        left = dt.date(self.today.year - 1, 3, 31)
        def jobs(d: dt.date, who: str) -> Tuple[str, List[str], Optional[str]]:
            m = d.month
            if who == "Manju":
                if m in (12, 1, 2):
                    return "harvest", [A, C], "Black Pepper"
                if m in (3, 4, 5):
                    return "pruning", [A], "Silver Oak"
                return "spraying", [A, C], "Black Pepper"
            if m in (12, 1) and rng.random() < .7:
                return "harvest", [A], "Robusta Coffee"
            if m == 2 and rng.random() < .5:
                return "pruning", [A], "Robusta Coffee"
            if m in (2, 3, 4, 5) and rng.random() < .45:
                return "watering", rng.sample([A, B, C], 2), None
            if m in (4, 5) and rng.random() < .4:
                return "manure", [rng.choice([A, B, C])], None
            if m in (6, 7) and rng.random() < .3:
                return "planting", [rng.choice([B, D, C])], None
            if m in (7, 8, 9) and rng.random() < .25:
                return "spraying", [C], "Arecanut"
            if m in (9, 10, 11) and self.past(d) and d.year >= self.today.year - 1 and rng.random() < .3:
                return "harvest", [C], "Cardamom"
            if m in (10, 11, 12) and rng.random() < .35:
                return "mulching", [rng.choice([A, B])], None
            if rng.random() < .08:
                return rng.choice(("repairs", "fencing", "building")), [], None
            if rng.random() < .1:
                return "nursery", [], None
            if rng.random() < .15:
                return "weeding", [E], None
            return "weeding", [rng.choice([A, B, C])], None
        for d in _days(first, self.yday):
            if d.weekday() == 6 or self.rain.get(d.isoformat(), 0) > 45:
                continue
            for who, w in people.items():
                if who == "Ramesh" and d > left:
                    continue
                chance = {"Lakshmi": .72, "Ravi": .74, "Sunita": .4, "Ramesh": .6,
                          "Manju": .4 if d.month in (12, 1, 2, 4, 7, 8) else .03,
                          "Kavya": .6 if d.month in (12, 1, 9, 10) else 0}[who]
                if rng.random() > chance:
                    continue
                task, areas, crop = jobs(d, who)
                if task == "nursery":
                    areas = [self.area["Nursery"]]
                half = rng.random() < .07
                unpaid = (self.yday - d).days < 6 and who in ("Kavya", "Manju")
                _book.add(con, "work_days", {"day": d.isoformat(), "worker_uid": w["uid"], "days": .5 if half else 1,
                                             "task": task, "crop": crop, "paid": not unpaid,
                                             "attrs": {"areas": areas} if areas else {}}, DEVICE)

    # ---------------------------------------------------------------- harvests and what they sold for
    def lot(self, day: str, crop: str, kg: float, area: Optional[str] = None, plants: Optional[List[str]] = None,
            dry: Optional[float] = None, dried_after: int = 0, fate: str = "sold", count: Optional[int] = None,
            notes: Optional[str] = None) -> None:
        d = dt.date.fromisoformat(day)
        if not self.past(d):
            return
        body: Dict[str, Any] = {"day": day, "crop": crop, "weight_kg": round(kg, 1), "fate": fate}
        if area:
            body["area_uid"] = area
        sp = _journal._species(self.con, crop, False, DEVICE)
        if sp:
            body["species_uid"] = sp
        if plants:
            body["attrs"] = {"plants": plants}
        if count:
            body["count"] = count
        if notes:
            body["notes"] = notes
        dried = d + dt.timedelta(days=dried_after)
        if dry is not None and self.past(dried):
            body.update(dry_kg=round(dry, 1), dried_on=dried.isoformat(), moisture_pct=round(self.rng.uniform(10, 12.5), 1))
        lot = _book.add(self.con, "harvest_lots", body, DEVICE)
        if fate != "sold":
            return
        sell_day = dried + dt.timedelta(days=self.rng.randint(3, 20)) if dry is not None else d
        if dry is not None and not body.get("dry_kg"):
            return                                            # still drying: not sold yet
        if crop in BUYERS:
            buyer, cat, (lo, hi) = BUYERS[crop]
            qty = body.get("dry_kg") or kg
            what = "%s, lot %s" % ({"Black Pepper": "Dry black pepper", "Robusta Coffee": "Robusta dry cherry",
                                     "Cardamom": "Dry cardamom", "Turmeric": "Dry turmeric"}.get(crop, crop), lot["code"])
            self.bill(sell_day.isoformat(), cat, qty * self.rng.uniform(lo, hi), what, buyer, kind="sale", quantity=qty,
                      unit="kg", area_uid=area or lot.get("area_uid"), crop=crop, attrs={"lot": lot["uid"]})
        else:
            price = FRUIT_PRICE.get(crop, 40)
            cat = "Vegetables" if crop in ("Brinjal", "Tomato", "Chilli", "Malabar Spinach") else "Fruit"
            self.bill(sell_day.isoformat(), cat, kg * price, "%s, lot %s" % (crop, lot["code"]),
                      self.rng.choice(("Weekly market", "Organic shop in the city", "Neighbours")), kind="sale",
                      quantity=round(kg, 1), unit="kg", area_uid=lot.get("area_uid"), crop=crop, attrs={"lot": lot["uid"]})

    def alive(self, species: str, area: Optional[str] = None) -> List[Dict[str, Any]]:
        return [p for p in self.plants if p["species"] == species and p["alive"] and (area is None or p["area"] == area)]

    def harvests(self) -> None:
        rng = self.rng
        A, B, C = self.area["Pepper and coffee"], self.area["Fruit grove"], self.area["Spice garden"]
        T = self.today.year
        for back in (2, 1, 0):
            year, k = T - back, 3 - back                      # k: 1, 2, 3 seasons into bearing
            # pepper, Dec to Feb: green berries, dried in the yard to about a third
            for i, (m, dd) in enumerate(((1, 8), (1, 24), (2, 10))):
                kg = rng.uniform(25, 45) * k * .9          # about 5 kg of green berries a vine by the fifth year
                self.lot("%d-%02d-%02d" % (year, m, dd), "Black Pepper", kg, A, dry=kg * rng.uniform(.32, .36),
                         dried_after=rng.randint(7, 11), notes="Picked by hand; Manju did the tall trees." if i == 0 else None)
                if k > 1:
                    kg = rng.uniform(6, 12) * (k - 1)
                    self.lot("%d-%02d-%02d" % (year, m, dd + 2), "Black Pepper", kg, C, dry=kg * rng.uniform(.32, .35),
                             dried_after=rng.randint(7, 10))
            self.lot("%d-01-%02d" % (year, 18), "Black Pepper", rng.uniform(1.5, 3), A, dry=None, fate="kept",
                     notes="Kept for the house.")
            # robusta coffee: fresh cherry in December and January, sun-dried to about half
            for m, dd in ((1, 3), (1, 14)):
                kg = rng.uniform(80, 140) * k
                self.lot("%d-%02d-%02d" % (year, m, dd), "Robusta Coffee", kg, A, dry=kg * rng.uniform(.45, .5),
                         dried_after=rng.randint(14, 20))
            for dd in (4, 15):
                kg = rng.uniform(90, 150) * (k + 1)
                self.lot("%d-12-%02d" % (year, dd), "Robusta Coffee", kg, A, dry=kg * rng.uniform(.45, .5),
                         dried_after=rng.randint(14, 20))
            self.lot("%d-12-05" % year, "Black Pepper", rng.uniform(10, 16) * k, A, dry=0.33 * 12 * k, dried_after=9,
                     notes="The early vines near the well.")
            # cardamom from the second year of bearing: green capsules every month or so, dried to about a fifth
            if back <= 1:
                for m in (8, 9, 10, 11, 12):
                    kg = rng.uniform(3, 6) * (1 if back else 1.8)
                    self.lot("%d-%02d-%02d" % (year, m, rng.randint(5, 25)), "Cardamom", kg, C, dry=kg * rng.uniform(.19, .22),
                             dried_after=2)
            # turmeric from bed 4 in February, boiled and dried
            kg = rng.uniform(25, 40)
            self.lot("%d-02-20" % year, "Turmeric", kg, self.area["Bed 4"], dry=kg * rng.uniform(.18, .22), dried_after=16)
            # honey from the bee boxes, April and May
            if back <= 1:
                for m in (4, 5):
                    self.lot("%d-%02d-12" % (year, m), "Honey", rng.uniform(2.5, 5), None, fate="sold")
            # fruit, picked from the trees themselves, once they are old enough to bear
            for sp, months, kgs, bears in (("Papaya", (1, 3, 5, 8, 10, 12), (8, 18), 1), ("Banana", (2, 6, 9, 11), (12, 25), 1),
                                           ("Guava", (8, 9, 10), (6, 14), 2), ("Lime / Lemon", (2, 6, 10), (3, 7), 2),
                                           ("Mango", (4, 5), (10, 40), 3), ("Sapota", (11, 12, 1), (8, 20), 3),
                                           ("Jackfruit", (4, 5, 6), (15, 40), 4), ("Amla", (11, 12), (5, 12), 3),
                                           ("Rambutan", (7, 8), (4, 9), 4), ("Avocado", (7,), (6, 12), 4)):
                for m in months:
                    day = dt.date(year, m, rng.randint(2, 27))
                    trees = [p for p in self.alive(sp) if p["on"] <= day.replace(year=day.year - bears).isoformat()]
                    if not trees:
                        continue
                    first = not any(p["on"] <= day.replace(year=day.year - bears - 1).isoformat() for p in trees)
                    who = rng.sample(trees, min(len(trees), rng.randint(1, 3)))
                    self.lot(day.isoformat(), sp, rng.uniform(*kgs) * min(1.6, .5 + .25 * len(trees)),
                             plants=[p["uid"] for p in who], fate="kept" if first else rng.choice(("sold", "sold", "kept", "given")),
                             count=rng.randint(1, 3) if sp in ("Banana", "Jackfruit") else None,
                             notes="The first fruit from these trees." if first and m == months[0] else None)
            # vegetables from the beds, October to March
            for m in (10, 11, 12, 1, 2, 3):
                for sp, bed in (("Brinjal", "Bed 1"), ("Tomato", "Bed 2"), ("Chilli", "Bed 3"), ("Malabar Spinach", "Bed 4")):
                    if rng.random() < .7:
                        self.lot("%d-%02d-%02d" % (year, m, rng.randint(2, 27)), sp, rng.uniform(2, 9), self.area[bed],
                                 fate=rng.choice(("kept", "kept", "sold", "given")))

    # ---------------------------------------------------------------- money: bills, machines and buildings
    def money(self) -> None:
        rng, con, y0, T = self.rng, self.con, self.y0, self.today.year
        add = lambda body: _book.add(con, "assets", body, DEVICE)  # noqa: E731
        self.asset["land"] = add({"name": "The land, about 12.7 acres", "kind": "land", "bought_on": "%d-02-15" % y0,
                                  "cost": 8800000, "notes": "Bought as an old, run-down coffee plot."})["uid"]
        add({"name": "Farmhouse repairs", "kind": "house", "installed_on": "%d-05-30" % y0, "cost": 650000,
             "area_uid": self.area["Farmhouse"], "life_years": 30})
        self.asset["pump"] = add({"name": "Open-well pump", "kind": "pump", "model": "1 HP monoblock",
                                  "bought_on": "%d-03-05" % y0, "cost": 18500, "life_years": 10,
                                  "spot_uid": self.spot["Open well"], "attrs": {"hp": 1, "flow_lpm": 90}})["uid"]
        add({"name": "Drip system, blocks A and B", "kind": "irrigation", "installed_on": "%d-02-20" % (y0 + 1), "cost": 145000,
             "life_years": 12})
        add({"name": "Drip line, spice garden", "kind": "irrigation", "installed_on": "%d-03-01" % (y0 + 2), "cost": 38000,
             "life_years": 12})
        add({"name": "Brush cutter", "kind": "machine", "bought_on": "%d-08-12" % (y0 + 1), "cost": 32000, "life_years": 6,
             "warranty_until": "%d-08-12" % (y0 + 3)})
        add({"name": "Weather station", "kind": "sensor", "bought_on": "%d-12-10" % (T - 4), "cost": 15000, "life_years": 8,
             "spot_uid": self.spot["Weather station"]})
        add({"name": "Bird sound recorder", "kind": "sensor", "bought_on": "%d-02-20" % (T - 2), "cost": 9000, "life_years": 5,
             "spot_uid": self.spot["Sound recorder"], "notes": "A microphone and a small computer that names the birds it hears."})
        add({"name": "Bee boxes (2)", "kind": "other", "bought_on": "%d-01-10" % (T - 3), "cost": 6000})
        add({"name": "Drying tarpaulins", "kind": "tool", "bought_on": "%d-12-01" % (T - 3), "cost": 7400, "life_years": 4})
        # saplings, on the days they were planted
        for (sp, year), n in self._bought().items():
            price = {"Black Pepper": 25, "Robusta Coffee": 18, "Silver Oak": 15, "Gliricidia": 0}.get(sp, 120)
            if price:
                self.bill("%d-06-02" % year, "Seeds and plants", n * price, "%s saplings" % sp, "Nursery in town",
                          quantity=n, unit="plants", organic="allowed", task="planting")
        for y in range(y0, T + 1):
            d = lambda m, dd: "%d-%02d-%02d" % (y, m, dd)  # noqa: E731
            self.bill(d(5, 8), "Manure and compost", rng.uniform(14000, 18000), "Cow manure, two tractor loads",
                      "Dairy farmer down the road", quantity=2, unit="loads", organic="allowed", task="other")
            self.bill(d(6, 15), "Manure and compost", 200 * rng.uniform(28, 34), "Neem cake", "Farm shop in town",
                      quantity=200, unit="kg", organic="allowed")
            self.bill(d(1, 12), "Taxes", 1200, "Land tax for the year", "Village office")
            if y >= T - 2:
                self.bill(d(10, 3), "Certification fees", 5000, "Organic certification, group scheme, yearly fee",
                          "Organic farmers' group", organic="")
                for m in (6, 8):
                    self.bill(d(m, 20), "Organic sprays", rng.uniform(1800, 2600), "Copper sulphate and lime for Bordeaux mixture",
                              "Farm shop in town", quantity=10, unit="kg", organic="allowed", task="spray")
                self.bill(d(9, 5), "Organic sprays", rng.uniform(1200, 1600), "Pseudomonas and Trichoderma (bio-control)",
                          "Farm shop in town", quantity=4, unit="kg", organic="allowed", task="spray")
                self.bill(d(3, 10), "Organic sprays", rng.uniform(700, 900), "Neem oil", "Farm shop in town",
                          quantity=2, unit="L", organic="allowed", task="spray")
                self.bill(d(7, 12), "Pest control", rng.uniform(1500, 2100), "Rat traps and bait boxes", "Hardware shop",
                          task="rat control", organic="allowed")
                self.bill(d(4, 2), "Pest control", rng.uniform(600, 900), "Fruit fly traps", "Farm shop in town",
                          organic="allowed", task="other")
                self.bill(d(2, 25), "Repairs and servicing", rng.uniform(1800, 3200), "Pump serviced before summer",
                          "Pump mechanic")
                self.bill(d(11, 10), "Tools and equipment", rng.uniform(1500, 4000), "Sickles, a pruning saw and baskets",
                          "Hardware shop")
                self.bill(d(1, 30), "Transport", rng.uniform(1500, 2500), "Pickup hire to take pepper and coffee to town",
                          "Pickup owner in the village")
                self.bill(d(10, 15), "Seeds and plants", rng.uniform(600, 1200), "Vegetable seeds for the winter beds",
                          "Seed shop", organic="allowed")
                self.bill(d(3, 18), "Water and irrigation", rng.uniform(1200, 3500), "Drip spares: drippers, joiners, end caps",
                          "Irrigation shop")
                for m in range(1, 13):
                    dry = m in (1, 2, 3, 4, 5, 12)
                    self.bill(d(m, 7), "Fuel and power", rng.uniform(900, 1500) if dry else rng.uniform(300, 500),
                              "Electricity bill (pump and house)", "Electricity board")
                    if m in (3, 6, 9, 11):
                        self.bill(d(m, 18), "Fuel and power", rng.uniform(500, 900), "Petrol for the brush cutter", "Petrol pump",
                                  quantity=6, unit="L")
                    if y > T - 2 or m >= 8:
                        self.bill(d(m, 3), "Animal feed", rng.uniform(700, 1100), "Chicken feed", "Feed shop",
                                  quantity=25, unit="kg")

    def _bought(self) -> Dict[Tuple[str, int], int]:
        out: Dict[Tuple[str, int], int] = {}
        for p in self.plants:
            if "Came up by itself" in (self.con.execute("SELECT source FROM plantings WHERE uid=?", (p["uid"],)).fetchone()[0] or ""):
                continue
            if "own" in (self.con.execute("SELECT source FROM plantings WHERE uid=?", (p["uid"],)).fetchone()[0] or ""):
                continue
            k = (p["species"], int(p["on"][:4]))
            out[k] = out.get(k, 0) + 1
        return out

    # ---------------------------------------------------------------- stock, compost, nursery, animals, soil, water use
    def registers(self) -> None:
        con, rng, T = self.con, self.rng, self.today.year
        add = lambda kind, body: _book.add(con, kind, body, DEVICE)  # noqa: E731
        for name, cat, unit in (("Neem cake", "Manure and compost", "kg"), ("Jeevamrutham", "Manure and compost", "L"),
                                ("Vermicompost", "Manure and compost", "kg"), ("Chicken feed", "Animal feed", "kg"),
                                ("Copper sulphate", "Organic sprays", "kg")):
            self.stock[name] = add("stock_items", {"name": name, "category": cat, "unit": unit, "organic": "allowed",
                                                   "reorder_at": 20 if unit == "kg" else None})["uid"]
        for y in range(T - 2, T + 1):
            # bought on the bills (the stock page reads them); what was used is written here
            for item, d, qty in (("Neem cake", "%d-06-20" % y, 60), ("Neem cake", "%d-07-25" % y, 70),
                                 ("Neem cake", "%d-09-10" % y, 50), ("Copper sulphate", "%d-06-22" % y, 9),
                                 ("Copper sulphate", "%d-08-22" % y, 9)):
                if self.past(dt.date.fromisoformat(d)):
                    add("stock_moves", {"item_uid": self.stock[item], "day": d, "qty": qty, "why": "used",
                                        "area_uid": rng.choice([self.area["Pepper and coffee"], self.area["Spice garden"]])})
        # jeevamrutham every few weeks through the growing months; vermicompost twice a year
        for y in range(T - 2, T + 1):
            for m in (4, 5, 6, 8, 9, 10, 11):
                d0 = dt.date(y, m, rng.randint(1, 10))
                if not self.past(d0 + dt.timedelta(days=9)):
                    continue
                b = add("compost_batches", {"name": "Jeevamrutham %s" % d0.strftime("%b %Y"), "kind": "liquid",
                                            "method": "jeevamrutham", "started_on": d0.isoformat(), "volume": 200,
                                            "unit": "L", "spot_uid": None, "area_uid": self.area["Compost corner"],
                                            "inputs": {"cow dung": "10 kg", "cow urine": "10 L", "jaggery": "2 kg",
                                                       "gram flour": "2 kg", "soil from under a tree": "1 handful",
                                                       "water": "200 L"},
                                            "status": "ready", "ready_on": (d0 + dt.timedelta(days=5)).isoformat(),
                                            "stock_uid": self.stock["Jeevamrutham"]})
                for k in range(1, 5):
                    add("compost_logs", {"batch_uid": b["uid"], "day": (d0 + dt.timedelta(days=k)).isoformat(), "what": "stirred"})
                for k, area in enumerate(rng.sample([self.area[x] for x in ("Pepper and coffee", "Fruit grove", "Spice garden")], 2)):
                    add("compost_logs", {"batch_uid": b["uid"], "day": (d0 + dt.timedelta(days=6 + k)).isoformat(),
                                         "what": "applied", "qty": 100, "unit": "L", "area_uid": area})
                con.execute("UPDATE compost_batches SET status='used' WHERE uid=?", (b["uid"],))
            for m in (3, 9):
                d0 = dt.date(y, m, 1)
                if not self.past(d0):
                    continue
                ready = d0 + dt.timedelta(days=75)
                done = self.past(ready)
                b = add("compost_batches", {"name": "Vermicompost tank %s" % d0.strftime("%b %Y"), "kind": "solid",
                                            "method": "vermicompost", "started_on": d0.isoformat(), "volume": 300 if done else None,
                                            "unit": "kg", "area_uid": self.area["Compost corner"],
                                            "inputs": {"cow dung": "200 kg", "dry leaves": "6 sacks", "kitchen waste": "weekly"},
                                            "status": "ready" if done else "making",
                                            "ready_on": ready.isoformat() if done else None,
                                            "stock_uid": self.stock["Vermicompost"] if done else None})
                add("compost_logs", {"batch_uid": b["uid"], "day": (d0 + dt.timedelta(days=20)).isoformat(), "what": "watered"})
                add("compost_logs", {"batch_uid": b["uid"], "day": (d0 + dt.timedelta(days=40)).isoformat(), "what": "checked",
                                     "temp_c": round(rng.uniform(26, 31), 1), "notes": "Plenty of worms, smells of forest soil."})
                if done and self.past(ready + dt.timedelta(days=10)):
                    add("compost_logs", {"batch_uid": b["uid"], "day": (ready + dt.timedelta(days=10)).isoformat(), "what": "applied",
                                         "qty": 300, "unit": "kg", "area_uid": self.area["Kitchen garden"]})
        add("compost_batches", {"name": "Leaf and manure heap", "kind": "solid", "method": "heap",
                                "started_on": (self.today - dt.timedelta(days=40)).isoformat(), "unit": "kg",
                                "area_uid": self.area["Compost corner"], "status": "making",
                                "inputs": {"dry leaves": "lots", "cow manure": "1 load", "coffee pulp": "from the harvest"}})
        # the nursery
        pepper = self.alive("Black Pepper")[0]
        for crop, method, start, n, alive, status, ready in (
                ("Black Pepper", "cutting", (T - 1, 2, 10), 120, 96, "planted", (T - 1, 6, 1)),
                ("Gliricidia", "cutting", (T, 5, 2), 60, 52, "ready", (T, 6, 20)),
                ("Jamun", "seed", (T, 6, 25), 40, 31, "growing", None),
                ("Robusta Coffee", "seed", (T, 11, 5), 200, 180, "growing", None),
                ("Amla", "graft", (T - 2, 7, 1), 10, 9, "planted", (T - 2, 8, 1))):
            d = dt.date(*start)
            if not self.past(d):
                continue
            add("nursery_batches", {"crop": crop, "method": method, "started_on": d.isoformat(), "started_count": n,
                                    "alive_count": alive, "status": status,
                                    "ready_on": dt.date(*ready).isoformat() if ready and self.past(dt.date(*ready)) else None,
                                    "mother_uid": pepper["uid"] if crop == "Black Pepper" else None,
                                    "species_uid": _journal._species(con, crop, False, DEVICE),
                                    "source": "Our own vines" if crop == "Black Pepper" else "Our own seed"
                                    if method == "seed" else "Our own hedge" if crop == "Gliricidia" else "Nursery in town"})
        # hens and pond fish
        hen_start = dt.date(T - 2, 8, 10)
        hens = add("animal_groups", {"name": "Desi hens", "kind": "poultry", "breed": "Country hens",
                                     "started_on": hen_start.isoformat(), "started_count": 12, "cost": 4800,
                                     "source": "A neighbour", "home_area_uid": self.area["Compost corner"], "status": "active"})
        for d, what, n, more in (((T - 1, 2, 14), "born", 7, {}), ((T - 1, 9, 3), "died", 1, {"cause": "Taken by a mongoose"}),
                                 ((T, 1, 20), "eaten", 2, {}), ((T, 3, 1), "counted", 16, {}),
                                 ((T, 5, 30), "sold", 3, {"amount": 1500, "to_whom": "Neighbours"}),
                                 ((T, 11, 1), "treated", None, {"notes": "Neem leaves in their water for lice."})):
            if self.past(dt.date(*d)):
                add("animal_events", dict({"group_uid": hens["uid"], "day": dt.date(*d).isoformat(), "what": what,
                                           "count": n}, **more))
        for k in range(24):
            d = (self.today.replace(day=1) - dt.timedelta(days=30 * k)).replace(day=2)
            if hen_start < d and self.past(d):
                add("animal_events", {"group_uid": hens["uid"], "day": d.isoformat(), "what": "fed", "qty": 25, "unit": "kg",
                                      "stock_uid": self.stock["Chicken feed"]})
        fish_start = dt.date(T - 1, 7, 15)
        if self.past(fish_start):
            fish = add("animal_groups", {"name": "Pond fish", "kind": "fish", "breed": "Rohu and catla fingerlings",
                                         "scientific": "Labeo rohita", "started_on": fish_start.isoformat(),
                                         "started_count": 200, "cost": 1600, "source": "Fisheries department hatchery",
                                         "home_spot_uid": None, "home_area_uid": self.spot["Farm pond"],
                                         "status": "active"})
            for d, what, n in (((T, 2, 1), "counted", 150), ((T, 4, 20), "eaten", 6)):
                if self.past(dt.date(*d)):
                    add("animal_events", {"group_uid": fish["uid"], "day": dt.date(*d).isoformat(), "what": what, "count": n})
        # soil: the first test, and one after five years of mulch and manure
        add("soil_tests", {"day": "%d-03-12" % self.y0, "sample": "Six spots across the farm, mixed", "ph": 5.3, "ec": 0.08,
                           "oc_pct": 0.82, "n": 210, "p": 9, "k": 140,
                           "attrs": {"lab": "District soil testing lab", "npk_unit": "kg/ha"}})
        d = self.day(0, 3, 14)
        if d:
            add("soil_tests", {"day": d, "sample": "Six spots across the farm, mixed", "area_uid": None, "ph": 5.9, "ec": 0.12,
                               "oc_pct": 1.55, "n": 290, "p": 14, "k": 185,
                               "attrs": {"lab": "District soil testing lab", "npk_unit": "kg/ha", "texture": "loamy",
                                         "note": "Organic carbon nearly doubled since the first test."}})
            # the kitchen garden, tested on its own: years of compost show
            if self.area.get("Kitchen garden"):
                add("soil_tests", {"day": d, "sample": "Kitchen garden beds", "area_uid": self.area["Kitchen garden"],
                                   "ph": 6.4, "ec": 0.18, "oc_pct": 2.1, "n": 340, "p": 32, "k": 240,
                                   "attrs": {"lab": "District soil testing lab", "npk_unit": "kg/ha", "texture": "loamy",
                                             "depth_cm": 15}})
        # water: the open well, tested before the dry months
        d = self.day(0, 2, 20)
        if d:
            add("water_tests", {"day": d, "source": "open well", "spot_uid": self.spot["Open well"], "ph": 6.9, "ec": 0.32,
                                "tds": 205, "attrs": {"lab": "District soil testing lab", "hardness": 110, "chloride": 38,
                                                      "nitrate": 6, "iron": 0.4}})
        # feeding the soil beyond the compost heaps: the birds' roosts, mulch and green manure
        for (m, dd), what, area, qty, unit, note in (
                ((6, 20), "green manure", "Kitchen garden", None, None, "Sunn hemp sown in the beds, turned in at flowering"),
                ((9, 5), "bird droppings", "Fruit grove", None, None, "Under the jamun where the bulbuls and barbets roost"),
                ((10, 2), "mulch", "Spice garden", 40, "baskets", "Leaf litter and coffee husk"),
                ((11, 15), "wood ash", "Kitchen garden", 10, "kg", "From the kitchen fire")):
            d = self.day(0, m, dd)
            if d and self.area.get(area):
                add("fertility_inputs", {"day": d, "what": what, "area_uid": self.area[area], "qty": qty, "unit": unit,
                                         "notes": note})
        # this year's budget
        add("budgets", {"name": "Farm year %d" % T, "first": "%d-01-01" % T, "last": "%d-12-31" % T,
                        "spend": {"Labour": 820000, "Manure and compost": 32000, "Organic sprays": 9000, "Pest control": 3000,
                                  "Fuel and power": 14000, "Animal feed": 12000, "Repairs and servicing": 4000,
                                  "Tools and equipment": 4000, "Transport": 3000, "Certification fees": 5000,
                                  "Water and irrigation": 4000, "Seeds and plants": 3000, "Taxes": 1200},
                        "earn": {"Pepper": 260000, "Coffee": 160000, "Spices": 60000, "Fruit": 30000, "Honey": 4000,
                                 "Vegetables": 6000}, "notes": "Pepper and coffee pay the wages; the fruit is a bonus."})
        # watering in the dry months
        zones = [(self.area["Zone A, coffee"], (90, 120)), (self.area["Zone B, fruit"], (60, 90)),
                 (self.area["Zone C, spices"], (45, 75))]
        for d in _days(dt.date(T - 2, 1, 1), self.yday):
            if d.month not in (1, 2, 3, 4, 5, 12) or (d.month == 5 and d.day > 25):
                continue
            if self.rain.get(d.isoformat(), 0) > 5 or (d - dt.date(T - 2, 1, 1)).days % 3:
                continue
            for z, (lo, hi) in zones:
                if d.month in (12, 1) and z != zones[0][0] and rng.random() < .5:
                    continue
                add("irrigation_runs", {"day": d.isoformat(), "start": "07:%02d" % rng.randint(0, 40),
                                        "minutes": rng.randint(lo, hi), "zone_uid": z, "source": "open well",
                                        "pump_uid": self.asset["pump"]})

    # ---------------------------------------------------------------- to-dos and a plan
    def todos(self) -> None:
        con, T = self.con, self.today
        _tasks.lists(con)
        lid = lambda n: _tasks._list_uid(con, n)  # noqa: E731
        ahead = lambda n: (T + dt.timedelta(days=n)).isoformat()  # noqa: E731
        for title, lst, due, more in (
                ("Tie the pepper vines back after the wind", "Farm work", ahead(2), {"priority": 2}),
                ("Order 50 Gliricidia stakes for the new vanilla", "Errands", ahead(6), {}),
                ("Service the pump before summer", "Farm work", ahead(60), {"notes": "Check the foot valve and the belt."}),
                ("Renew the organic certificate papers", "Certification", ahead(35),
                 {"steps": ["Collect the input bills", "Update the field map", "Send the form to the group"]}),
                ("Plant 20 more natives in the mini forest", "Planting", "%d-06-15" % (T.year + 1), {}),
                ("Check the bee boxes", "Farm work", ahead(4), {"repeat": "monthly"}),
                ("Make a fresh drum of jeevamrutham", "Farm work", ahead(1), {"repeat": "every 2 weeks"}),
                ("Fix the hen coop door", "Farm work", ahead(0), {"priority": 3, "notes": "The mongoose got in again."})):
            try:
                _tasks.add(con, dict({"title": title, "list_uid": lid(lst), "due": due}, **more), today=T)
            except ValueError:
                _tasks.add(con, {"title": title, "list_uid": lid(lst), "due": due}, today=T)
        for title, lst, back in (("Dig pits for the new fruit trees", "Planting", 560), ("Spread mulch under the coffee", "Farm work", 12),
                                 ("Fix the gate latch", "Errands", 25), ("Send the pepper sample to the trader", "Errands", 300)):
            d = (T - dt.timedelta(days=back)).isoformat()
            t = _tasks.add(con, {"title": title, "list_uid": lid(lst), "due": d}, today=T)
            _tasks.done(con, t["uid"], today=T)
            rec = json.loads(con.execute("SELECT attrs FROM tasks WHERE uid=?", (t["uid"],)).fetchone()[0]).get("record_uid")
            con.execute("UPDATE tasks SET done_at=? WHERE uid=?", (d + "T11:00:00Z", t["uid"]))
            if rec:
                con.execute("UPDATE events SET at=? WHERE uid=?", (d + "T12:00:00Z", rec))
        con.commit()

    def plan(self) -> None:
        con = self.con
        grid, _ = _planner.layout(con)
        m = lambda x, y: dict(zip(("x", "y"), grid.m(*ll(x, y))))  # noqa: E731
        items = [
            {"what": "Indian Coral Tree (Erythrina variegata)", "area": "Fruit grove", "layer": "canopy", "goal": "pollinators",
             "season": "monsoon", "spacing_m": 16, "points": [m(160 + 16 * i, 12) for i in range(6)],
             "why": "Red flowers in the dry months feed sunbirds, bees and mynas when little else is flowering, and the "
                    "leaves fix nitrogen.", "guild": "hedge"},
            {"what": "Jamun (Syzygium cumini)", "area": "Mini forest", "layer": "canopy", "goal": "birds", "season": "monsoon",
             "spacing_m": 6, "points": [m(25 + 8 * i, 172) for i in range(4)],
             "why": "Barbets, bulbuls, orioles and hornbills come for the fruit and spread the seed."},
            {"what": "Ixora (Ixora coccinea)", "area": "Kitchen garden", "layer": "shrub", "goal": "pollinators",
             "season": "monsoon", "spacing_m": 2, "points": [m(92 + 5 * i, 108) for i in range(10)],
             "why": "Flowers most of the year: butterflies and sunbirds by the house."},
            {"what": "Champak (Magnolia champaca)", "area": "Mini forest", "layer": "canopy", "goal": "native",
             "season": "monsoon", "spacing_m": 8, "points": [m(70, 112), m(76, 122), m(72, 140)],
             "why": "A native, scented tree; its fruit feeds birds in the dry season."},
            {"what": "Bamboo (Bambusa bambos)", "area": "Fruit grove", "layer": "high canopy", "goal": "water",
             "season": "monsoon", "spacing_m": 6, "points": [m(242, 58), m(242, 66), m(242, 74)],
             "why": "Holds the soil along the planned swale and gives poles for the farm."},
        ]
        out = _planner.draft(con, ["pollinators", "birds", "water"], "Something flowering in the dry months, more food "
                             "for birds, and stopping the run-off in the fruit grove.",
                             ask=lambda system, user: {"summary": "Fill the gaps in the dry season: nectar for sunbirds and "
                                                       "bees from January to April, fruit for birds in the mini forest, and "
                                                       "deep roots along the planned swale.", "items": items})
        p = out["plans"][0]
        key = "plan:" + p["uid"]
        head = json.loads(con.execute("SELECT value FROM farm_meta WHERE key=?", (key,)).fetchone()[0])
        head.update(by="local:demo", at=(self.today - dt.timedelta(days=20)).isoformat() + "T10:00:00Z")
        con.execute("UPDATE farm_meta SET value=? WHERE key=?", (json.dumps(head), key))
        for it in p["items"]:
            if it["what"].startswith("Ixora"):
                _planner.decide(con, it["uid"], "accepted", DEVICE)
            elif it["what"].startswith("Champak"):
                _planner.decide(con, it["uid"], "declined", DEVICE)
        con.commit()

    # ---------------------------------------------------------------- the farmer's own journal
    def diary(self) -> None:
        con = self.con
        A, B, C, D = "Pepper and coffee", "Fruit grove", "Spice garden", "Mini forest"
        avocado = next((p["label"] for p in self.alive("Avocado")), None)
        rambutan = next((p["label"] for p in self.alive("Rambutan")), None)
        entries = [
            ((2, 1, 18), "Picked the first pepper from the young vines in the pepper and coffee block: only a few kilos, "
             "but they are bearing at last! A Malabar Whistling Thrush was singing by the well at dawn. #pepper",
             [{"type": "work", "work_kind": "harvest", "summary": "First pepper picked from the young vines", "place": A},
              {"type": "sighting", "species": "Malabar Whistling Thrush", "summary": "Malabar Whistling Thrush singing by the well"}]),
            ((2, 3, 2), "Very dry. Watered the fruit grove twice this week from the open well; the water is down to about "
             "7 m. Mulched the young mangoes with dry leaves.",
             [{"type": "weather", "summary": "Very dry; no rain for weeks"},
              {"type": "work", "work_kind": "watered", "summary": "Watered the fruit grove twice from the well", "place": B},
              {"type": "work", "work_kind": "mulched", "summary": "Mulched the young mangoes with dry leaves", "place": B}]),
            ((2, 4, 21), "First pre-monsoon shower in the evening! The whole farm smelled of wet earth. The koels have "
             "been calling all week.",
             [{"type": "weather", "summary": "First pre-monsoon shower"},
              {"type": "sighting", "species": "Asian Koel", "summary": "Koels calling all week"}]),
            ((2, 6, 9), "Monsoon is here. Planted 6 Honge saplings along the swale in the mini forest with Ravi and Lakshmi.",
             [{"type": "planted", "species": "Honge", "count": 6, "place": D, "summary": "6 Honge planted along the swale"}]),
            ((2, 7, 16), "Rain all night. The swale in the mini forest filled up and held the water: no gully this year. "
             "Two pepper vines on the silver oaks near the gate show quick wilt. #pepper",
             [{"type": "weather", "summary": "Heavy rain all night"},
              {"type": "work", "work_kind": "disease", "summary": "Quick wilt on two pepper vines near the gate", "place": A},
              {"type": "note", "summary": "The mini forest swale held the water"}]),
            ((2, 8, 30), "Sprayed Bordeaux mixture on the pepper and the arecanut before the next spell of rain.",
             [{"type": "work", "work_kind": "input_applied", "summary": "Sprayed Bordeaux mixture on pepper and arecanut",
               "place": C, "amount": "200 L"}]),
            ((2, 10, 12), "A Malabar giant squirrel in the big jackfruit tree! First time on the farm.",
             [{"type": "sighting", "species": "Malabar giant squirrel", "summary": "Malabar giant squirrel in the jackfruit tree"}]),
            ((2, 11, 25), "Lots of Common Crow and Blue Tiger butterflies on the Ixora by the path. The mini forest is "
             "starting to feel like a forest.",
             [{"type": "sighting", "species": "Common Crow", "summary": "Common Crow butterflies on the Ixora"},
              {"type": "sighting", "species": "Blue Tiger", "summary": "Blue Tigers on the Ixora"}]),
            ((1, 1, 10), "Coffee picking done in the pepper and coffee block. The cherry is spread out on the drying yard. #coffee",
             [{"type": "work", "work_kind": "harvest", "summary": "Coffee picking finished", "place": A}]),
            ((1, 2, 14), "Pruned the coffee after the harvest and lopped the lower branches of the silver oaks to let some light in.",
             [{"type": "work", "work_kind": "pruned", "summary": "Pruned the coffee and lopped the silver oaks", "place": A}]),
            ((1, 3, 3), "Ramesh is leaving at the end of the month to work in town. We will miss him.",
             [{"type": "note", "summary": "Ramesh leaves at the end of the month"}]),
            ((1, 4, 1), "New day wages from today: 450 for Lakshmi, Sunita and Kavya, 550 for Ravi, 750 for Manju's tree work.",
             [{"type": "note", "summary": "New day wages from today"}]),
            ((1, 5, 18), "Gave 200 litres of jeevamrutham to the fruit grove and the spice garden.",
             [{"type": "work", "work_kind": "input_applied", "summary": "Jeevamrutham in the fruit grove", "place": B, "amount": "100 L"},
              {"type": "work", "work_kind": "input_applied", "summary": "Jeevamrutham in the spice garden", "place": C, "amount": "100 L"}]),
            ((1, 6, 3), "Planted turmeric and ginger in bed 4 now the rain has come.",
             [{"type": "planted", "species": "Turmeric", "count": 40, "place": "Bed 4", "summary": "Turmeric in bed 4"},
              {"type": "planted", "species": "Ginger", "count": 25, "place": "Bed 4", "summary": "Ginger in bed 4"}]),
            ((1, 9, 26), "Planted the winter beds: brinjal and tomato seedlings from the nursery in beds 1 and 2, chillies "
             "in bed 3 and Malabar spinach on the fence of bed 4.",
             [{"type": "planted", "species": "Brinjal", "count": 24, "place": "Bed 1", "summary": "Brinjal in bed 1"},
              {"type": "planted", "species": "Tomato", "count": 24, "place": "Bed 2", "summary": "Tomato in bed 2"},
              {"type": "planted", "species": "Chilli", "count": 30, "place": "Bed 3", "summary": "Chilli in bed 3"},
              {"type": "planted", "species": "Malabar Spinach", "count": 8, "place": "Bed 4", "summary": "Malabar spinach on the fence"}]),
            ((1, 7, 5), "Indian bullfrogs calling from the pond all night. A rat snake was hunting near the compost corner.",
             [{"type": "sighting", "species": "Indian bullfrog", "summary": "Bullfrogs calling from the pond"},
              {"type": "sighting", "species": "Indian rat snake", "summary": "Rat snake near the compost corner"}]),
            ((1, 8, 19), "First cardamom picking in the spice garden, about 4 kg green. Dried it the same week.",
             [{"type": "work", "work_kind": "harvest", "summary": "First cardamom picked", "place": C, "amount": "4 kg"}]),
            ((1, 9, 12), "White stem borer in two robusta bushes near the path. Cut the stems and burnt them.",
             [{"type": "work", "work_kind": "pest", "summary": "White stem borer in two coffee bushes", "place": A}]),
            ((1, 10, 28), "Planted 30 marigolds between the vegetable beds, for the hoverflies and against the nematodes.",
             [{"type": "planted", "species": "Marigold", "count": 30, "place": "Bed 2", "summary": "30 marigolds between the beds"}]),
            ((1, 12, 6), "Started picking coffee. The cherry looks heavier than last year. #coffee",
             [{"type": "work", "work_kind": "harvest", "summary": "Coffee picking started", "place": A}]),
            ((0, 1, 15), "Pepper harvest going well; Manju is climbing the tall silver oaks. Sunbirds everywhere on the coral trees.",
             [{"type": "work", "work_kind": "harvest", "summary": "Pepper harvest", "place": A},
              {"type": "sighting", "species": "Purple-rumped Sunbird", "summary": "Sunbirds on the coral trees"}]),
            ((0, 2, 20), "Dug the turmeric from bed 4. Boiled it and spread it out to dry.",
             [{"type": "work", "work_kind": "harvest", "summary": "Turmeric dug and boiled", "place": "Bed 4"}]),
            ((0, 4, 1), "From this month everyone gets the same day pay: 600, women and men alike. It is the same work.",
             [{"type": "note", "summary": "Equal day pay for everyone from April"}]),
            ((0, 5, 2), "Hottest day so far, 34 degrees in the afternoon. The pond is down to a metre. Birds queueing at the water bowl.",
             [{"type": "weather", "summary": "Hottest day so far"}]),
            ((0, 6, 30), "The rambutans are flowering for the first time!",
             [{"type": "work", "work_kind": "other", "summary": "Rambutan flowering for the first time",
               "plants": [rambutan] if rambutan else []}]),
            ((0, 7, 20), "First avocados: nine fruit from one tree. Not selling these, we are eating them!",
             [{"type": "work", "work_kind": "harvest", "summary": "First avocados", "plants": [avocado] if avocado else [],
               "amount": "9 fruit"}]),
            ((0, 8, 14), "Planted 6 pepper cuttings on the silver oaks in the pepper and coffee block, where vines died last year.",
             [{"type": "planted", "species": "Black Pepper", "count": 6, "support_species": "Silver Oak", "place": A,
               "summary": "6 pepper cuttings on the silver oaks"}]),
            ((0, 9, 8), "Saw a Malabar Trogon in the mini forest. Could not believe my eyes.",
             [{"type": "sighting", "species": "Malabar Trogon", "summary": "Malabar Trogon in the mini forest", "place": D}]),
            ((0, 10, 3), "Weeded the fruit grove and left the weeds as mulch under the trees.",
             [{"type": "work", "work_kind": "mulched", "summary": "Weeds left as mulch in the fruit grove", "place": B}]),
            ((0, 11, 18), "Cool mornings now, 16 degrees. The ashy drongos are back for the winter.",
             [{"type": "weather", "summary": "Cool mornings"},
              {"type": "sighting", "species": "Ashy Drongo", "summary": "Ashy drongos back for the winter"}]),
            ((0, 12, 2), "Coffee picking started; the first two days gave about 180 kg of fresh cherry. #coffee",
             [{"type": "work", "work_kind": "harvest", "summary": "Coffee picking started", "place": A, "amount": "180 kg"}]),
        ]
        recent = [
            (3, "A mongoose took one of the hens last night. The coop door needs fixing.",
             [{"type": "note", "summary": "A mongoose took a hen"},
              {"type": "sighting", "species": "Indian grey mongoose", "summary": "Mongoose at the hen coop"}]),
            (1, "Quiet day. Walked the farm in the evening; the mini forest canopy has closed over the swale.",
             [{"type": "note", "summary": "The mini forest canopy has closed over the swale"}]),
        ]
        dated = [(self.day(*k), text, items) for k, text, items in entries]
        dated += [((self.today - dt.timedelta(days=back)).isoformat(), text, items) for back, text, items in recent]
        for i, (day, text, items) in enumerate(sorted((x for x in dated if x[0]), key=lambda x: x[0])):
            uid = _uid("journal", i, day)
            _journal.save_entry(con, text, day + "T18:30:00+05:30", DEVICE, person=OWNER, uid=uid,
                                starred=i % 9 == 4)
            _journal.apply(con, uid, [dict(it, when=day) for it in items], day, DEVICE)
            con.execute("UPDATE journal SET status='read', reader='local:demo' WHERE uid=?", (uid,))
        con.commit()

    # ---------------------------------------------------------------- moments from the phone: names, heights, care
    def moments(self) -> List[Dict[str, Any]]:
        """What a phone would send: names, heights, care. Sent through sync, as the phone does, once the rest is in."""
        rng = self.rng
        events: List[Dict[str, Any]] = []
        with open(os.path.join(os.path.dirname(__file__), "names.json"), encoding="utf-8") as fh:
            names = json.load(fh)
        pairs = names.get("pairs") or []
        peppers = [p for p in self.alive("Black Pepper") if p["area"] == self.area["Pepper and coffee"]]
        for k, pair in enumerate(pairs[:5]):
            if k >= len(peppers):
                break
            vine = peppers[k * 7 % len(peppers)]
            sup = self.con.execute("SELECT support_uid FROM plantings WHERE uid=?", (vine["uid"],)).fetchone()[0]
            day = self.day(1, 6, 10 + k) or vine["on"]
            events.append({"uid": _uid("named", vine["uid"]), "kind": "named", "at": day, "subject_uid": vine["uid"],
                           "name": pair["climber"]})
            if sup:
                events.append({"uid": _uid("named", sup), "kind": "named", "at": day, "subject_uid": sup, "name": pair["support"]})
        for sp, name in (("Jackfruit", "Old Faithful"), ("Mango", "Sweetheart"), ("Avocado", "Butterball"),
                         ("Kadamba", "Lantern"), ("Neem", "Doctor")):
            xs = self.alive(sp)
            if xs:
                events.append({"uid": _uid("named", xs[0]["uid"]), "kind": "named", "at": self.day(1, 9, 1) or xs[0]["on"],
                               "subject_uid": xs[0]["uid"], "name": name})
        grow = {"Silver Oak": 1.6, "Jackfruit": .9, "Indian Coral Tree": 1.3, "Mango": .7, "Robusta Coffee": .35,
                "Black Pepper": .9, "Arecanut": .8, "Kadamba": 1.8, "Arjuna": 1.2, "Honge": 1.0, "Jamun": .9,
                "Avocado": .8, "Rambutan": .6, "Nutmeg": .5}
        chosen = [p for p in self.plants if p["species"] in grow and p["alive"]]
        for p in rng.sample(chosen, min(60, len(chosen))):
            planted = dt.date.fromisoformat(p["on"])
            for back in (2, 1, 0):
                d = dt.date(self.today.year - back, 11, rng.randint(1, 25))
                if not self.past(d) or d <= planted:
                    continue
                yrs = (d - planted).days / 365.0
                h = round(min(18.0, 0.4 + grow[p["species"]] * yrs * rng.uniform(.85, 1.15)), 2)
                events.append({"uid": _uid("measured", p["uid"], d), "kind": "measured", "at": d.isoformat(),
                               "subject_uid": p["uid"], "height_m": h,
                               "health": "Stressed" if rng.random() < .08 else "Healthy"})
        care = [("mulched", "Mulched with coffee pulp and leaves", "Robusta Coffee", (11, 12)),
                ("pruned", "Lopped the lower branches for light", "Silver Oak", (4, 5)),
                ("input_applied", "Neem cake at the base", "Black Pepper", (6,)),
                ("input_applied", "Sprayed neem oil on the new leaves", "Mango", (2, 3)),
                ("pest", "Mealybugs on the new shoots", "Guava", (3, 4)),
                ("disease", "Leaf spot after the rains", "Papaya", (8, 9)),
                ("watered", "Hand-watered in the heat", "Rambutan", (3, 4, 5))]
        for kind, note, sp, months in care:
            for p in rng.sample(self.alive(sp), min(6, len(self.alive(sp)))):
                for back in (1, 0):
                    d = dt.date(self.today.year - back, rng.choice(months), rng.randint(1, 27))
                    if self.past(d) and d.isoformat() > p["on"]:
                        events.append({"uid": _uid(kind, p["uid"], d), "kind": kind, "at": d.isoformat() + "T08:30:00+05:30",
                                       "subject_uid": p["uid"], "notes": note})
        return events

    # ---------------------------------------------------------------- pretend switches: the drip valves, the well's motor
    def switches(self) -> None:
        """Valves, the motor, a light and two sensors, switched with pretend switches (nothing real), and a week of
        mornings in the switch log."""
        con, s = self.con, _shapes.save_shape
        for name, layer, (x, y), notes in (
                ("Well pump", "borewell", (90, 180), "2 hp motor on the open well; fills the header tank."),
                ("Shed light", "switch", (145, 184), "The light over the tool shed door."),
                ("Soil moisture, coffee", "sensor", (70, 60), "A soil moisture probe at 30 cm in the coffee block.")):
            self.spot[name] = s(con, {"table": "spots", "layer": layer, "name": name, "geometry": point(x, y), "notes": notes},
                                DEVICE, commit=False)["uid"]
        _controls.pretend(con, [
            (self.spot["Valve A"], "valve.zone_a_coffee", "Zone A valve (coffee)", {}),
            (self.spot["Valve B"], "valve.zone_b_fruit", "Zone B valve (fruit)", {}),
            (self.spot["Valve C"], "valve.zone_c_spices", "Zone C valve (spices)", {}),
            (self.spot["Well pump"], "switch.well_pump", "Well pump", {}),
            (self.spot["Shed light"], "light.shed", "Shed light", {}),
            (self.spot["Header tank"], "sensor.header_tank_level", "Header tank level",
             {"value": 72, "unit_of_measurement": "%", "kind": "tank", "filled_by": "switch.well_pump"}),
            (self.spot["Soil moisture, coffee"], "sensor.soil_moisture_coffee", "Soil moisture, coffee",
             {"value": 21, "unit_of_measurement": "%", "kind": "soil", "watered_by": "valve.zone_a_coffee"})])
        # the pump fills the header tank (gravity drip): it may run with the valves closed and stops when the tank is full
        _book.add(con, "water_links", {"from_uid": self.spot["Well pump"], "to_uid": self.spot["Header tank"],
                                       "carries": "water"}, DEVICE)
        _controls._put(con, "control_schedules", [
            {"uid": _uid("schedule", "pump"), "spot": self.spot["Well pump"], "at": "05:30", "minutes": 45, "every_days": 1,
             "skip_rain": True, "on": True},
            {"uid": _uid("schedule", "valve a"), "spot": self.spot["Valve A"], "at": "06:30", "minutes": None,
             "every_days": 2, "skip_rain": True, "on": True}])
        log = []
        for back in range(7, 0, -1):
            day = self.today - dt.timedelta(days=back)
            at = lambda h, m: (dt.datetime.combine(day, dt.time(h, m)) - dt.timedelta(hours=5, minutes=30)  # noqa: E731
                               ).strftime("%Y-%m-%dT%H:%M:%SZ")
            who = ("Ravi", "Lakshmi")[back % 2]
            runs = [("Valve A", 6, 0, 40), ("Well pump", 6, 2, 45), ("Valve C", 6, 45, 25)]
            if back % 3 == 0:
                runs.append(("Valve B", 7, 15, 30))
            for name, h, m, mins in runs:
                log.append({"at": at(h, m), "what": "on", "spot": self.spot[name], "name": name, "by": who, "ok": True,
                            "words": "for %d minutes" % mins})
                end = dt.datetime.combine(day, dt.time(h, m)) + dt.timedelta(minutes=mins)
                log.append({"at": (end - dt.timedelta(hours=5, minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ"), "what": "off",
                            "spot": self.spot[name], "name": name, "by": "Farm Stories (time up)", "ok": True, "words": ""})
            log.append({"at": at(19, 0), "what": "on", "spot": self.spot["Shed light"], "name": "Shed light", "by": who,
                        "ok": True, "words": ""})
            log.append({"at": at(21, 30), "what": "off", "spot": self.spot["Shed light"], "name": "Shed light", "by": who,
                        "ok": True, "words": ""})
        log.sort(key=lambda x: x["at"])
        con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('control_log', ?)", (json.dumps(log),))
        con.commit()

    # ---------------------------------------------------------------- solar: one off-grid inverter runs the well pump
    def solar(self) -> None:
        """45 days of 5-minute readings from a 3 kW off-grid inverter with a battery bank: the panels by the sun (less
        on cloudy days, held back once the battery is full), the house's small load, and the well pump each morning."""
        con, rng = self.con, self.rng
        _solar._table(con)
        con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('solar_inverters', ?)", (json.dumps({"DEMO0001": "Inverter 1"}),))
        rows, marks = [], []
        batt = 70.0
        for back in range(45, 0, -1):
            day = self.today - dt.timedelta(days=back)
            sky = rng.choice((1.0, 0.95, 0.9, 0.8, 0.6, 0.35))       # the day's sun, for the panels
            for i in range(288):
                t = dt.datetime.combine(day, dt.time()) + dt.timedelta(minutes=5 * i)
                h = t.hour + t.minute / 60
                sun = max(0.0, math.sin(math.pi * (h - 6.3) / 12.0)) * sky * rng.uniform(0.85, 1.0)
                pump = 6 + 2 / 60 <= h < 6 + 47 / 60
                load = 160 + (1500 if pump else 0) + (90 if 18.5 <= h < 22 else 0) + rng.uniform(-20, 20)
                can = 2900 * sun
                pv = min(can, load + (900 if batt < 98 else 0))
                batt = min(100.0, max(20.0, batt + (pv - load) / 1000 * 5 / 60 * 100 / 9.6))
                rows.append(("Inverter 1", t.isoformat(), "Battery" if pv < 50 else "Solar", "csv", round(250 * min(1, sun * 3) + 40, 1) if sun else 0.0,
                             round(pv, 1), round(48 + batt / 25, 2), round(batt), round(load, 1), round(load / 2300 * 100)))
            marks.append(("Inverter 1", dt.datetime.combine(day, dt.time(6, 2)).isoformat(),
                          dt.datetime.combine(day, dt.time(6, 47)).isoformat(), "Borewell runs"))
        con.executemany("INSERT OR IGNORE INTO solar_readings (inverter, at, mode, source, pv_v, pv_w, batt_v, batt_pct, out_w, "
                        "load_pct) VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
        con.executemany("INSERT OR IGNORE INTO solar_marks VALUES (?, ?, ?, ?)", marks)
        con.commit()

    # ---------------------------------------------------------------- certification goals
    def certs(self) -> None:
        """Organic by the farmers' group (PGS-India), certified after three years, and Bird Friendly coffee as the next goal."""
        con = self.con
        now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows = (("PGS-India Organic", "PGS-India Organic", "Whole farm", "Certified", "%d-07-01" % self.y0,
                 "%d-08-20" % (self.y0 + 3), "%d-08-19" % (self.today.year + 1), "Hillside farmers' PGS group (made up)",
                 "DEMO-PGS-0001", "Peer reviewed each year by the local group of farmers."),
                ("Bird Friendly", "Bird Friendly coffee", "Coffee block", "In Progress", None, None, None, None, None,
                 "Shade from silver oak and native trees over the coffee; the sound recorder's birds help show it."))
        for r in rows:
            uid = _uid("cert", r[1])
            con.execute("INSERT INTO certifications (standard, name, scope, status, applied_on, certified_on, expires_on, "
                        "body, number, notes, uid, created_at, updated_at, device_uid) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        r + (uid, now, now, DEVICE))
            if r[3] == "Certified":
                con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)",
                            ("cert:" + uid, json.dumps({"organic_since": "%d-06-01" % self.y0})))
        con.commit()

    # ---------------------------------------------------------------- the rest of the farm's settings
    def settings(self) -> None:
        con = self.con
        _set_farm_numbers(con, {"acres": 12.7, "sprays": 4, "handDays": 12, "wage": 600, "survey": 40000,
                                "sapling": 150, "upkeep": 60, "skip": 2})
        con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('demo', ?)",
                    (json.dumps({"made_on": self.today.isoformat(), "note": NOTE, "version": VERSION}),))
        _boards.save_about(con, {"title": "About Sunbird Hollow", "text": ABOUT})


def made_on(path: str) -> Optional[dt.date]:
    """The day a demo farm file was made, or None if the file is not a demo farm."""
    try:
        con = sqlite3.connect(_places.sqlite_uri(path), uri=True)   # any path, on Windows too
        try:
            r = con.execute("SELECT value FROM farm_meta WHERE key='demo'").fetchone()
        finally:
            con.close()
        if not r:
            return None
        d = json.loads(r[0])
        made = dt.date.fromisoformat(d["made_on"])
        return made if d.get("version", 1) >= VERSION else made - dt.timedelta(days=100000)   # older: due again
    except (sqlite3.Error, ValueError, KeyError, TypeError):
        return None


def build(path: str, today: Optional[dt.date] = None, seed: int = 2026) -> Dict[str, Any]:
    """Write the demo farm to `path` (replacing a file there). Returns a few counts."""
    today = today or dt.date.today()
    path = os.path.abspath(path)
    tmp = path + ".building"
    for p in (tmp, tmp + "-wal", tmp + "-shm"):
        if os.path.exists(p):
            os.remove(p)
    con = sqlite3.connect(tmp)
    con.execute("PRAGMA synchronous=OFF")
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _schema.create_farm_file(con, FARM_NAME, DEVICE, now)
    _schema.upgrade(con)
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('timezone', 'Asia/Kolkata')")   # a farm in India
    f = _Farm(con, today, seed)
    f.settings()
    f.map()
    f.switches()
    f.all_plants()
    f.deaths()
    f.weather()
    f.birds()
    f.seen()
    f.pictures()
    people = f.people()
    f.work(people)
    f.harvests()
    f.money()
    f.registers()
    f.todos()
    f.plan()
    f.certs()
    f.solar()
    f.diary()
    f.boards()
    events = f.moments()
    con.commit()
    con.close()
    s = FarmSync(tmp)
    try:
        for i in range(0, len(events), 200):
            s.merge_events({"device_uid": "demo-phone", "events": events[i:i + 200]})
    finally:
        s.close()
    con = sqlite3.connect(tmp)
    con.execute("PRAGMA synchronous=OFF")
    _daybook.fill(con, f.yday.isoformat())
    out = {k: con.execute(q).fetchone()[0] for k, q in (
        ("plants", "SELECT count(*) FROM plantings WHERE deleted_at IS NULL"),
        ("events", "SELECT count(*) FROM events WHERE deleted_at IS NULL"),
        ("work_days", "SELECT count(*) FROM work_days WHERE deleted_at IS NULL"),
        ("harvest_lots", "SELECT count(*) FROM harvest_lots WHERE deleted_at IS NULL"),
        ("bills", "SELECT count(*) FROM expenses WHERE deleted_at IS NULL"),
        ("journal", "SELECT count(*) FROM journal WHERE deleted_at IS NULL"))}
    con.commit()
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    con.execute("VACUUM")
    con.close()
    for p in (tmp + "-wal", tmp + "-shm"):
        if os.path.exists(p):
            os.remove(p)
    os.replace(tmp, path)
    out["satellite"] = _satellite(path)
    out["path"] = path
    return out


SATELLITE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_satellite")


def _satellite(path: str) -> int:
    """The land over time: Sentinel-2 pictures of the demo's spot, fetched once and shipped with Farm Stories, put in the
    demo farm's media folder (satellite/) so they show without going online. The weekly look adds newer ones when online.
    Returns how many pictures."""
    if not os.path.isfile(os.path.join(SATELLITE, "index.json")):
        return 0
    import shutil
    dest = os.path.join(os.path.splitext(path)[0] + ".media", "satellite")
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    shutil.copytree(SATELLITE, dest)
    return sum(1 for n in os.listdir(dest) if n.endswith(".png"))
