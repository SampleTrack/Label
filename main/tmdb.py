from dataclasses import dataclass
from io import BytesIO
import os

import aiohttp
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from config import TMDB_API_KEY

TMDB_API_BASE = "https://api.themoviedb.org/3"
TMDB_BACKDROP_BASE = "https://image.tmdb.org/t/p/w1280"
TMDB_POSTER_BASE = "https://image.tmdb.org/t/p/w780"
CARD_SIZE = (1280, 720)
THUMB_SIZE = (320, 180)
MAX_THUMB_BYTES = 200 * 1024


class TMDBError(RuntimeError):
    """Raised when the TMDB API returns an error or cannot be reached."""


@dataclass
class MediaResult:
    tmdb_id: int
    media_type: str  # "movie" or "tv"
    title: str
    original_title: str
    year: str
    overview: str
    rating: float
    backdrop_url: str | None
    poster_url: str | None

    @property
    def type_label(self) -> str:
        return "Series" if self.media_type == "tv" else "Movie"


def is_tmdb_configured() -> bool:
    return bool(TMDB_API_KEY)


def _auth_headers_and_params(extra_params: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    params = dict(extra_params)
    headers: dict[str, str] = {"Accept": "application/json"}
    # Support both TMDB v4 Bearer Read Access Tokens (JWT) and v3 API keys seamlessly.
    if TMDB_API_KEY.startswith("eyJ") or len(TMDB_API_KEY) > 40:
        headers["Authorization"] = f"Bearer {TMDB_API_KEY}"
    else:
        params["api_key"] = TMDB_API_KEY
    return headers, params


def _rank_score(item: dict, query: str, year: str | None, preferred_type: str | None) -> tuple:
    media_type = item.get("media_type", "")
    title = (item.get("title") or item.get("name") or "").strip().lower()
    orig_title = (item.get("original_title") or item.get("original_name") or "").strip().lower()
    q = query.strip().lower()
    date_str = item.get("release_date") or item.get("first_air_date") or ""
    item_year = date_str[:4] if len(date_str) >= 4 else ""

    exact_title = int(title == q or orig_title == q)
    prefix_match = int(title.startswith(q) or orig_title.startswith(q))
    year_match = int(bool(year) and item_year == year)
    type_match = int(bool(preferred_type) and media_type == preferred_type)
    has_backdrop = int(bool(item.get("backdrop_path")))
    popularity = float(item.get("popularity") or 0.0)
    return (exact_title, year_match, type_match, prefix_match, has_backdrop, popularity)


async def search_tmdb(
    query: str,
    year: str | None = None,
    preferred_type: str | None = None,
    limit: int = 8,
) -> list[MediaResult]:
    if not TMDB_API_KEY:
        return []
    query = query.strip()
    if not query:
        return []

    headers, params = _auth_headers_and_params(
        {"query": query, "include_adult": "false", "page": "1"}
    )
    timeout = aiohttp.ClientTimeout(total=15)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(
                f"{TMDB_API_BASE}/search/multi",
                params=params,
                headers=headers,
            ) as resp:
                if resp.status == 401:
                    raise TMDBError("Invalid TMDB_API_KEY (HTTP 401).")
                if resp.status >= 400:
                    raise TMDBError(f"TMDB API error (HTTP {resp.status}).")
                payload = await resp.json()
    except TMDBError:
        raise
    except Exception as exc:
        raise TMDBError(f"Could not reach TMDB: {exc}") from exc

    raw_items = [
        item
        for item in payload.get("results", [])
        if item.get("media_type") in {"movie", "tv"}
    ]
    raw_items.sort(
        key=lambda item: _rank_score(item, query, year, preferred_type),
        reverse=True,
    )

    results: list[MediaResult] = []
    for item in raw_items[:limit]:
        media_type = item["media_type"]
        date_str = item.get("release_date") or item.get("first_air_date") or ""
        item_year = date_str[:4] if len(date_str) >= 4 else ""
        backdrop_path = item.get("backdrop_path")
        poster_path = item.get("poster_path")
        results.append(
            MediaResult(
                tmdb_id=int(item["id"]),
                media_type=media_type,
                title=(item.get("title") or item.get("name") or "Unknown").strip(),
                original_title=(
                    item.get("original_title") or item.get("original_name") or ""
                ).strip(),
                year=item_year,
                overview=(item.get("overview") or "").strip(),
                rating=float(item.get("vote_average") or 0.0),
                backdrop_url=f"{TMDB_BACKDROP_BASE}{backdrop_path}" if backdrop_path else None,
                poster_url=f"{TMDB_POSTER_BASE}{poster_path}" if poster_path else None,
            )
        )
    return results


async def _fetch_bytes(url: str) -> bytes | None:
    timeout = aiohttp.ClientTimeout(total=20)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status == 200:
                    return await resp.read()
    except Exception:
        return None
    return None


def build_16x9_image(image_bytes: bytes, out_path: str, is_backdrop: bool) -> str:
    """Save a crisp 1280x720 (16:9 HD) JPEG from a TMDB backdrop or vertical poster."""
    with Image.open(BytesIO(image_bytes)) as img:
        img = img.convert("RGB")
        if is_backdrop:
            card = ImageOps.fit(
                img,
                CARD_SIZE,
                method=Image.Resampling.LANCZOS,
                centering=(0.5, 0.5),
            )
        else:
            # Build a 16:9 blurred dark backdrop behind the centered vertical poster.
            bg = ImageOps.fit(img, CARD_SIZE, method=Image.Resampling.LANCZOS)
            bg = bg.filter(ImageFilter.GaussianBlur(radius=28))
            bg = ImageEnhance.Brightness(bg).enhance(0.45)

            fg = img.copy()
            fg.thumbnail((CARD_SIZE[0] - 80, CARD_SIZE[1] - 48), Image.Resampling.LANCZOS)
            offset_x = (CARD_SIZE[0] - fg.width) // 2
            offset_y = (CARD_SIZE[1] - fg.height) // 2
            bg.paste(fg, (offset_x, offset_y))
            card = bg

        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        card.save(out_path, format="JPEG", quality=90, optimize=True)
    return out_path


async def download_16x9_poster(result: MediaResult, out_path: str) -> str | None:
    if result.backdrop_url:
        data = await _fetch_bytes(result.backdrop_url)
        if data:
            return build_16x9_image(data, out_path, is_backdrop=True)
    if result.poster_url:
        data = await _fetch_bytes(result.poster_url)
        if data:
            return build_16x9_image(data, out_path, is_backdrop=False)
    return None


def make_telegram_thumb(image_path: str, out_path: str) -> str | None:
    """Create a Telegram-compliant 320x180 (16:9) JPEG thumbnail <= 200 KB."""
    if not image_path or not os.path.isfile(image_path):
        return None
    with Image.open(image_path) as img:
        img = img.convert("RGB")
        thumb = ImageOps.fit(img, THUMB_SIZE, method=Image.Resampling.LANCZOS)
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        for quality in (88, 76, 64, 52, 40):
            thumb.save(out_path, format="JPEG", quality=quality, optimize=True)
            if os.path.getsize(out_path) <= MAX_THUMB_BYTES:
                return out_path
    return out_path if os.path.isfile(out_path) else None
