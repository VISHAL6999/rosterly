#!/usr/bin/env python3
"""Local-only trial. Never loads corporate .env or opens company databases."""

import argparse
import logging
import os
import threading
import webbrowser
from pathlib import Path
from rosterly.application import create_app
from rosterly.operations import ServiceLock


def trial_app(phone_link=None):
    root = Path(__file__).resolve().parent
    return create_app(
        dict(
            MODE="trial",
            DATABASE=str(root / "trial-data/registry.sqlite3"),
            ORIGIN=phone_link or "http://localhost:8788",
            # Over a public phone-test link only employees can sign up.
            SIGNUP=not phone_link,
            SETUP_TOKEN=None,
        )
    )


if __name__ == "__main__":
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(
        description="Run the isolated local Rosterly trial."
    )
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument(
        "--phone-link",
        help="Temporary https://<name>.trycloudflare.com link from cloudflared, for phone testing.",
    )
    args = parser.parse_args()
    app = trial_app(args.phone_link)
    if args.phone_link:
        print("PHONE TEST LINK: " + args.phone_link, flush=True)
    print(
        "ROSTERLY LOCAL TRIAL\nOpen http://localhost:8788/\nCreate a trial workspace using any valid email and a password.\nNo verification email is sent. Use sample data.\nControl+C stops this trial.",
        flush=True,
    )
    from waitress import serve

    app.extensions["start_reminders"]()

    with ServiceLock(Path(app.config["DATABASE"]).parent / "service.lock"):
        if not args.no_browser:
            threading.Timer(
                0.7, lambda: webbrowser.open("http://localhost:8788/")
            ).start()
        serve(
            app,
            host="127.0.0.1",
            port=8788,
            threads=4,
            max_request_body_size=16_000_000,
            channel_timeout=30,
            clear_untrusted_proxy_headers=True,
        )
