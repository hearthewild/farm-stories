"""Does the farm answer what the app's first pages ask for, all at once, as the app asks?

Runs the engine on a COPY of a farm file (a temporary folder, port 18787, this computer only), asks for what Home and
My farm ask for, six at a time as the app does, and prints how long each answer took. If anything is still unanswered
after 60 seconds it prints where every thread of the engine is waiting, then stops with an error. The farm file given
is never changed.

Written after a Windows laptop froze on My farm (10 Dec 2026); the
Windows workflow runs it on a fresh demo farm:
  python -m farmstories demo demo.gpkg
  python -X utf8 scripts/farm_freeze_check.py demo.gpkg          (from the engine folder, or with the bundled Python)
"""
import datetime as dt
import faulthandler
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

WAIT = 60
PORT = 18787
CODE = "check-0000-0000"

ENGINE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine")
if os.path.isdir(os.path.join(ENGINE, "farmstories")) and ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)   # from the source folder; the bundled Python finds its own copy


def main() -> int:
    if len(sys.argv) != 2 or not os.path.isfile(sys.argv[1]):
        sys.exit(__doc__)
    tmp = tempfile.mkdtemp(prefix="farm-check-")
    farm = os.path.join(tmp, "farm.gpkg")
    shutil.copy2(sys.argv[1], farm)
    from farmstories.sync import make_server
    print("Python %s on %s | copy of the farm in %s" % (sys.version.split()[0], sys.platform, tmp), flush=True)
    srv = make_server(farm, CODE, "127.0.0.1", PORT)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    today = dt.date.today()
    ago = lambda days: (today - dt.timedelta(days=days)).isoformat()   # noqa: E731
    t = today.isoformat()
    # what Home asked for when it opened on the laptop (from its log), then what My farm asks for
    paths = [
        "/farm/all.json", "/farm/score", "/farm/numbers", "/money", "/farm/period?from=%s-01-01&to=%s" % (today.year, t),
        "/farm/period?from=%s&to=%s" % (ago(29), t), "/farm/costs", "/journal", "/farm/weather", "/farm/satellite",
        "/map/kinds", "/map/drone", "/tasks?from=&to=&list=&done=0", "/farm/nature", "/map/contours",
        "/farm/biodiversity?from=%s&to=%s" % (ago(1), t), "/farm/web", "/farm/helpers?from=%s&to=%s" % (ago(29), t),
    ]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # straight to this computer

    def ask(p):
        t0 = time.time()
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, p), headers={"X-Farm-Code": CODE})
        try:
            with opener.open(req, timeout=WAIT - 5) as r:
                r.read()
                return p, str(r.status), time.time() - t0
        except Exception as ex:  # noqa: BLE001 - reported, not raised
            return p, "FAILED: %r" % ex, time.time() - t0

    # still stuck after WAIT seconds: print every thread's stack (where each one waits) and stop with an error
    faulthandler.dump_traceback_later(WAIT, exit=True, file=sys.stdout)
    bad = []
    with ThreadPoolExecutor(6) as pool:
        for f in as_completed([pool.submit(ask, p) for p in paths]):
            p, st, s = f.result()
            print("%6.2f s  %s  %s" % (s, st, p), flush=True)
            if st != "200" or s > 10:
                bad.append(p)
    faulthandler.cancel_dump_traceback_later()
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(tmp, ignore_errors=True)
    print("\nRESULT:", "every request answered" if not bad else "slow or failed: " + ", ".join(bad), flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
