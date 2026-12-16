"""Command line: python -m farmstories <command> ...

  import  SOURCE.gpkg FARM.gpkg [--name NAME] [--photos DIR]
  export  FARM.gpkg OUT_DIR [--include-sensitive]
  report  FARM.gpkg
  serve   FARM.gpkg [--port 8787] [--new-code]   phone sync on the farm Wi-Fi
          [--host 127.0.0.1 --remote]            on a server behind a private network (docs/SELF-HOSTING.md)
  mcp     [--farm FARM.gpkg | --url URL]            the Claude Desktop connector, on stdio (docs/AI.md): the farm
          open in Farm Stories on this computer, or a farm file read-only, or an engine at URL (its pairing code in
          FARMSTORIES_CODE)
  demo    OUT.gpkg [--force | --refresh DAYS] [--today YYYY-MM-DD]
          write the made-up demo farm (nothing in it is real); --refresh makes a demo farm already there again once
          it is DAYS old, so its records reach yesterday (a file that is not a demo farm is never replaced)
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys

from .export import export_geojson
from .importers.qgis_gpkg import import_gpkg
from .sync import make_server, new_code


def _sync_code(farm: str, rotate: bool) -> str:
    con = sqlite3.connect(farm)
    try:
        row = con.execute("SELECT value FROM farm_meta WHERE key='sync_code'").fetchone()
        if row and not rotate:
            return row[0]
        code = new_code()
        con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('sync_code', ?)", (code,))
        con.commit()
        return code
    finally:
        con.close()


def _lan_addresses() -> list:
    import socket
    addrs = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # no packet is sent; picks the LAN interface
        addrs.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    name = _local_name()
    return ([name] if name else []) + (sorted(addrs) or ([] if name else ["127.0.0.1"]))


def _local_name() -> str:
    """The computer's own name on the farm Wi-Fi (name.local), which stays the same when the router hands out a new
    number. Phones find it by Bonjour/mDNS: iPhones and Macs always, Windows 10+ and most Android phones too."""
    import re
    import socket
    import subprocess
    name = ""
    if sys.platform == "darwin":   # the Bonjour name in Sharing settings, not the one the router gave
        try:
            name = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True,
                                  timeout=3).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            name = ""
    name = name or socket.gethostname().split(".")[0]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,62}", name or "") or name.lower() == "localhost":
        return ""
    return name + ".local"


def _note_for_claude_desktop(port: int, code: str) -> None:
    """The Claude Desktop connector (`farmstories mcp`) finds the farm open on this computer from this note, kept in
    the farmer's private settings folder while the farm runs (connector.py)."""
    try:
        from .connector import note_engine
        note_engine(port, code)
    except OSError as ex:  # the farm runs on without it; only the connector can't find it
        print("Note for Claude Desktop not written: %s" % ex)


def _forget_for_claude_desktop() -> None:
    try:
        from .connector import forget_engine
        forget_engine()
    except OSError:
        pass


def _print_report(rep: dict) -> None:
    p = rep.get("plants")
    print("Import report")
    print("-------------")
    if p:
        print("Plants: %(rows)d rows -> %(kept)d plants (%(duplicates_merged)d duplicates merged)" % p)
        print("  linked to a grove: %(linked_to_grove)d, to a plot only: %(linked_to_plot_only)d, "
              "not linked: %(not_linked)d" % p)
        print("  support-tree links: %(support_links)d, mother-plant links: %(mother_links)d" % p)
    if "media_copied" in rep or "media_missing" in rep:
        print("Photos: %d copied, %d missing, %d duplicates skipped" % (
            rep.get("media_copied", 0), rep.get("media_missing", 0), rep.get("duplicate_photos_skipped", 0)))
    for f in rep.get("fixes", []):
        print("Fixed: " + f)
    for w in rep.get("warnings", []):
        print("Note:  " + w)


def _stop_when_stdin_closes(srv) -> None:
    """The desktop app keeps a pipe open to the farm's input and closes it to stop the farm. Windows has no SIGTERM
    to send, and a pipe also closes when the app itself crashes or is killed, so the farm never runs on alone holding
    the port and the farm file. The stop is the same clean one as Ctrl+C: the log is folded back into the farm file."""
    import threading

    def watch() -> None:
        try:
            while sys.stdin.buffer.read(4096):
                pass
        except (AttributeError, OSError, ValueError):  # no input at all (pythonw), or it went away
            pass
        srv.shutdown()

    threading.Thread(target=watch, name="stop-when-stdin-closes", daemon=True).start()


def _farmos(args) -> int:
    import getpass
    from .importers.farmos import import_farmos
    from .importers.farmos_api import Client, FarmOSError
    from .importers.farmos_job import bring_in, download_dir, is_copy
    from .schema import upgrade
    if not os.path.isfile(args.farm):
        print("No farm file at %s. Make one first in the app, or: python -m farmstories new FILE --name NAME"
              % args.farm, file=sys.stderr)
        return 1
    if is_copy(args.farm):
        print("This is this computer's copy of a farm kept on a server: the next refresh would replace anything added "
              "here. Use Settings > Bring in from farmOS in the app (the server does it), or run this on the server "
              "with its farm file.", file=sys.stderr)
        return 1

    def write(fn):
        con = sqlite3.connect(args.farm, timeout=30)
        try:
            upgrade(con)
            return fn(con)
        finally:
            con.close()
    try:
        if args.bundle:
            write(lambda con: None)                       # bring the farm file up to date first
            rep = import_farmos(args.farm, args.bundle)
        else:
            if not args.url:
                print("Say where your farmOS is: --url https://myfarm.farmos.net", file=sys.stderr)
                return 1
            user = ""
            if os.environ.get("FARMOS_TOKEN"):
                c = Client(args.url, os.environ["FARMOS_TOKEN"])
            else:
                user = args.user or input("farmOS username: ").strip()
                pw = os.environ.get("FARMOS_PASSWORD") or getpass.getpass("farmOS password (not shown, not saved): ")
                c = Client.sign_in(args.url, user, pw)
            print("Reading %s ..." % c.url)
            rep = bring_in(args.farm, os.path.splitext(args.farm)[0] + ".media", c, user, write,
                           say=lambda said: print("  " + said), keep=bool(args.keep),
                           out=args.keep or download_dir(args.farm))
    except FarmOSError as e:
        print(str(e), file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Nothing was added; what was already fetched is kept for next time.", file=sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001 - a plain sentence, not a traceback
        print("The import stopped unexpectedly (%s: %s). Run it again: nothing is added twice. If it happens again, "
              "please report it." % (type(e).__name__, e), file=sys.stderr)
        return 1
    from .importers.farmos import summary
    sm = summary(rep)
    print("Brought in from farmOS:")
    for n, label in sm["lines"]:
        print("  %5d  %s" % (n, label))
    for d in sm["date_differs"]:
        print("  %s: planted %s on your map, %s in farmOS (the map's date was kept)" % (d["plant"], d["map"], d["farmos"]))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="farmstories")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("import")
    a.add_argument("source")
    a.add_argument("farm")
    a.add_argument("--name", default="My farm")
    a.add_argument("--photos", help="folder the photo paths are relative to (default: next to SOURCE)")
    e = sub.add_parser("export")
    e.add_argument("farm")
    e.add_argument("out_dir")
    e.add_argument("--include-sensitive", action="store_true")
    r = sub.add_parser("report")
    r.add_argument("farm")
    sv = sub.add_parser("serve")
    sv.add_argument("farm", nargs="?")
    sv.add_argument("--copy", metavar="DIR", help="the farm's home is a server (--server URL, its pairing code in "
                    "FARMSTORIES_SERVER_CODE): keep this computer's copy in DIR and answer the desktop app on "
                    "127.0.0.1 (docs/SELF-HOSTING.md)")
    sv.add_argument("--server", metavar="URL")
    sv.add_argument("--seed", action="append", default=[], metavar="FARM",
                    help="a farm file already on this computer whose pieces, photos and papers save fetching")
    sv.add_argument("--host", default="0.0.0.0")
    sv.add_argument("--port", type=int, default=8787)
    sv.add_argument("--new-code", action="store_true", help="make a new pairing code (phones must pair again)")
    sv.add_argument("--remote", action="store_true",
                    help="serving from a server behind a private network (docs/SELF-HOSTING.md): nothing counts as "
                         "this computer, and the jobs that need the farm's own network wait for the computer")
    cc = sub.add_parser("computer-code", help="print the farm's computer code (a computer types it to use the farm "
                        "on this server)")
    cc.add_argument("farm")
    nw = sub.add_parser("new", help="start a new, empty farm file")
    nw.add_argument("out")
    nw.add_argument("--name", required=True)
    nw.add_argument("--timezone", default="", help="the farm's time zone (default: this computer's)")
    sub.add_parser("phone-schema", help="write the phone app's empty-farm SQL (mobile/src/farm/schema.gen.ts)")
    fo = sub.add_parser("farmos", help="bring a farmOS 3 farm's history into a farm file (docs/INSTALL.md#farmos)")
    fo.add_argument("farm", help="the farm file (close Farm Stories first)")
    fo.add_argument("--url", help="your farmOS address, e.g. https://myfarm.farmos.net")
    fo.add_argument("--user", help="your farmOS username (the password is asked for, or FARMOS_PASSWORD)")
    fo.add_argument("--bundle", metavar="DIR", help="instead: a bundle farmos_dump made from the farmOS database")
    fo.add_argument("--keep", metavar="DIR", help="keep what was read from farmOS in DIR (default: a temporary folder)")
    dm = sub.add_parser("demo")
    dm.add_argument("out")
    dm.add_argument("--force", action="store_true", help="replace a file already there")
    dm.add_argument("--refresh", type=int, metavar="DAYS",
                    help="a demo farm already there is made again once it is this many days old; else it is kept")
    dm.add_argument("--today", help="build it as if today were this day (YYYY-MM-DD)")
    mc = sub.add_parser("mcp", help="the Claude Desktop connector: a local MCP server on stdio (docs/AI.md)")
    mc.add_argument("--farm", default="", help="read this farm file directly, read-only (no plans saved)")
    mc.add_argument("--url", default="", help="a farm engine's address (its pairing code in FARMSTORIES_CODE)")
    args = ap.parse_args(argv)
    if args.cmd == "mcp":
        from .mcp_server import main as mcp_main
        return mcp_main(args.farm, args.url, os.environ.get("FARMSTORIES_CODE", ""))
    if args.cmd == "computer-code":
        from .homecopy import computer_code
        print(computer_code(args.farm))
        return 0
    if args.cmd == "new":
        from .newfarm import new_farm
        print(json.dumps(new_farm(args.out, args.name, args.timezone)))
        return 0
    if args.cmd == "phone-schema":
        from .phonefarm import schema_ts
        out = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                           "mobile", "src", "farm", "schema.gen.ts")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            f.write(schema_ts())
        print(out)
        return 0
    if args.cmd == "farmos":
        return _farmos(args)
    if args.cmd == "demo":
        import datetime as _dt
        from .demo import build, made_on
        today = _dt.date.fromisoformat(args.today) if args.today else _dt.date.today()
        if os.path.exists(args.out) and not args.force:
            made = made_on(args.out)
            if args.refresh is None or made is None:
                print("%s is already there%s: add --force to replace it" % (
                    args.out, "" if args.refresh is None else " and is not a demo farm"), file=sys.stderr)
                return 1
            if (today - made).days < args.refresh:
                print(json.dumps({"kept": os.path.abspath(args.out), "made_on": made.isoformat()}))
                return 0
        print(json.dumps(build(args.out, today)))
    elif args.cmd == "import":
        rep = import_gpkg(args.source, args.farm, args.name, photo_root=args.photos)
        _print_report(rep)
    elif args.cmd == "export":
        print(json.dumps(export_geojson(args.farm, args.out_dir, args.include_sensitive)))
    elif args.cmd == "report":
        con = sqlite3.connect(args.farm)
        row = con.execute("SELECT report_json FROM import_runs ORDER BY fid DESC LIMIT 1").fetchone()
        _print_report(json.loads(row[0]) if row else {})
    elif args.cmd == "serve" and args.copy:
        from .homecopy import serve_copy
        server_code = os.environ.get("FARMSTORIES_SERVER_CODE", "")
        if not args.server or not server_code:
            print("--copy needs --server URL and the server's pairing code in FARMSTORIES_SERVER_CODE", file=sys.stderr)
            return 2
        code = new_code()
        srv = serve_copy(args.copy, args.server, server_code, code, "127.0.0.1", args.port, args.seed)
        _note_for_claude_desktop(args.port, code)
        print("Farm Stories is using the farm on %s, with this computer's copy in %s." % (args.server, args.copy))
        print("Pairing code: %s" % code)
        sys.stdout.flush()
        import signal
        def _stop_copy(*_):
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM, _stop_copy)
        if hasattr(signal, "SIGBREAK"):
            signal.signal(signal.SIGBREAK, _stop_copy)
        if os.environ.get("FARMSTORIES_STOP_ON_EOF") == "1":
            _stop_when_stdin_closes(srv)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            _forget_for_claude_desktop()
            srv.server_close()
            srv.front.stopping.set()
            srv.front.stop_inner()
    elif args.cmd == "serve":
        if not args.farm:
            print("serve needs a farm file (or --copy DIR --server URL)", file=sys.stderr)
            return 2
        # scripts/farm-server.sh hand renames the farm to <farm>.on-server while a server holds it. Serving here
        # then would start an empty farm beside the real one, and work done in it would split from the server's.
        if os.path.exists(args.farm + ".on-server"):
            print("The farm is on the server, so it is not opened here. Bring it home first: "
                  "scripts/farm-server.sh back. (%s.on-server is the copy from before it left.)" % args.farm,
                  file=sys.stderr)
            return 3
        code = _sync_code(args.farm, args.new_code)
        from .counts import use_farm_clock
        con = sqlite3.connect(args.farm)
        try:
            use_farm_clock(con)
        finally:
            con.close()
        srv = make_server(args.farm, code, args.host, args.port, remote=args.remote)
        if not args.remote:
            _note_for_claude_desktop(args.port, code)
        if args.remote:  # a server's output goes to its logs: never the pairing code there
            print("Farm Stories is serving %s:%d for a private network (remote: no vault, no undo list, "
                  "no weather-station, satellite, backup or email jobs). Phones use the farm's usual pairing code."
                  % (args.host, args.port))
        elif args.host in ("127.0.0.1", "localhost", "::1"):
            print("Farm Stories is running for this computer only: phones can't reach it until it is opened to the "
                  "network again (Settings › Your farm).")
            print("  Pairing code:   %s" % code)   # the desktop app reads it to talk to the farm
        else:
            print("Farm Stories sync is running. On the phone, open Sync and enter:")
            for a in _lan_addresses():
                print("  Computer address: http://%s:%d" % (a, args.port))
            print("  Pairing code:   %s" % code)
            print("Keep this window open while the phone syncs. Press Ctrl+C to stop.")
        sys.stdout.flush()
        import signal
        def _stop(*_):  # the desktop app stops the farm with SIGTERM: close cleanly, as Ctrl+C does
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM, _stop)
        if hasattr(signal, "SIGBREAK"):  # Windows: Ctrl+Break, or the Command Prompt window being closed
            signal.signal(signal.SIGBREAK, _stop)
        if os.environ.get("FARMSTORIES_STOP_ON_EOF") == "1":
            _stop_when_stdin_closes(srv)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            _forget_for_claude_desktop()
            srv.server_close()
            srv.farm_sync.close()  # the write-ahead log folded back into the farm file
    return 0


if __name__ == "__main__":
    sys.exit(main())
