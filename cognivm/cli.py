"""Command-line interface shared by the installed app and the source checkout."""

from __future__ import annotations

import argparse
import sqlite3
import sys
import webbrowser
from contextlib import closing
from pathlib import Path

from . import __version__
from .adaptive import LocalModel
from .desk import Desk
from .server import make_server


def resolve_db(db: str | None) -> str:
    if db == ":memory:":
        return db
    if db is None:
        # Never open an arbitrary working-directory database implicitly. Equally,
        # don't silently switch an existing checkout to an empty profile.
        if Path("build/personal.sqlite3").is_file():
            raise ValueError(
                "Found the previous workspace. Use --db build/personal.sqlite3 "
                "to keep using it, --db ~/.cognivm/desk/personal.sqlite3 "
                "for the user profile, or --demo for a temporary session."
            )
        db = "~/.cognivm/desk/personal.sqlite3"
    if not db.strip():
        raise ValueError("Specify a file with --db or use --demo.")
    try:
        path = Path(db).expanduser().resolve()
    except RuntimeError as exc:
        raise ValueError(
            "Cannot resolve database path. Use an absolute --db path or --demo."
        ) from exc
    if path.is_dir():
        raise ValueError("--db must be a file, not a directory.")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    return str(path)


def main(argv=None, *, default_db=None) -> int:
    parser = argparse.ArgumentParser(
        prog="cognivm-desk",
        description="CogniVM local memory desk. Open the printed URL; press Ctrl+C to stop.",
    )
    parser.add_argument("--version", action="version", version=f"CogniVM {__version__}")
    storage = parser.add_mutually_exclusive_group()
    storage.add_argument(
        "--db",
        metavar="FILE",
        help=f"SQLite file (default: {default_db or '~/.cognivm/desk/personal.sqlite3'})",
    )
    storage.add_argument(
        "--demo", action="store_true", help="Start empty; discard on exit"
    )
    parser.add_argument(
        "--port", type=int, help="Local port, 0 for automatic (default: 8766; demo: 0)"
    )
    parser.add_argument(
        "--open", action="store_true", help="Open the local URL in your browser"
    )
    parser.add_argument(
        "--model-url", help="Optional local model, e.g. http://127.0.0.1:18089/v1"
    )
    parser.add_argument(
        "--semantic-model",
        metavar="DIR",
        help="Local pinned encoder for separately approved S3 corrections (no downloads)",
    )
    args = parser.parse_args(argv)
    port = args.port if args.port is not None else (0 if args.demo else 8766)
    if not 0 <= port <= 65535:
        parser.error("--port must be in 0..65535")
    try:
        model = LocalModel(args.model_url) if args.model_url is not None else None
        selected = args.db if args.db is not None else default_db
        db = resolve_db(":memory:" if args.demo else selected)
        if args.semantic_model is None:
            desk = Desk(db, model)
        else:
            from .semantic import LocalEncoder

            desk = Desk(db, model, semantic=LocalEncoder(args.semantic_model))
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.error(f"Cannot start workspace: {exc}")
    with closing(desk):
        try:
            server = make_server(desk, port)
        except OSError as exc:
            parser.error(f"Cannot start on port {port}: {exc}. Try --port 0.")
        with server:
            url = f"http://127.0.0.1:{server.server_port}/"
            # Existing recording clients consume the first line of stdout.
            print(url, flush=True)
            storage_label = "temporary; discarded on exit" if db == ":memory:" else db
            print(f"Storage: {storage_label}", file=sys.stderr)
            try:
                if args.open:
                    try:
                        opened = webbrowser.open(url)
                    except (webbrowser.Error, OSError):
                        opened = False
                    if not opened:
                        print("Open the printed URL manually.", file=sys.stderr)
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    return 0
