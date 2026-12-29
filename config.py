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


def _get_optional_int(name: str) -> int | None:
    raw = environ.get(name, "").strip()
    if not raw:
        return None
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

# Smart rename / TMDB / channel / persistence (all optional)
TMDB_API_KEY = environ.get("TMDB_API_KEY", "").strip()
CHANNEL_ID = _get_optional_int("CHANNEL_ID")
MONGO_URI = environ.get("MONGO_URI", "").strip()
MONGO_DB = environ.get("MONGO_DB", "label_bot").strip() or "label_bot"

DEFAULT_MOVIE_TEMPLATE = (
    environ.get("DEFAULT_MOVIE_TEMPLATE", "{title} ({year}) {quality} {source}{ext}").strip()
    or "{title} ({year}) {quality} {source}{ext}"
)
DEFAULT_SERIES_TEMPLATE = (
    environ.get(
        "DEFAULT_SERIES_TEMPLATE",
        "{title} ({year}) {season_episode} {quality} {source}{ext}",
    ).strip()
    or "{title} ({year}) {season_episode} {quality} {source}{ext}"
)
DEFAULT_CAPTION_TEMPLATE = environ.get("DEFAULT_CAPTION_TEMPLATE", CAPTION)

BOT_VERSION = "1.1.0"

# Persistent directory for custom thumbnail & local settings; per-request downloads live under TEMP_DIR.
DOWNLOAD_LOCATION = "./DOWNLOADS"
THUMBNAIL_PATH = os.path.join(DOWNLOAD_LOCATION, "thumbnail.jpg")
TEMP_DIR = os.path.join(DOWNLOAD_LOCATION, "temp")
SETTINGS_PATH = os.path.join(DOWNLOAD_LOCATION, "settings.json")
