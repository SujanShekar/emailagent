import asyncio
import html
from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import logging
import secrets
import threading
import time
import urllib.parse
import webbrowser
from typing import Any, Dict, Optional, Tuple

import httpx

from app.config import settings
from app.auth.keychain import (
    delete_refresh_token,
    delete_user_email,
    get_google_credentials,
    get_refresh_token,
    get_user_email,
    save_refresh_token,
    save_user_email,
)
from app.auth.pkce import generate_pkce_pair

logger = logging.getLogger(__name__)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"


class InMemoryTokenStore:
    """Store short-lived access token in process memory only."""
    def __init__(self):
        self.access_token: Optional[str] = None
        self.expires_at: float = 0.0
        self.scope: Optional[str] = None

    def set_token(self, token: str, expires_in: int, scope: Optional[str] = None):
        self.access_token = token
        # Subtract 60s as buffer before actual expiration
        self.expires_at = time.time() + max(0, expires_in - 60)
        self.scope = scope

    def get_valid_token(self) -> Optional[str]:
        if self.access_token and time.time() < self.expires_at:
            return self.access_token
        return None

    def clear(self):
        self.access_token = None
        self.expires_at = 0.0
        self.scope = None


# Global reference to main asyncio loop to safely schedule coroutines from threads
main_app_loop: Optional[asyncio.AbstractEventLoop] = None


def set_main_loop(loop: asyncio.AbstractEventLoop):
    global main_app_loop
    main_app_loop = loop


class AuthState:
    """Track the current authorization lifecycle state."""
    def __init__(self):
        self.status: str = "idle"  # idle, in_progress, connected, error
        self.error_message: Optional[str] = None
        self.auth_url: Optional[str] = None
        self.active_server: Optional["OAuthLoopbackServer"] = None
        self.lock = threading.Lock()

    def set_in_progress(self, auth_url: str, server: Optional["OAuthLoopbackServer"] = None):
        with self.lock:
            # Terminate and close any existing loopback server before starting a new one
            if self.active_server:
                try:
                    self.active_server.shutdown()
                    self.active_server.server_close()
                except Exception:
                    pass
            self.active_server = server
            self.status = "in_progress"
            self.auth_url = auth_url
            self.error_message = None

    def clear_active_server(self, server: "OAuthLoopbackServer"):
        with self.lock:
            if self.active_server is server:
                self.active_server = None

    def set_connected(self):
        with self.lock:
            self.active_server = None
            self.status = "connected"
            self.auth_url = None
            self.error_message = None

    def set_error(self, message: str):
        with self.lock:
            self.active_server = None
            self.status = "error"
            self.auth_url = None
            self.error_message = message

    def set_idle(self):
        with self.lock:
            if self.active_server:
                try:
                    self.active_server.shutdown()
                    self.active_server.server_close()
                except Exception:
                    pass
                self.active_server = None
            self.status = "idle"
            self.auth_url = None
            self.error_message = None

    def get_status_summary(self) -> Dict[str, Any]:
        with self.lock:
            has_refresh_token = get_refresh_token() is not None
            current_status = self.status
            if current_status == "idle" and has_refresh_token:
                current_status = "connected"

            return {
                "authenticated": has_refresh_token,
                "status": current_status,
                "email": get_user_email(),
                "error_message": self.error_message,
                "auth_url": self.auth_url if current_status == "in_progress" else None,
            }


auth_state = AuthState()


class LoopbackCallbackHandler(BaseHTTPRequestHandler):
    """
    HTTP request handler that captures the OAuth redirect from Google on loopback.
    """
    server: "OAuthLoopbackServer"

    def log_message(self, format, *args):
        # Suppress standard logging to keep output clean and secure
        pass

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)

        # Ignore browser favicon requests without terminating the server
        if parsed.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return

        params = urllib.parse.parse_qs(parsed.query)

        code = params.get("code", [None])[0]
        state = params.get("state", [None])[0]
        error = params.get("error", [None])[0]

        if error:
            self.server.callback_error = f"Google OAuth error: {error}"
            self._render_response(
                success=False,
                title="Authorization Failed",
                message=f"Google returned an error: {error}. You may return to the dashboard.",
            )
        elif code:
            self.server.callback_code = code
            self.server.callback_state = state
            self._render_response(
                success=True,
                title="Authorization Successful",
                message="Your Gmail account has been successfully connected! You can now close this tab and return to the dashboard.",
            )
        else:
            self._render_response(
                success=False,
                title="Invalid Request",
                message="No authorization code was found in the redirect.",
            )

        # Signal that callback processing is complete
        self.server.received_event.set()

    def _render_response(self, success: bool, title: str, message: str):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()

        safe_title = html.escape(title)
        safe_message = html.escape(message)

        color = "#10b981" if success else "#ef4444"
        badge = "Connected" if success else "Error"
        bg_badge = "rgba(16, 185, 129, 0.15)" if success else "rgba(239, 68, 68, 0.15)"

        html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{safe_title}</title>
  <style>
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background-color: #0b0f19;
      color: #f3f4f6;
      display: flex;
      align-items: center;
      justify-content: center;
      height: 100vh;
      margin: 0;
    }}
    .card {{
      background: #111827;
      border: 1px solid #1f2937;
      padding: 40px;
      border-radius: 16px;
      text-align: center;
      max-width: 460px;
      box-shadow: 0 20px 25px -5px rgba(0, 0, 0, 0.5);
    }}
    .badge {{
      display: inline-block;
      padding: 4px 12px;
      background: {bg_badge};
      color: {color};
      border-radius: 9999px;
      font-size: 13px;
      font-weight: 600;
      margin-bottom: 16px;
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }}
    h1 {{
      font-size: 22px;
      margin: 0 0 12px;
      color: #ffffff;
    }}
    p {{
      color: #9ca3af;
      font-size: 15px;
      line-height: 1.5;
      margin: 0;
    }}
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">{badge}</div>
    <h1>{safe_title}</h1>
    <p>{safe_message}</p>
  </div>
  <script>
    if ({str(success).lower()}) {{
      setTimeout(() => {{ window.close(); }}, 3000);
    }}
  </script>
</body>
</html>"""
        self.wfile.write(html_content.encode("utf-8"))


class OAuthLoopbackServer(HTTPServer):
    def __init__(self, server_address, RequestHandlerClass):
        super().__init__(server_address, RequestHandlerClass)
        self.callback_code: Optional[str] = None
        self.callback_state: Optional[str] = None
        self.callback_error: Optional[str] = None
        self.received_event = threading.Event()


def _run_loopback_flow(
    client_id: str,
    client_secret: str,
    code_verifier: str,
    state: str,
    server: OAuthLoopbackServer,
    redirect_uri: str,
):
    """
    Background worker that awaits the loopback redirect, exchanges code for tokens,
    and stores the refresh token into the OS keychain.
    """
    try:
        # Wait up to 180 seconds for user to authenticate
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()

        event_set = server.received_event.wait(timeout=180.0)
        server.shutdown()
        server.server_close()

        if not event_set:
            auth_state.set_error("Authentication timed out after 3 minutes. Please try again.")
            return

        if server.callback_error:
            auth_state.set_error(server.callback_error)
            return

        if server.callback_state != state:
            auth_state.set_error("State parameter mismatch (CSRF protection).")
            return

        if not server.callback_code:
            auth_state.set_error("No authorization code received.")
            return

        # Exchange authorization code + code_verifier for tokens
        token_data = {
            "client_id": client_id,
            "client_secret": client_secret,
            "code": server.callback_code,
            "code_verifier": code_verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        }

        with httpx.Client(timeout=30.0) as client:
            resp = client.post(GOOGLE_TOKEN_URL, data=token_data)
            if resp.status_code != 200:
                err_body = resp.text
                logger.error(f"Token exchange failed: {err_body}")
                auth_state.set_error(f"Google token exchange failed ({resp.status_code}): {err_body}")
                return

            tokens = resp.json()

        refresh_token = tokens.get("refresh_token")
        access_token = tokens.get("access_token")
        expires_in = tokens.get("expires_in", 3600)
        scope = tokens.get("scope")

        if refresh_token:
            save_refresh_token(refresh_token)
        else:
            # Check if we already have a refresh token
            if not get_refresh_token():
                logger.warning("No refresh token returned by Google (was prompt=consent omitted?)")

        if access_token:
            token_store.set_token(access_token, expires_in, scope)

            # Retrieve user email for display
            try:
                with httpx.Client(timeout=15.0) as client:
                    userinfo_resp = client.get(
                        GOOGLE_USERINFO_URL,
                        headers={"Authorization": f"Bearer {access_token}"},
                    )
                    if userinfo_resp.status_code == 200:
                        email = userinfo_resp.json().get("email")
                        if email:
                            save_user_email(email)
            except Exception as e:
                logger.warning(f"Could not fetch user email: {e}")

        auth_state.set_connected()
        logger.info("Successfully completed Google OAuth flow.")

        # Automatically kick off initial backfill safely on the main event loop
        try:
            from app.sync.sync_engine import sync_engine
            if main_app_loop and main_app_loop.is_running():
                asyncio.run_coroutine_threadsafe(sync_engine.run_backfill(), main_app_loop)
            else:
                backfill_loop = asyncio.new_event_loop()
                threading.Thread(
                    target=lambda: (backfill_loop.run_until_complete(sync_engine.run_backfill()), backfill_loop.close()),
                    daemon=True,
                ).start()
        except Exception as e:
            logger.warning(f"Could not automatically trigger backfill: {e}")

    except Exception as e:
        logger.exception("Error during OAuth callback flow")
        auth_state.set_error(f"Unexpected error during authentication: {str(e)}")
    finally:
        auth_state.clear_active_server(server)
        try:
            server.server_close()
        except Exception:
            pass


async def start_oauth_flow() -> Tuple[str, str]:
    """
    Initiate the Authorization Code flow with PKCE on a loopback redirect.
    Returns (auth_url, redirect_uri).
    """
    client_id, client_secret, source = get_google_credentials()
    if not client_id or not client_secret:
        raise ValueError(
            "Google OAuth Client ID and Secret are not configured. "
            "Please provide credentials.json or configure them in settings."
        )

    # Generate PKCE verifier and challenge
    code_verifier, code_challenge = generate_pkce_pair()
    state = secrets.token_urlsafe(32)

    # Start loopback server on a random available port on 127.0.0.1
    server = OAuthLoopbackServer(("127.0.0.1", 0), LoopbackCallbackHandler)
    port = server.server_address[1]
    redirect_uri = f"http://127.0.0.1:{port}"

    # Build Google OAuth authorization URL requesting ONLY gmail.readonly scope
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": settings.GMAIL_SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "state": state,
    }

    auth_url = f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}"
    auth_state.set_in_progress(auth_url, server=server)

    # Launch background thread to handle loopback redirect
    worker_thread = threading.Thread(
        target=_run_loopback_flow,
        args=(client_id, client_secret, code_verifier, state, server, redirect_uri),
        daemon=True,
    )
    worker_thread.start()

    # Automatically open default browser for the user
    try:
        webbrowser.open(auth_url)
    except Exception as e:
        logger.warning(f"Could not automatically open browser: {e}")

    return auth_url, redirect_uri


async def get_valid_access_token() -> Optional[str]:
    """
    Retrieve a valid access token.
    Uses in-memory token if not expired, or exchanges refresh token from keychain.
    """
    valid = token_store.get_valid_token()
    if valid:
        return valid

    refresh_token = get_refresh_token()
    if not refresh_token:
        return None

    client_id, client_secret, _ = get_google_credentials()
    if not client_id or not client_secret:
        return None

    # Refresh access token
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
        if resp.status_code == 200:
            tokens = resp.json()
            access_token = tokens["access_token"]
            expires_in = tokens.get("expires_in", 3600)
            token_store.set_token(access_token, expires_in)
            return access_token
        elif resp.status_code == 400 and "invalid_grant" in resp.text:
            logger.warning("Refresh token revoked or expired (invalid_grant). Clearing local token.")
            delete_refresh_token()
            token_store.clear()
            auth_state.set_idle()
            return None

    return None


async def disconnect_gmail() -> bool:
    """
    Revoke Google access token/refresh token, remove secrets from keychain,
    and clear in-memory state.
    """
    token_to_revoke = get_refresh_token() or token_store.access_token

    if token_to_revoke:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                await client.post(
                    GOOGLE_REVOKE_URL,
                    params={"token": token_to_revoke},
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
        except Exception as e:
            logger.warning(f"Error calling Google revoke endpoint: {e}")

    delete_refresh_token()
    delete_user_email()
    token_store.clear()
    auth_state.set_idle()
    return True
