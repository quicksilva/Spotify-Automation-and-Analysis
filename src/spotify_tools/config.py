from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os

try:
    import tomllib  # type: ignore[attr-defined]
except ImportError:  # Python < 3.11
    import tomli as tomllib  # type: ignore[no-redef]

DEFAULT_CACHE_DIR = Path(".cache/spotify-tools")
DEFAULT_CONFIG_FILE = Path("spotify-tools.toml")
DEFAULT_REDIRECT_URI = "http://127.0.0.1:8765/callback"
DEFAULT_SCOPES = (
    "user-read-private",
    "user-library-read",
    "playlist-modify-private",
    "playlist-modify-public",
)


@dataclass(frozen=True)
class AppConfig:
    client_id: str
    redirect_uri: str
    cache_dir: Path
    scopes: tuple[str, ...] = DEFAULT_SCOPES

    @property
    def token_path(self) -> Path:
        return self.cache_dir / "token.json"

    @property
    def artist_cache_path(self) -> Path:
        return self.cache_dir / "artist_cache.json"


def load_config(config_path: str | None, cache_dir_override: str | None) -> AppConfig:
    data = _load_toml(_resolve_config_path(config_path))
    spotify_section = _as_mapping(data.get("spotify"))
    app_section = _as_mapping(data.get("app"))

    client_id = (
        os.getenv("SPOTIFY_CLIENT_ID")
        or _as_str(spotify_section.get("client_id"))
        or _as_str(data.get("client_id"))
    )
    if not client_id:
        raise ValueError(
            "Missing SPOTIFY_CLIENT_ID. Set env var or add spotify.client_id to spotify-tools.toml."
        )

    redirect_uri = (
        os.getenv("SPOTIFY_REDIRECT_URI")
        or _as_str(spotify_section.get("redirect_uri"))
        or _as_str(data.get("redirect_uri"))
        or DEFAULT_REDIRECT_URI
    )
    cache_dir_value = (
        cache_dir_override
        or os.getenv("SPOTIFY_TOOLS_CACHE_DIR")
        or _as_str(app_section.get("cache_dir"))
        or _as_str(data.get("cache_dir"))
    )
    cache_dir = Path(cache_dir_value) if cache_dir_value else DEFAULT_CACHE_DIR
    scopes = _resolve_scopes(spotify_section, data)

    return AppConfig(
        client_id=client_id,
        redirect_uri=redirect_uri,
        cache_dir=cache_dir,
        scopes=scopes,
    )


def _resolve_scopes(
    spotify_section: dict[str, object], root_data: dict[str, object]
) -> tuple[str, ...]:
    raw_scopes = spotify_section.get("scopes")
    if raw_scopes is None:
        raw_scopes = root_data.get("scopes")
    if raw_scopes is None:
        return DEFAULT_SCOPES
    if not isinstance(raw_scopes, list) or not all(isinstance(item, str) for item in raw_scopes):
        raise ValueError("Config field 'scopes' must be a list of strings.")
    scopes = tuple(item.strip() for item in raw_scopes if item.strip())
    return scopes or DEFAULT_SCOPES


def _resolve_config_path(config_path: str | None) -> Path | None:
    if config_path:
        return Path(config_path)
    return DEFAULT_CONFIG_FILE if DEFAULT_CONFIG_FILE.exists() else None


def _load_toml(config_path: Path | None) -> dict[str, object]:
    if config_path is None:
        return {}
    if not config_path.exists():
        raise ValueError(f"Config file not found: {config_path}")
    return tomllib.loads(config_path.read_text(encoding="utf-8"))


def _as_mapping(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _as_str(value: object) -> str | None:
    if isinstance(value, str):
        normalized = value.strip()
        return normalized or None
    return None
