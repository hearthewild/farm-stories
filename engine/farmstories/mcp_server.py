"""`farmstories mcp`: the Farm Stories connector for Claude Desktop, a local MCP server on stdio (docs/AI.md).

The farmer adds it to their own Claude Desktop (Settings › AI › Use Claude Desktop instead shows the lines to paste),
and talks with Claude about the farm through their own Claude account. Farm Stories never uses anyone's Claude
subscription or sign-in: Claude Desktop does the talking and calls these tools.

Where it reads the farm, the first of:
  --farm FILE           the farm file itself, opened read-only (propose_plan then refuses: open Farm Stories)
  --url URL             a farm engine at URL, its pairing code in FARMSTORIES_CODE
  (neither)             the farm open in Farm Stories on this computer: `farmstories serve` notes its address and
                        pairing code in the farmer's private settings folder while it runs (connector.engine_file)

What the tools can see and do is connector.py: the layout in metres, what grows by layer, the usual weather, open tasks
and short excerpts of recent journal notes; never map coordinates, the farm's name, land records or threatened plants.
The one change it can make is a draft plan in Plan my farm, which the farmer accepts line by line in the app.
"""
from __future__ import annotations

import json
import pathlib
import sqlite3
import urllib.error
import urllib.request
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from . import connector as _connector
from . import journal as _journal
from . import planner as _planner

NOT_OPEN = ("Farm Stories isn't open on this computer. Open it (with the farm you want to talk about), then ask "
            "again.")


class FarmError(Exception):
    """Plain words for Claude to pass on to the farmer."""


# ------------------------------------------------------------------ where the farm is
class EngineFarm:
    """The farm engine on this computer (or at a given address), over HTTP with the farm's pairing code."""

    def __init__(self, url: str = "", code: str = "", home: Optional[str] = None):
        self.url, self.code, self.home = url.rstrip("/"), code, home

    def _where(self) -> Dict[str, str]:
        if self.url:
            return {"url": self.url, "code": self.code}
        e = _connector.engine(self.home)       # read at each call: the farm may have been opened again since
        if not e:
            raise FarmError(NOT_OPEN)
        return e

    def _call(self, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        e = self._where()
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(e["url"] + path, data=data, method=method,
                                     headers={"X-Farm-Code": e["code"], "Content-Type": "application/json",
                                              "User-Agent": "farmstories-mcp"})
        # never through a proxy: the farm is on this computer
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as ex:
            try:
                words = json.loads(ex.read()).get("error") or ""
            except ValueError:
                words = ""
            if ex.code == 401:
                raise FarmError("The farm didn't accept the connector's pairing code. Close and open Farm Stories "
                                "again, then ask again.") from ex
            raise FarmError(words or "The farm answered with a problem (%d)." % ex.code) from ex
        except OSError as ex:
            raise FarmError(NOT_OPEN) from ex

    def read(self, part: str, **kw: Any) -> Dict[str, Any]:
        q = "?days=%d" % int(kw["days"]) if "days" in kw else ""
        return self._call("GET", "/claude/%s%s" % (part, q))

    def propose(self, **body: Any) -> Dict[str, Any]:
        return self._call("POST", "/claude/plan", body)


class FileFarm:
    """A farm file read directly, read-only: nothing is ever written to it."""

    def __init__(self, path: str):
        self.path = str(pathlib.Path(path).expanduser().resolve())
        if not pathlib.Path(self.path).is_file():
            raise FarmError("No farm file at %s." % self.path)

    def _con(self) -> sqlite3.Connection:
        return sqlite3.connect(pathlib.Path(self.path).as_uri() + "?mode=ro", uri=True, timeout=10)

    def read(self, part: str, **kw: Any) -> Dict[str, Any]:
        con = self._con()
        try:
            return _connector.read(con, part, **kw)
        except _journal.ReaderUnavailable as ex:
            raise FarmError(str(ex)) from ex
        finally:
            con.close()

    def propose(self, **body: Any) -> Dict[str, Any]:
        raise FarmError("The connector is reading the farm file only, so it can't save a plan. Show the plan here "
                        "instead, or set the connector up from Settings › AI in Farm Stories to save plans as drafts.")


# ------------------------------------------------------------------ a plan's parts, as planner.SCHEMA
class Point(BaseModel):
    x: float = Field(description="metres east of the farm's south-west corner")
    y: float = Field(description="metres north of the farm's south-west corner")


class Note(BaseModel):
    title: str = Field(description="1 to 4 words: Worries, Soil, Water, Wind and sectors...")
    text: str = Field(description="1 to 4 short sentences")


class YearStep(BaseModel):
    when: str = Field(description="Year 1, Year 2, Years 4-6...")
    steps: List[str] = Field(description="2 to 6 steps, one short action each")


class MonthStep(BaseModel):
    month: int = Field(ge=1, le=12, description="1 = January")
    steps: List[str] = Field(description="1 to 4 short steps for this farm in that month")


class Avoid(BaseModel):
    plant: str
    why: str


class PlanLine(BaseModel):
    what: str = Field(description="common name with the scientific name in brackets, e.g. Jackfruit (Artocarpus "
                                  "heterophyllus)")
    count: int = Field(ge=1, le=500)
    layer: Literal["canopy", "sub-canopy", "shrub", "herb", "ground cover", "root", "climber"]
    area: str = Field(description="the area's name exactly as farm_layout gives it")
    points: List[Point] = Field(description="where each plant goes, in metres, inside the farm and not on top of an "
                                            "existing plant (keep the spacing a grown plant needs)")
    spacing_m: float
    season: Literal["now", "before the monsoon", "with the first rains", "after the monsoon", "winter", "summer",
                    "next year"]
    why: str
    goal: str = Field(description="which of the farmer's goals it serves")
    guild: str = Field(description="the plants it helps and that help it")


# ------------------------------------------------------------------ the server
INSTRUCTIONS = """Farm Stories is the farmer's own farm records app. These tools show their farm: the layout in metres
from one corner (never map positions), what grows by layer, the usual weather, open tasks and recent journal notes.
Start with farm_layout. Speak plainly, in short sentences; prefer native plants and what already does well here.
propose_plan saves a plan as a draft in the app's Plan my farm: it plants nothing and adds no tasks. The farmer reads
it there and accepts the lines they want. Only call it when the farmer asks to save a plan."""


PROPOSE = """Save a planting plan as a DRAFT in Farm Stories › Plan my farm, for the farmer to read and accept line by
line in the app. It plants nothing and adds no tasks: only the farmer's own buttons in the app do that.
overview: two or three sentences. items: 1 to 40 lines, one kind of plant each, with points in metres from
farm_layout. notes: 3 to 8 short notes. years: the succession. months: all 12 months of the coming year.
avoid: plants never to plant here. goals: any of %s. name: a short name for the plan. note: what the farmer
asked for, in their words. Only call this when the farmer asks to save the plan."""


def build(farm: Any):
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import ToolAnnotations

    srv = MCPServer("Farm Stories", instructions=INSTRUCTIONS)
    ro = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

    def get(part: str, **kw: Any) -> Dict[str, Any]:
        try:
            return farm.read(part, **kw)
        except FarmError as ex:
            raise ToolError(str(ex)) from ex

    @srv.tool(annotations=ro)
    def farm_layout() -> Dict[str, Any]:
        """The farm as a plan in metres from its south-west corner (x east, y north): its size, each area with its
        size, middle and outline, every plant's kind and place, what grows, the usual weather and each area's soil
        with the crops that fit it. Never the farm's map position, its name, land records or threatened plants."""
        return get("layout")

    @srv.tool(annotations=ro)
    def what_grows() -> Dict[str, Any]:
        """What grows on the farm, layer by layer (canopy, sub-canopy, shrub, herb, ground cover, root, climber):
        each kind with how many are growing and how many are planned."""
        return get("growing")

    @srv.tool(annotations=ro)
    def usual_weather() -> Dict[str, Any]:
        """The farm's usual weather in numbers: rain and mean temperature by month, rain in a normal year, and from
        its own records when the rains usually begin, when the farmer usually plants and how long the growing
        season runs."""
        return get("weather")

    @srv.tool(annotations=ro)
    def open_tasks() -> Dict[str, Any]:
        """The farmer's open tasks in the app's Planner, soonest first: title, due day, priority, list, a line of
        notes and steps done; with counts of overdue, today, this week and someday."""
        return get("tasks")

    @srv.tool(annotations=ro)
    def recent_journal(days: int = 60) -> Dict[str, Any]:
        """Short excerpts of the notes the farmer wrote in the journal over the last `days` days (1 to 365),
        newest first: the day and the note's first lines."""
        return get("journal", days=max(1, min(int(days), 365)))

    @srv.tool(description=PROPOSE % ", ".join(_planner.GOALS),
              annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False,
                                          openWorldHint=False))
    def propose_plan(overview: str, items: List[PlanLine], notes: Optional[List[Note]] = None,
                     years: Optional[List[YearStep]] = None, months: Optional[List[MonthStep]] = None,
                     avoid: Optional[List[Avoid]] = None, goals: Optional[List[str]] = None,
                     name: str = "", note: str = "") -> Dict[str, Any]:
        plan = {"overview": overview, "items": [i.model_dump() for i in items],
                "notes": [n.model_dump() for n in notes or []], "years": [y.model_dump() for y in years or []],
                "months": [m.model_dump() for m in months or []], "avoid": [a.model_dump() for a in avoid or []]}
        try:
            return farm.propose(plan=plan, goals=list(goals or []), note=note, name=name)
        except FarmError as ex:
            raise ToolError(str(ex)) from ex

    return srv


def farm_from(farm_file: str = "", url: str = "", code: str = "") -> Any:
    if farm_file:
        return FileFarm(farm_file)
    return EngineFarm(url, code)


def main(farm_file: str = "", url: str = "", code: str = "") -> int:
    try:
        import mcp  # noqa: F401
    except ImportError:
        import sys
        print("The MCP library is not installed (pip install mcp).", file=sys.stderr)
        return 1
    build(farm_from(farm_file, url, code)).run("stdio")
    return 0
