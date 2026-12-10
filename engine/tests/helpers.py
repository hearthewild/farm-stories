"""Shared by the engine's tests that start the farm's own server (sync.make_server).

Tests never reach the internet: they run on every push and pull request (.github/workflows/tests.yml). The farm's
server starts background jobs (JOBS), and several of them go out on their own: the weekly look at the organic standards
(watch_mail) downloads PDFs from government sites, watch_inat asks iNaturalist, watch_birds Hear The Wild,
watch_satellite fetches pictures. serve() starts the server with none of them.
"""
import contextlib
import socket
import threading
from unittest import mock

from farmstories import homecopy
from farmstories.sync import FarmSync, make_server

CODE = "1234-5678-9012"
JOBS = ("watch_station", "watch_mail", "watch_backup", "watch_satellite", "watch_birds", "watch_daybook", "watch_inat")
# A dead proxy for an engine started as a program of its own (subprocess): what it fetches fails at once, as offline;
# this computer's own addresses are still reached directly.
LOCAL = ("localhost", "127.0.0.1", "::1")
_DEAD = "http://127.0.0.1:9"
OFFLINE_ENV = {"HTTP_PROXY": _DEAD, "HTTPS_PROXY": _DEAD, "http_proxy": _DEAD, "https_proxy": _DEAD,
               "NO_PROXY": ",".join(LOCAL), "no_proxy": ",".join(LOCAL)}


@contextlib.contextmanager
def no_jobs(also=()):
    """While inside, make_server starts none of its background jobs: JOBS, the old server's step-down (which goes to
    FARMSTORIES_SERVER_URL, perhaps a real farm's server) and the FarmSync methods named in `also`."""
    with contextlib.ExitStack() as stack:
        for n in JOBS + tuple(also):
            stack.enter_context(mock.patch.object(FarmSync, n))
        stack.enter_context(mock.patch.object(homecopy, "watch_old_server"))
        yield


def serve(farm, code=CODE, test=None, **kw):
    """The farm's server (make_server; remote=, copy= passed on) on a free port of 127.0.0.1, answering in a thread of
    its own, with no background jobs. Given a test, it is shut down and closed when that test ends."""
    with no_jobs():
        srv = make_server(farm, code, "127.0.0.1", 0, **kw)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if test is not None:
        test.addCleanup(srv.server_close)
        test.addCleanup(srv.shutdown)
    return srv


@contextlib.contextmanager
def offline():
    """While inside, no name but this computer's own resolves: whatever tries the internet fails at once, as it does
    offline. For the few tests that need the real background jobs (they stop with the farm)."""
    real = socket.getaddrinfo

    def local_only(host, *a, **k):
        name = host.decode() if isinstance(host, bytes) else host
        if name is not None and name not in LOCAL:
            raise socket.gaierror(socket.EAI_NONAME, "tests never reach the internet (%s)" % name)
        return real(host, *a, **k)

    with mock.patch.object(socket, "getaddrinfo", local_only):
        yield
