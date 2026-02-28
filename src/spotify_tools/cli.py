from __future__ import annotations

import argparse
import logging
from typing import Sequence

from dotenv import find_dotenv, load_dotenv

from spotify_tools.auth import get_token, persist_refresh_token
from spotify_tools.classify_cmd import run_classify
from spotify_tools.config import AppConfig, load_config
from spotify_tools.output import emit_json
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
    if args.command in {"playlist", "likes"}:
        logging.error("Command '%s' is not implemented yet.", args.command)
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
    resolve.add_argument("--resolved-out", required=True, help="CSV path for resolved mappings.")
    resolve.add_argument("--review-out", required=True, help="CSV path for review candidates.")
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

    likes = subcommands.add_parser("likes", help="Count liked songs by artist.")
    likes.add_argument("--artists", required=True, help="Path to .txt/.csv/.json artists file.")

    return parser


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
        emit_json(payload, args.out)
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
        run_resolve(
            spotify=spotify,
            artists_file=args.artists,
            resolved_out=args.resolved_out,
            review_out=args.review_out,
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
