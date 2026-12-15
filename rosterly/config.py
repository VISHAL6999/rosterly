"""Read local environment settings as data, never shell source."""

import os
import re
from pathlib import Path


def load_environment(path):
    file = Path(path)
    if not file.exists():
        return
    for index, line in enumerate(file.read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if not separator or not re.fullmatch(r"ROSTERLY_[A-Z0-9_]+|PORT", key):
            raise ValueError(f"Invalid environment setting on line {index}.")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        os.environ.setdefault(key, value)
