from __future__ import annotations

from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import time
from typing import Any
from urllib.parse import urlsplit
import webbrowser

import tekore as tk

from spotify_tools.config import AppConfig


class AuthError(RuntimeError):
    pass


class _OAuthCallbackServer(HTTPServer):
    callback_path: str | None
    callback_error: str | None
    expected_path: str

    def __init__(self, server_address: tuple[str, int], expected_path: str) -> None:
        super().__init__(server_address, _OAuthCallbackHandler)
        self.callback_path = None
        self.callback_error = None
        self.expected_path = expected_path


class _OAuthCallbackHandler(BaseHTTPRequestHandler):
    server: _OAuthCallbackServer

    def do_GET(self) -> None:
        request_parts = urlsplit(self.path)
        if request_parts.path != self.server.expected_path:
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Not found.")
            return

        self.server.callback_path = self.path
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Spotify authentication complete. You can return to the terminal.")

    def log_message(self, format: str, *args: object) -> None:
        return


def get_token(config: AppConfig) -> tk.RefreshingToken:
    config.cache_dir.mkdir(parents=True, exist_ok=True)
    credentials = tk.RefreshingCredentials(config.client_id, redirect_uri=config.redirect_uri)
    cached_refresh_token = _load_refresh_token(config.token_path)

    if cached_refresh_token:
        try:
            token = credentials.refresh_pkce_token(cached_refresh_token)
            persist_refresh_token(config.token_path, token.refresh_token)
            return token
        except Exception:
            pass

    return _interactive_pkce_login(credentials, config)


def persist_refresh_token(token_path: Path, refresh_token: str | None) -> None:
    if not refresh_token:
        return
    token_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "refresh_token": refresh_token,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    token_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _interactive_pkce_login(
    credentials: tk.RefreshingCredentials,
    config: AppConfig,
) -> tk.RefreshingToken:
    user_auth = tk.UserAuth(credentials, " ".join(config.scopes), pkce=True)
    opened = webbrowser.open(user_auth.url, new=1, autoraise=True)
    if not opened:
        print(f"Open this URL in your browser to continue authentication:\n{user_auth.url}")

    callback_url = _wait_for_callback(config.redirect_uri, timeout_seconds=240)
    token = user_auth.request_token(url=callback_url)
    persist_refresh_token(config.token_path, token.refresh_token)
    return token


def _wait_for_callback(redirect_uri: str, timeout_seconds: int) -> str:
    parts = urlsplit(redirect_uri)
    host = parts.hostname
    port = parts.port
    path = parts.path or "/"
    if not host or not port:
        raise AuthError(
            "Redirect URI must include host and port (for example, http://127.0.0.1:8765/callback)."
        )

    server = _OAuthCallbackServer((host, port), path)
    server.timeout = 1
    deadline = time.monotonic() + timeout_seconds

    try:
        while time.monotonic() < deadline:
            server.handle_request()
            if server.callback_path:
                return f"{parts.scheme}://{parts.netloc}{server.callback_path}"
    finally:
        server.server_close()

    raise AuthError("Timed out waiting for Spotify OAuth callback.")


def _load_refresh_token(token_path: Path) -> str | None:
    if not token_path.exists():
        return None
    try:
        payload: Any = json.loads(token_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if isinstance(payload, dict):
        refresh_token = payload.get("refresh_token")
        if isinstance(refresh_token, str) and refresh_token.strip():
            return refresh_token.strip()
    return None
