"""Serve the web interface on loopback only. An SSH tunnel is the way in.

NiceGUI takes long to load on a Pi Zero, so nothing imports it until the web
interface is enabled.
"""

import logging
import socket
from threading import Thread
from time import monotonic, sleep
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from .errors import AppError

if TYPE_CHECKING:
    from .controller import Controller

log = logging.getLogger(__name__)

START_TIMEOUT = 120
STOP_TIMEOUT = 10
LOCAL_HOSTS = frozenset(("localhost", "127.0.0.1", "::1"))


def is_local(host: str, origin: str | None) -> bool:
    """Whether a browser request came from our own page.

    The browser also runs other sites, which can send requests to localhost or
    point their own name at it. Their Host or Origin header gives them away.
    """
    try:
        if urlsplit(f"//{host}").hostname not in LOCAL_HOSTS:
            return False
        return origin is None or urlsplit(origin).netloc == host
    except ValueError:
        return False


class LocalOnly:
    """ASGI middleware that refuses requests made by other sites."""

    def __init__(self, app):
        self._app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            headers = {name: value.decode("latin-1") for name, value in scope["headers"]}
            if not is_local(headers.get(b"host", ""), headers.get(b"origin")):
                if scope["type"] == "websocket":
                    await receive()
                    await send({"type": "websocket.close", "code": 1008})
                    return
                await send({"type": "http.response.start", "status": 403,
                            "headers": [(b"content-type", b"text/plain")]})
                await send({"type": "http.response.body", "body": b"Open this page through localhost"})
                return
        await self._app(scope, receive, send)


class WebInterface:
    def __init__(self, port: int):
        self._port = port
        self._server = None
        self._thread: Thread | None = None

    def start(self, controller: "Controller") -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        # Claim the port first: it fails at once, before the slow import.
        listener = socket.socket()
        try:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("127.0.0.1", self._port))
        except OSError as error:
            listener.close()
            raise AppError(f"Port {self._port} is already in use") from error
        try:
            import uvicorn

            from .web_pages import create_app
            app = LocalOnly(create_app(controller))
        except ImportError as error:
            listener.close()
            log.error("Cannot load the web interface: %s", error)
            raise AppError("The web packages are not installed") from error
        except BaseException:
            listener.close()
            raise

        server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False,
                                               timeout_graceful_shutdown=2))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, name="web", daemon=True)
        thread.start()
        deadline = monotonic() + START_TIMEOUT
        while not server.started:
            if not thread.is_alive() or monotonic() > deadline:
                server.should_exit = True
                listener.close()
                raise AppError("The web interface did not start")
            sleep(0.05)
        self._server, self._thread = server, thread

    def stop(self) -> None:
        if self._thread is None:
            return
        self._server.should_exit = True
        self._thread.join(STOP_TIMEOUT)
        if self._thread.is_alive():
            self._server.force_exit = True
            self._thread.join(STOP_TIMEOUT)
        self._server = self._thread = None
