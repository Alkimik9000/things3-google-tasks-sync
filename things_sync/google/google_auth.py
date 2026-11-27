"""Google OAuth handling: Keychain-backed token, no browser unless asked."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from things_sync.sync_error import SyncError

SCOPES: List[str] = ["https://www.googleapis.com/auth/tasks"]
TOKEN_KEY: str = "google_token"
SIGN_IN_TIMEOUT_SECONDS: int = 600


class GoogleAuth:
    """Load, refresh and store the Google token. Scheduled runs never open a browser."""

    def __init__(self, credentials_path: Path, vault: Any) -> None:
        self.credentials_path: Path = credentials_path
        self.vault: Any = vault

    def storeCredentials(self, credentials: Credentials) -> None:
        """Persist the authorised user token in the Keychain."""
        self.vault.write(TOKEN_KEY, credentials.to_json())

    def readStoredCredentials(self) -> Optional[Credentials]:
        """Return the stored token without touching the network."""
        token_json: Optional[str] = self.vault.read(TOKEN_KEY)
        if not token_json:
            return None
        try:
            return Credentials.from_authorized_user_info(json.loads(token_json), SCOPES)
        except ValueError:
            return None

    def refreshCredentials(self, credentials: Credentials) -> Credentials:
        """Refresh an expired token or raise ``reauth_required``."""
        if not credentials.refresh_token:
            raise SyncError("reauth_required", "Google sign-in has no refresh token; sign in again.")
        try:
            credentials.refresh(Request())
        except GoogleAuthError as error:
            raise SyncError("reauth_required", "Google sign-in expired or was revoked (" + str(error) + ").")
        self.storeCredentials(credentials)
        return credentials

    def loadCredentials(self) -> Credentials:
        """Return valid credentials without any user interaction."""
        credentials: Optional[Credentials] = self.readStoredCredentials()
        if credentials is None:
            raise SyncError("reauth_required", "Not signed in to Google yet.")
        if credentials.valid:
            return credentials
        return self.refreshCredentials(credentials)

    def signIn(self) -> Credentials:
        """Run the interactive browser sign-in and store the result."""
        if not self.credentials_path.exists():
            raise SyncError(
                "config_invalid", "OAuth client file not found at " + str(self.credentials_path) + "."
            )
        flow: InstalledAppFlow = InstalledAppFlow.from_client_secrets_file(str(self.credentials_path), SCOPES)
        credentials: Any = flow.run_local_server(
            port=0, open_browser=True, timeout_seconds=SIGN_IN_TIMEOUT_SECONDS, access_type="offline", prompt="consent"
        )
        self.storeCredentials(credentials)
        return credentials

    def signOut(self) -> None:
        """Forget the stored token."""
        self.vault.delete(TOKEN_KEY)

    def importLegacyToken(self, token_path: Path) -> bool:
        """Adopt an old ``token.json`` if it can still be refreshed."""
        if not token_path.exists():
            return False
        try:
            credentials: Credentials = Credentials.from_authorized_user_file(str(token_path), SCOPES)
            credentials.refresh(Request())
        except (GoogleAuthError, ValueError):
            return False
        self.storeCredentials(credentials)
        return True

    def describeStatus(self) -> Dict[str, Any]:
        """Summarise sign-in state for the UI without contacting Google."""
        credentials: Optional[Credentials] = self.readStoredCredentials()
        has_client_file: bool = self.credentials_path.exists()
        if credentials is None:
            return {"signed_in": False, "can_refresh": False, "has_client_file": has_client_file, "expiry": None}
        expiry_text: Optional[str] = credentials.expiry.isoformat() if credentials.expiry else None
        return {
            "signed_in": True,
            "can_refresh": bool(credentials.refresh_token),
            "has_client_file": has_client_file,
            "expiry": expiry_text,
        }

    def buildService(self) -> Any:
        """Return an authorised Google Tasks API service object."""
        return build("tasks", "v1", credentials=self.loadCredentials(), cache_discovery=False)
