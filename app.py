#!/usr/bin/env python3
"""CLI & Container entrypoint for Comiket Planner (supports Cloud Run $PORT)."""
from __future__ import annotations

import argparse
import os
import threading
import webbrowser

from backend.server import run_server


def main() -> None:
    env_port = os.environ.get("PORT")
    default_host = os.environ.get("HOST", "0.0.0.0" if env_port else "127.0.0.1")
    default_port = int(env_port or "8780")

    parser = argparse.ArgumentParser(description="Comiket Planner — Tabular Booth Manager & Corridor Route Planner")
    parser.add_argument("--host", default=default_host, help=f"Bind address (default: {default_host})")
    parser.add_argument("--port", type=int, default=default_port, help=f"Port number (default: {default_port})")
    parser.add_argument("--open", action="store_true", help="Automatically open the app in your default browser")
    args = parser.parse_args()

    server = run_server(host=args.host, port=args.port)
    if args.open:
        url = f"http://127.0.0.1:{args.port}"
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Comiket Planner...")
        server.server_close()


if __name__ == "__main__":
    main()
