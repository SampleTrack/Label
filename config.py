import os
from os import environ


def _get_required_str(name: str) -> str:
    value = environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _get_required_int(name: str) -> int:
    raw = _get_required_str(name)
    try:
        return int(raw)
    except ValueError as exc:
        raise RuntimeError(
            f"Environment variable {name} must be a valid integer, got: {raw!r}"
        ) from exc


API_ID = _get_required_int("API_ID")
API_HASH = _get_required_str("API_HASH")
BOT_TOKEN = _get_required_str("BOT_TOKEN")
ADMIN = _get_required_int("ADMIN")
CAPTION = environ.get("CAPTION", "")

BOT_VERSION = "1.0.0"

# Persistent directory for custom thumbnail; per-request downloads live under TEMP_DIR.
DOWNLOAD_LOCATION = "./DOWNLOADS"
THUMBNAIL_PATH = os.path.join(DOWNLOAD_LOCATION, "thumbnail.jpg")
TEMP_DIR = os.path.join(DOWNLOAD_LOCATION, "temp")
