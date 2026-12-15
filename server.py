#!/usr/bin/env python3
"""Launch Rosterly with Waitress. Local by default; explicit HTTPS deployment config."""

import argparse
import logging
import os
import secrets
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit
from rosterly.application import create_app

if __name__ == "__main__":
    from rosterly.config import load_environment

    load_environment(Path(__file__).resolve().parent / ".env")
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="Run your company Rosterly workspace.")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8787")))
    parser.add_argument("--database", type=Path)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    production = os.getenv("ROSTERLY_MODE", "local") == "production"
    origin = os.getenv("ROSTERLY_ORIGIN", f"http://127.0.0.1:{args.port}")
    token = secrets.token_urlsafe(32) if not production else None
    config = {"ORIGIN": origin, "SETUP_TOKEN": token}
    if args.database:
        config["DATABASE"] = str(args.database)
    app = create_app(config)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    if not production:
        url = origin + (
            "/#setup=" + token if not app.extensions["auth"].count() else "/"
        )
        print(
            f"\nROSTERLY COMPANY EDITION\nOpen: {url}\nKeep this terminal open. Control+C stops the app.\n",
            flush=True,
        )
        if not args.no_browser:
            threading.Timer(0.7, lambda: webbrowser.open(url)).start()
    elif not app.extensions["auth"].count():
        parser.exit(
            1,
            "Create the first administrator before deployment: python manage.py create-company\n",
        )
    from waitress import serve

    app.extensions["start_reminders"]()
    from rosterly.operations import ServiceLock

    with ServiceLock(Path(app.config["DATABASE"]).parent / "service.lock"):
        serve(
            app,
            host="0.0.0.0" if production else "127.0.0.1",
            port=args.port,
            threads=4,
            max_request_body_size=16_000_000,
            channel_timeout=30,
            clear_untrusted_proxy_headers=True,
        )
