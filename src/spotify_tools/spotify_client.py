from __future__ import annotations

import tekore as tk


def create_client(token: tk.RefreshingToken) -> tk.Spotify:
    return tk.Spotify(token)


def detect_market(spotify: tk.Spotify) -> str:
    try:
        profile = spotify.current_user()
    except Exception:
        return "US"

    country = getattr(profile, "country", None)
    if not country:
        return "US"
    country_text = str(country).strip().upper()
    return country_text or "US"
