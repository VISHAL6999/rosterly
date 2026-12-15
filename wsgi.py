from pathlib import Path
from rosterly.config import load_environment

load_environment(Path(__file__).resolve().parent / ".env")
from rosterly.application import create_app

app = create_app()

# Phone reminders (2 minutes before clock-in, breaks and clock-out). Several
# workers may run this; each reminder is still sent only once.
if __import__("os").getenv("ROSTERLY_REMINDERS", "1") == "1":
    app.extensions["start_reminders"]()
