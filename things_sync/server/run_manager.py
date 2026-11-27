"""Runs syncs and other long jobs in the background of the control center."""

from __future__ import annotations

import threading
from typing import Any, Callable, Dict, Optional

from things_sync.engine.run_request import RunRequest
from things_sync.sync_error import SyncError


class RunManager:
    """At most one sync and one sign-in at a time; both report through the event log."""

    def __init__(self, services: Any) -> None:
        self.services: Any = services
        self.guard: threading.Lock = threading.Lock()
        self.run_thread: Optional[threading.Thread] = None
        self.cancel_event: threading.Event = threading.Event()
        self.last_error: str = ""
        self.sign_in_thread: Optional[threading.Thread] = None
        self.sign_in_error: str = ""

    # ---- syncs ----------------------------------------------------------------

    def isRunning(self) -> bool:
        return self.run_thread is not None and self.run_thread.is_alive()

    def start(self, request: RunRequest) -> None:
        """Start a sync in the background; raises ``locked`` when one is already running."""
        with self.guard:
            if self.isRunning():
                raise SyncError("locked", "A sync is already running.")
            self.cancel_event = threading.Event()
            request.cancel_event = self.cancel_event
            self.last_error = ""
            self.run_thread = threading.Thread(target=self.work, args=(request,), daemon=True)
            self.run_thread.start()

    def work(self, request: RunRequest) -> None:
        try:
            self.services.runner().run(request)
        except SyncError as error:
            self.reportFailure(error.message)
        except Exception as error:
            self.reportFailure("Unexpected error (" + type(error).__name__ + ").")

    def reportFailure(self, message: str) -> None:
        self.last_error = message
        self.services.store.addEvent("error", "The sync could not start. " + message, 0, {"final": True})

    def cancel(self) -> bool:
        if not self.isRunning():
            return False
        self.cancel_event.set()
        return True

    def waitUntilIdle(self, timeout_seconds: float = 60.0) -> bool:
        if self.run_thread is not None:
            self.run_thread.join(timeout_seconds)
        return not self.isRunning()

    # ---- Google sign-in -------------------------------------------------------

    def isSigningIn(self) -> bool:
        return self.sign_in_thread is not None and self.sign_in_thread.is_alive()

    def startSignIn(self) -> bool:
        """Open the Google consent page in the browser; returns False if already waiting."""
        with self.guard:
            if self.isSigningIn():
                return False
            self.sign_in_error = ""
            self.sign_in_thread = threading.Thread(target=self.signIn, daemon=True)
            self.sign_in_thread.start()
            return True

    def signIn(self) -> None:
        try:
            self.services.googleAuth().signIn()
            self.services.store.addEvent("info", "Signed in to Google.")
        except SyncError as error:
            self.sign_in_error = error.message
        except Exception as error:
            self.sign_in_error = "Sign-in did not complete (" + type(error).__name__ + ")."
        if self.sign_in_error:
            self.services.store.addEvent("error", self.sign_in_error)

    def describe(self) -> Dict[str, Any]:
        return {
            "running_here": self.isRunning(),
            "start_error": self.last_error,
            "signing_in": self.isSigningIn(),
            "sign_in_error": self.sign_in_error,
        }
