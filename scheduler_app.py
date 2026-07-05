from __future__ import annotations

import argparse

from scheduler.api import run_server


def main() -> None:
    parser = argparse.ArgumentParser(description="Distributed job scheduler API and dashboard.")
    parser.add_argument("--db", default="scheduler.db", help="SQLite database path.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--web-root", default="web")
    args = parser.parse_args()
    run_server(args.db, args.host, args.port, args.web_root)


if __name__ == "__main__":
    main()
