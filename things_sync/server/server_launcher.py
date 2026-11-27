"""Starts the control center on the loopback interface."""

from __future__ import annotations

import logging
import threading
import webbrowser
from typing import Any, Optional

import requests
from werkzeug.serving import BaseWSGIServer, make_server

from things_sync.server.app_factory import createApp
from things_sync.server.server_context import ServerContext
from things_sync.sync_error import SyncError

LOOPBACK: str = "127.0.0.1"


class ServerLauncher:
    """Binds to 127.0.0.1 only. If the control center is already running, it is reused."""

    def __init__(self, services: Any, context: Optional[ServerContext] = None) -> None:
        self.services: Any = services
        self.context: ServerContext = context or ServerContext(services)
        self.server: Optional[BaseWSGIServer] = None
        self.thread: Optional[threading.Thread] = None

    def choosePort(self, requested_port: int) -> int:
        return requested_port or self.services.config().server_port

    def isAlreadyRunning(self, port: int) -> bool:
        """True when our own control center answers on the port (same session token)."""
        try:
            response: requests.Response = requests.get(
                "http://" + LOOPBACK + ":" + str(port) + "/api/ping",
                headers={"Authorization": "Bearer " + self.context.guard.token},
                timeout=2,
            )
        except requests.RequestException:
            return False
        return response.status_code == 200 and response.json().get("app") == "things-sync"

    def bind(self, requested_port: int = 0) -> bool:
        """Create the server. Returns False when another instance already serves the port."""
        port: int = self.choosePort(requested_port)
        self.context.guard.port = port
        self.services.recoverInterruptedRuns()
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        try:
            self.server = make_server(LOOPBACK, port, createApp(self.context), threaded=True)
        except OSError:
            if self.isAlreadyRunning(port):
                return False
            raise SyncError(
                "blocked", "Port " + str(port) + " is in use by another program. Change the port in Settings (config.json)."
            )
        return True

    def url(self) -> str:
        return self.context.guard.entryUrl()

    def openBrowser(self) -> None:
        webbrowser.open(self.url())

    def startInThread(self, requested_port: int = 0) -> bool:
        """Serve in the background (used by the menu-bar app)."""
        if not self.bind(requested_port):
            return False
        assert self.server is not None
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return True

    def serveForever(self, requested_port: int = 0, open_browser: bool = True, announce: bool = False) -> None:
        started: bool = self.bind(requested_port)
        if announce:
            # One line on stdout for the Dock app. It contains the sign-in token, so it is never logged.
            print(self.url(), flush=True)
        if open_browser:
            self.openBrowser()
        if not started or self.server is None:
            return
        if not announce:
            print("Control center: http://" + LOOPBACK + ":" + str(self.context.guard.port) + "/  (Ctrl+C to stop)")
        try:
            self.server.serve_forever()
        except KeyboardInterrupt:
            self.stop()

    def stop(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server = None
