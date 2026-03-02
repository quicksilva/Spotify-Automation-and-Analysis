from __future__ import annotations

import argparse
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from dotenv import find_dotenv, load_dotenv

from spotify_tools.auth import get_token, persist_refresh_token
from spotify_tools.classify_cmd import run_classify
from spotify_tools.config import AppConfig, load_config
from spotify_tools.output import emit_json
from spotify_tools.playlist_cmd import run_playlist
from spotify_tools.resolve_artists import ResolutionError
from spotify_tools.resolve_cmd import run_resolve
from spotify_tools.spotify_client import create_client, detect_market


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    dotenv_path = find_dotenv(usecwd=True)
    if dotenv_path:
        load_dotenv(dotenv_path, override=False)
    configure_logging(args.verbose)

    try:
        config = load_config(args.config, args.cache_dir)
    except Exception as exc:
        parser.error(str(exc))
        return 2

    if args.command == "classify":
        return _run_classify(args, config)
    if args.command == "resolve":
        return _run_resolve(args, config)
    if args.command == "playlist":
        return _run_playlist(args, config)
    if args.command == "likes":
        logging.error("Command 'likes' is not implemented yet.")
        return 2

    parser.error("No command specified.")
    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="spotify-tools")
    parser.add_argument("--config", help="Optional path to spotify-tools TOML config.")
    parser.add_argument(
        "--cache-dir",
        help="Override cache directory (default .cache/spotify-tools/).",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logs.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    classify = subcommands.add_parser("classify", help="Classify artists into genres.")
    classify.add_argument("--artists", required=True, help="Path to .txt/.csv/.json artists file.")
    classify.add_argument("--out", help="Optional output file path for JSON payload.")
    classify.add_argument(
        "--non-interactive",
        action="store_true",
        help="Fail if any artist cannot be resolved without prompts.",
    )
    classify.add_argument(
        "--skip-unresolved",
        action="store_true",
        help="Warn and continue past unresolvable artists instead of failing. Implies --non-interactive.",
    )

    resolve = subcommands.add_parser("resolve", help="Resolve artists to Spotify IDs with offline review.")
    resolve.add_argument("--artists", required=True, help="Path to .txt/.csv/.json artists file.")
    resolve.add_argument("--resolved-out", help="CSV path for resolved mappings (default: temp/outputs/resolve/<stem>_<ts>/resolved.csv).")
    resolve.add_argument("--review-out", help="CSV path for review candidates (default: temp/outputs/resolve/<stem>_<ts>/review.csv).")
    resolve.add_argument("--review-in", help="Optional CSV path with review choices.")
    resolve.add_argument(
        "--max-candidates",
        type=int,
        default=5,
        help="Max search candidates per query (default 5).",
    )
    resolve.add_argument(
        "--search-rps",
        type=float,
        default=5.0,
        help="Search requests per second (default 5).",
    )
    resolve.add_argument(
        "--auto-popularity-gap",
        type=int,
        default=15,
        help="Auto-pick if popularity gap meets threshold (default 15).",
    )
    resolve.add_argument(
        "--auto-follower-ratio",
        type=float,
        default=10.0,
        help="Auto-pick if follower ratio meets threshold (default 10).",
    )

    playlist = subcommands.add_parser("playlist", help="Consolidate top tracks into a playlist.")
    playlist.add_argument("--artists", required=True, help="Path to .txt/.csv/.json artists file.")
    playlist.add_argument("--name", help="Playlist name (default: 'Artist Top {n} Mix').")
    playlist.add_argument("--description", help="Playlist description (auto-generated if omitted).")
    playlist.add_argument("--out", help="Optional output file path for JSON payload.")
    playlist.add_argument(
        "--tracks-per-artist",
        type=int,
        default=5,
        help="Number of top tracks per artist (default 5).",
    )
    playlist.add_argument(
        "--dry-run",
        action="store_true",
        help="Compute results without creating a playlist.",
    )
    playlist.add_argument(
        "--non-interactive",
        action="store_true",
        help="Fail if any artist cannot be resolved without prompts; default private visibility.",
    )
    playlist.add_argument(
        "--skip-unresolved",
        action="store_true",
        help="Warn and continue past unresolvable artists. Implies --non-interactive.",
    )
    playlist.add_argument(
        "--refresh-tracks",
        action="store_true",
        help="Bypass top tracks cache and re-fetch from API.",
    )

    likes = subcommands.add_parser("likes", help="Count liked songs by artist.")
    likes.add_argument("--artists", required=True, help="Path to .txt/.csv/.json artists file.")

    return parser


def _run_dir(workflow: str, artists_file: str) -> Path:
    """Return temp/outputs/<workflow>/<stem>_<timestamp>/ for this run."""
    stem = Path(artists_file).stem
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return Path("temp/outputs") / workflow / f"{stem}_{ts}"


def configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(level=level, format="%(levelname)s: %(message)s")
    if not verbose:
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)


def _run_classify(args: argparse.Namespace, config: AppConfig) -> int:
    try:
        token = get_token(config)
        spotify = create_client(token)
        market = detect_market(spotify)
        payload = run_classify(
            spotify=spotify,
            artists_file=args.artists,
            artist_cache_path=config.artist_cache_path,
            market=market,
            non_interactive=args.non_interactive or args.skip_unresolved,
            skip_unresolved=args.skip_unresolved,
        )
        out = args.out or str(_run_dir("classify", args.artists) / "results.json")
        emit_json(payload, out)
        persist_refresh_token(config.token_path, token.refresh_token)
        return 0
    except ResolutionError as exc:
        logging.error(str(exc))
        return 2
    except Exception as exc:
        logging.error("Classify failed: %s", exc)
        return 1


def _run_resolve(args: argparse.Namespace, config: AppConfig) -> int:
    try:
        token = get_token(config)
        spotify = create_client(token)
        run_dir = _run_dir("resolve", args.artists)
        resolved_out = args.resolved_out or str(run_dir / "resolved.csv")
        review_out = args.review_out or str(run_dir / "review.csv")
        run_resolve(
            spotify=spotify,
            artists_file=args.artists,
            resolved_out=resolved_out,
            review_out=review_out,
            cache_path=config.artist_cache_path,
            review_in=args.review_in,
            max_candidates=args.max_candidates,
            search_rps=args.search_rps,
            auto_popularity_gap=args.auto_popularity_gap,
            auto_follower_ratio=args.auto_follower_ratio,
        )
        persist_refresh_token(config.token_path, token.refresh_token)
        return 0
    except Exception as exc:
        logging.error("Resolve failed: %s", exc)
        return 1


def _run_playlist(args: argparse.Namespace, config: AppConfig) -> int:
    try:
        token = get_token(config)
        spotify = create_client(token)
        market = detect_market(spotify)

        tracks_per_artist = args.tracks_per_artist
        name = args.name or f"Artist Top {tracks_per_artist} Mix"
        description = args.description  # None → auto-generated inside run_playlist

        payload = run_playlist(
            spotify=spotify,
            artists_file=args.artists,
            artist_cache_path=config.artist_cache_path,
            top_tracks_cache_path=config.cache_dir / "top_tracks_cache.json",
            market=market,
            playlist_name=name,
            playlist_description=description,
            tracks_per_artist=tracks_per_artist,
            dry_run=args.dry_run,
            non_interactive=args.non_interactive or args.skip_unresolved,
            skip_unresolved=args.skip_unresolved,
            refresh_tracks=args.refresh_tracks,
        )
        out = args.out or str(_run_dir("playlist", args.artists) / "results.json")
        emit_json(payload, out)
        persist_refresh_token(config.token_path, token.refresh_token)
        return 0
    except ResolutionError as exc:
        logging.error(str(exc))
        return 2
    except Exception as exc:
        logging.error("Playlist failed: %s", exc)
        return 1
