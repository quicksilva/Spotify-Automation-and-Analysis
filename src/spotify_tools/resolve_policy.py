from __future__ import annotations

from spotify_tools.resolve_models import ArtistCandidate


def normalize_input(value: str) -> str:
    return value.strip().casefold()


def pick_best_candidate(candidates: list[ArtistCandidate]) -> ArtistCandidate:
    def sort_key(candidate: ArtistCandidate) -> tuple[int, int]:
        return (candidate.popularity or 0, candidate.followers_total or 0)

    return max(candidates, key=sort_key)


def auto_pick_candidate(
    query_norm: str,
    candidates: list[ArtistCandidate],
    popularity_gap: int,
    follower_ratio: float,
) -> tuple[ArtistCandidate, str] | None:
    if not candidates:
        return None

    exact = [c for c in candidates if normalize_input(c.name) == query_norm]
    if len(exact) == 1:
        return exact[0], "exact_match"
    if len(exact) > 1:
        return pick_best_candidate(exact), "exact_match_best"

    if len(candidates) >= 2:
        top = candidates[0]
        second = candidates[1]
        if top.popularity is not None and second.popularity is not None:
            if top.popularity - second.popularity >= popularity_gap:
                return top, "popularity_gap"
        if (
            top.followers_total is not None
            and second.followers_total is not None
            and second.followers_total > 0
        ):
            if top.followers_total >= second.followers_total * follower_ratio:
                return top, "followers_ratio"

    return None
