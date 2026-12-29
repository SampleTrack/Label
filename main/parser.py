from dataclasses import dataclass
import os
import re
import string

ALLOWED_PLACEHOLDERS = frozenset(
    {
        "title",
        "year",
        "season",
        "episode",
        "season_episode",
        "quality",
        "source",
        "codec",
        "audio",
        "language",
        "extra",
        "ext",
        "file_name",
        "file_size",
    }
)

_KNOWN_EXTS = {
    ".mkv",
    ".mp4",
    ".avi",
    ".mov",
    ".webm",
    ".flv",
    ".wmv",
    ".m4v",
    ".ts",
    ".mpg",
    ".mpeg",
    ".zip",
    ".rar",
    ".7z",
    ".iso",
    ".srt",
    ".ass",
}

_MIME_TO_EXT = {
    "video/mp4": ".mp4",
    "video/x-matroska": ".mkv",
    "video/x-msvideo": ".avi",
    "video/quicktime": ".mov",
    "video/webm": ".webm",
    "video/mpeg": ".mpeg",
    "video/mp2t": ".ts",
    "audio/mpeg": ".mp3",
    "audio/mp4": ".m4a",
    "audio/flac": ".flac",
}

_GENERIC_NAME_RE = re.compile(
    r"^(?:video|movie|file|document|media|clip|vid|mov|img|telegram|forwarded)[_\-\s\d]*$",
    re.IGNORECASE,
)

_HANDLE_OR_URL_RE = re.compile(
    r"(?:https?://\S+|www\.\S+|@[A-Za-z0-9_]{3,})",
    re.IGNORECASE,
)

_SITE_PREFIX_RE = re.compile(
    r"^\s*[\[\(\{]?\s*(?:"
    r"moviesmod|vegamovies|bolly4u|katmoviehd|hdhub4u|filmyzilla|filmywap|"
    r"moviesflix|cinevood|mkvcinemas|tamilrockers|tamilmv|1tamilmv|pagalworld|"
    r"mp4moviez|extramovies|worldfree4u|skymovieshd|jalshamoviez|9xmovies|"
    r"yts(?:\.[a-z]+)?|rarbg|tgx|psa"
    r")\s*[\]\)\}]?\s*[-_.:|]*",
    re.IGNORECASE,
)

_QUALITY_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b(?:2160p|4k|uhd)\b", re.IGNORECASE), "2160p"),
    (re.compile(r"\b(?:1440p|2k)\b", re.IGNORECASE), "1440p"),
    (re.compile(r"\b1080[pi]?\b", re.IGNORECASE), "1080p"),
    (re.compile(r"\b720[pi]?\b", re.IGNORECASE), "720p"),
    (re.compile(r"\b576[pi]?\b", re.IGNORECASE), "576p"),
    (re.compile(r"\b540[pi]?\b", re.IGNORECASE), "540p"),
    (re.compile(r"\b480[pi]?\b", re.IGNORECASE), "480p"),
    (re.compile(r"\b360[pi]?\b", re.IGNORECASE), "360p"),
    (re.compile(r"\b240[pi]?\b", re.IGNORECASE), "240p"),
    (re.compile(r"\b144[pi]?\b", re.IGNORECASE), "144p"),
]

_SOURCE_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bweb[\s._-]*dl\b", re.IGNORECASE), "WEB-DL"),
    (re.compile(r"\bweb[\s._-]*rip\b", re.IGNORECASE), "WEBRip"),
    (re.compile(r"\bblu[\s._-]*ray\b", re.IGNORECASE), "BluRay"),
    (re.compile(r"\bremux\b", re.IGNORECASE), "REMUX"),
    (re.compile(r"\bbd[\s._-]*rip\b", re.IGNORECASE), "BDRip"),
    (re.compile(r"\bbr[\s._-]*rip\b", re.IGNORECASE), "BRRip"),
    (re.compile(r"\bhd[\s._-]*rip\b", re.IGNORECASE), "HDRip"),
    (re.compile(r"\bhd[\s._-]*tv\b", re.IGNORECASE), "HDTV"),
    (re.compile(r"\bpd[\s._-]*tv\b", re.IGNORECASE), "PDTV"),
    (re.compile(r"\bdvd[\s._-]*rip\b", re.IGNORECASE), "DVDRip"),
    (re.compile(r"\bdvd[\s._-]*scr\b", re.IGNORECASE), "DVDScr"),
    (re.compile(r"\bpre[\s._-]*dvd\b", re.IGNORECASE), "PreDVD"),
    (re.compile(r"\bhd[\s._-]*cam(?:rip)?\b", re.IGNORECASE), "HDCAM"),
    (re.compile(r"\bcam[\s._-]*rip\b", re.IGNORECASE), "CAMRip"),
    (re.compile(r"\bcam\b", re.IGNORECASE), "CAM"),
    (re.compile(r"\bhd[\s._-]*ts\b", re.IGNORECASE), "HDTS"),
    (re.compile(r"\btelesync\b", re.IGNORECASE), "TS"),
    (re.compile(r"\bhd[\s._-]*tc\b", re.IGNORECASE), "HDTC"),
    (re.compile(r"\btelecine\b", re.IGNORECASE), "TC"),
]

_CODEC_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bhevc\b", re.IGNORECASE), "HEVC"),
    (re.compile(r"\b(?:x|h)[\s._-]*265\b", re.IGNORECASE), "x265"),
    (re.compile(r"\b(?:x|h)[\s._-]*264\b", re.IGNORECASE), "x264"),
    (re.compile(r"\bav1\b", re.IGNORECASE), "AV1"),
    (re.compile(r"\bvp9\b", re.IGNORECASE), "VP9"),
    (re.compile(r"\b10[\s._-]*bit\b", re.IGNORECASE), "10bit"),
]

_AUDIO_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\btruehd\b", re.IGNORECASE), "TrueHD"),
    (re.compile(r"\batmos\b", re.IGNORECASE), "Atmos"),
    (re.compile(r"\bddp[\s._-]*5[\s._-]*1\b", re.IGNORECASE), "DDP5.1"),
    (re.compile(r"\bdd[\s._-]*5[\s._-]*1\b", re.IGNORECASE), "DD5.1"),
    (re.compile(r"\baac\b", re.IGNORECASE), "AAC"),
    (re.compile(r"\bac3\b", re.IGNORECASE), "AC3"),
    (re.compile(r"\bdts(?:[\s._-]*hd)?\b", re.IGNORECASE), "DTS"),
    (re.compile(r"\bflac\b", re.IGNORECASE), "FLAC"),
]

_LANGUAGE_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bmulti[\s._-]*audio\b", re.IGNORECASE), "Multi Audio"),
    (re.compile(r"\bdual[\s._-]*audio\b", re.IGNORECASE), "Dual Audio"),
    (re.compile(r"\bhindi\b", re.IGNORECASE), "Hindi"),
    (re.compile(r"\benglish\b", re.IGNORECASE), "English"),
    (re.compile(r"\btamil\b", re.IGNORECASE), "Tamil"),
    (re.compile(r"\btelugu\b", re.IGNORECASE), "Telugu"),
    (re.compile(r"\bmalayalam\b", re.IGNORECASE), "Malayalam"),
    (re.compile(r"\bkannada\b", re.IGNORECASE), "Kannada"),
    (re.compile(r"\bbengali\b", re.IGNORECASE), "Bengali"),
    (re.compile(r"\bpunjabi\b", re.IGNORECASE), "Punjabi"),
    (re.compile(r"\bmarathi\b", re.IGNORECASE), "Marathi"),
    (re.compile(r"\bjapanese\b", re.IGNORECASE), "Japanese"),
    (re.compile(r"\bkorean\b", re.IGNORECASE), "Korean"),
]

_EXTRA_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\besubs?\b", re.IGNORECASE), "ESub"),
    (re.compile(r"\bmsubs?\b", re.IGNORECASE), "MSub"),
    (re.compile(r"\bhdr10\+?\b", re.IGNORECASE), "HDR10"),
    (re.compile(r"\bhdr\b", re.IGNORECASE), "HDR"),
    (re.compile(r"\bimax\b", re.IGNORECASE), "IMAX"),
    (re.compile(r"\buncut\b", re.IGNORECASE), "Uncut"),
    (re.compile(r"\bextended\b", re.IGNORECASE), "Extended"),
    (re.compile(r"\brepack\b", re.IGNORECASE), "REPACK"),
    (re.compile(r"\bproper\b", re.IGNORECASE), "PROPER"),
    (re.compile(r"\bcomplete\b", re.IGNORECASE), "Complete"),
]

_SE_PATTERNS: list[tuple[re.Pattern, str]] = [
    (
        re.compile(
            r"\bS(\d{1,2})[\s._-]*E(\d{1,3})(?:[\s._-]*E?(\d{1,3}))?\b",
            re.IGNORECASE,
        ),
        "se",
    ),
    (
        re.compile(
            r"\bSeason[\s._-]*(\d{1,2})[\s._-]*(?:Episode|Ep)[\s._-]*(\d{1,3})\b",
            re.IGNORECASE,
        ),
        "se",
    ),
    (re.compile(r"\b(\d{1,2})x(\d{2,3})\b", re.IGNORECASE), "se"),
    (re.compile(r"\bS(\d{1,2})\b", re.IGNORECASE), "s"),
    (re.compile(r"\bSeason[\s._-]*(\d{1,2})\b", re.IGNORECASE), "s"),
    (re.compile(r"\b(?:Episode|Ep|E)[\s._-]*(\d{1,3})\b", re.IGNORECASE), "e"),
]

_YEAR_RE = re.compile(r"(?<!\d)(19\d{2}|20[0-3]\d)(?!\d)")


@dataclass
class ParsedMedia:
    raw_name: str
    title: str
    year: str = ""
    season: str = ""
    episode: str = ""
    season_episode: str = ""
    quality: str = ""
    source: str = ""
    codec: str = ""
    audio: str = ""
    language: str = ""
    extra: str = ""
    ext: str = ".mkv"
    is_series: bool = False
    duration: int | None = None
    width: int | None = None
    height: int | None = None
    file_size: int | None = None

    def to_format_dict(self, file_name: str = "", file_size: str = "") -> dict[str, str]:
        return {
            "title": self.title,
            "year": self.year,
            "season": self.season,
            "episode": self.episode,
            "season_episode": self.season_episode,
            "quality": self.quality,
            "source": self.source,
            "codec": self.codec,
            "audio": self.audio,
            "language": self.language,
            "extra": self.extra,
            "ext": self.ext,
            "file_name": file_name,
            "file_size": file_size,
        }


def infer_quality_from_dimensions(width: int | None, height: int | None) -> str:
    w = width or 0
    h = height or 0
    if not w and not h:
        return ""
    if h >= 2000 or w >= 3600:
        return "2160p"
    if h >= 1350 or w >= 2400:
        return "1440p"
    if h >= 900 or w >= 1800:
        return "1080p"
    if h >= 650 or w >= 1200:
        return "720p"
    if h >= 500 or w >= 900:
        return "540p"
    if h >= 420 or w >= 780:
        return "480p"
    if h >= 320 or w >= 580:
        return "360p"
    if h >= 200 or w >= 380:
        return "240p"
    return "144p"


def _strip_noise(text: str) -> str:
    cleaned = _HANDLE_OR_URL_RE.sub(" ", text)
    cleaned = _SITE_PREFIX_RE.sub(" ", cleaned)
    # Remove leading site tags inside square brackets like "[Toonworld4all] "
    cleaned = re.sub(r"^\s*\[[^\]]{2,30}\]\s*[-_.:|]*", "", cleaned)
    cleaned = cleaned.replace(".", " ").replace("_", " ")
    return re.sub(r"\s+", " ", cleaned).strip()


def _extract_first(text: str, patterns: list[tuple[re.Pattern, str]]) -> tuple[str, int | None]:
    for pattern, label in patterns:
        match = pattern.search(text)
        if match:
            return label, match.start()
    return "", None


def _extract_all(text: str, patterns: list[tuple[re.Pattern, str]]) -> tuple[str, int | None]:
    found: list[str] = []
    first_pos: int | None = None
    for pattern, label in patterns:
        match = pattern.search(text)
        if match:
            if label not in found:
                found.append(label)
            if first_pos is None or match.start() < first_pos:
                first_pos = match.start()
    return " ".join(found), first_pos


def _extract_season_episode(text: str) -> tuple[str, str, str, int | None]:
    for pattern, kind in _SE_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        if kind == "se":
            s_num = int(match.group(1))
            e_num = int(match.group(2))
            e_end = match.group(3) if match.lastindex and match.lastindex >= 3 else None
            season = f"{s_num:02d}"
            episode = f"{e_num:02d}"
            if e_end:
                se = f"S{season}E{episode}-E{int(e_end):02d}"
            else:
                se = f"S{season}E{episode}"
            return season, episode, se, match.start()
        if kind == "s":
            s_num = int(match.group(1))
            season = f"{s_num:02d}"
            return season, "", f"S{season}", match.start()
        if kind == "e":
            e_num = int(match.group(1))
            episode = f"{e_num:02d}"
            return "", episode, f"E{episode}", match.start()
    return "", "", "", None


def _pick_year(text: str, cut_hint: int | None) -> tuple[str, int | None]:
    candidates = list(_YEAR_RE.finditer(text))
    if not candidates:
        return "", None
    # Skip numbers that are immediately followed by 'p' or 'i' (resolution-like).
    valid = [m for m in candidates if not re.match(r"^[pi]\b", text[m.end() :], re.IGNORECASE)]
    if not valid:
        return "", None
    # If there is more than one year (e.g. "2012 (2009)" or "Blade Runner 2049 2017"),
    # prefer the latest candidate that appears at or before metadata markers (or start if first is at index 0).
    before_cut = [m for m in valid if cut_hint is None or m.start() <= cut_hint]
    pool = before_cut if before_cut else valid
    chosen = pool[-1] if len(pool) > 1 or pool[0].start() > 0 else None
    if chosen is None:
        return "", None
    return chosen.group(1), chosen.start()


def _extract_extension(file_name: str, mime_type: str | None) -> tuple[str, str]:
    stem, ext = os.path.splitext(file_name.strip())
    if ext.lower() in _KNOWN_EXTS:
        return stem, ext.lower()
    if mime_type and mime_type.lower() in _MIME_TO_EXT:
        return file_name.strip(), _MIME_TO_EXT[mime_type.lower()]
    if ext and len(ext) <= 5 and ext[1:].isalnum():
        return stem, ext.lower()
    return file_name.strip(), ".mkv"


def parse_media_metadata(
    file_name: str | None,
    caption: str | None = None,
    width: int | None = None,
    height: int | None = None,
    duration: int | None = None,
    file_size: int | None = None,
    audio_title: str | None = None,
    mime_type: str | None = None,
) -> ParsedMedia:
    raw_name = (file_name or "").strip()
    stem, ext = _extract_extension(raw_name, mime_type)

    # Choose the richest text source for title/tag extraction when filename is generic or empty.
    caption_line = ""
    if caption:
        for line in caption.splitlines():
            line = line.strip()
            if line:
                caption_line = line
                break

    if (not stem or _GENERIC_NAME_RE.match(stem)) and (caption_line or audio_title):
        primary_text = caption_line or audio_title or stem
    else:
        primary_text = stem or caption_line or audio_title or "Untitled"

    cleaned_primary = _strip_noise(primary_text)
    cleaned_combined = cleaned_primary
    if caption:
        extra_text = _strip_noise(caption)
        if extra_text and extra_text.lower() != cleaned_primary.lower():
            cleaned_combined = f"{cleaned_primary} {extra_text}"

    season, episode, season_episode, se_pos = _extract_season_episode(cleaned_primary)
    if not season_episode and caption:
        season, episode, season_episode, _ = _extract_season_episode(cleaned_combined)

    quality, q_pos = _extract_first(cleaned_primary, _QUALITY_PATTERNS)
    if not quality and caption:
        quality, _ = _extract_first(cleaned_combined, _QUALITY_PATTERNS)
    if not quality:
        quality = infer_quality_from_dimensions(width, height)

    source, src_pos = _extract_first(cleaned_primary, _SOURCE_PATTERNS)
    if not source and caption:
        source, _ = _extract_first(cleaned_combined, _SOURCE_PATTERNS)

    codec, codec_pos = _extract_all(cleaned_primary, _CODEC_PATTERNS)
    if not codec and caption:
        codec, _ = _extract_all(cleaned_combined, _CODEC_PATTERNS)

    audio, audio_pos = _extract_all(cleaned_primary, _AUDIO_PATTERNS)
    if not audio and caption:
        audio, _ = _extract_all(cleaned_combined, _AUDIO_PATTERNS)

    language, lang_pos = _extract_all(cleaned_primary, _LANGUAGE_PATTERNS)
    if not language and caption:
        language, _ = _extract_all(cleaned_combined, _LANGUAGE_PATTERNS)

    extra, extra_pos = _extract_all(cleaned_primary, _EXTRA_PATTERNS)
    if not extra and caption:
        extra, _ = _extract_all(cleaned_combined, _EXTRA_PATTERNS)

    marker_positions = [
        pos
        for pos in (se_pos, q_pos, src_pos, codec_pos, audio_pos, lang_pos, extra_pos)
        if pos is not None and pos > 0
    ]
    cut_hint = min(marker_positions) if marker_positions else None

    year, year_pos = _pick_year(cleaned_primary, cut_hint)
    if not year and caption:
        year, _ = _pick_year(cleaned_combined, None)

    title_cut_positions = list(marker_positions)
    if year_pos is not None and year_pos > 0:
        title_cut_positions.append(year_pos)

    if title_cut_positions:
        raw_title = cleaned_primary[: min(title_cut_positions)]
    else:
        raw_title = cleaned_primary

    # Remove dangling brackets/punctuation at ends of title.
    raw_title = re.sub(r"[\[\(\{]\s*[\]\)\}]", " ", raw_title)
    raw_title = re.sub(r"^\s*[-_.:|,(\[\{]+", "", raw_title)
    raw_title = re.sub(r"[-_.:|,(\[\{]+\s*$", "", raw_title)
    title = re.sub(r"\s+", " ", raw_title).strip() or cleaned_primary or "Untitled"

    is_series = bool(season_episode)
    return ParsedMedia(
        raw_name=raw_name or f"{title}{ext}",
        title=title,
        year=year,
        season=season,
        episode=episode,
        season_episode=season_episode,
        quality=quality,
        source=source,
        codec=codec,
        audio=audio,
        language=language,
        extra=extra,
        ext=ext,
        is_series=is_series,
        duration=duration,
        width=width,
        height=height,
        file_size=file_size,
    )


def sanitize_filename(name: str, fallback_ext: str = ".mkv") -> str:
    cleaned = name.replace("/", "-").replace("\\", "-").replace("\x00", "")
    cleaned = re.sub(r'[:*?"<>|]', "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = cleaned.strip(" .")
    if not cleaned:
        return f"Renamed{fallback_ext}"

    stem, ext = os.path.splitext(cleaned)
    if not ext:
        ext = fallback_ext
    stem = stem.rstrip(" .-")
    if not stem:
        stem = "Renamed"

    # Enforce 255-byte UTF-8 basename limit while preserving extension.
    ext_bytes = ext.encode("utf-8")
    max_stem_bytes = max(1, 255 - len(ext_bytes))
    encoded_stem = stem.encode("utf-8")
    if len(encoded_stem) > max_stem_bytes:
        stem = encoded_stem[:max_stem_bytes].decode("utf-8", errors="ignore").rstrip(" .-")
    return f"{stem}{ext}"


def format_media_filename(template: str, meta: ParsedMedia) -> str:
    values = meta.to_format_dict()
    rendered = template.format(**values)
    # Collapse empty wrappers left by missing optional fields (e.g. "()" or "[]").
    rendered = re.sub(r"\(\s*\)", "", rendered)
    rendered = re.sub(r"\[\s*\]", "", rendered)
    rendered = re.sub(r"\s+\.", ".", rendered)
    rendered = re.sub(r"\s{2,}", " ", rendered).strip()
    if meta.ext and not rendered.lower().endswith(meta.ext.lower()):
        rendered = f"{rendered.rstrip()}{meta.ext}"
    return sanitize_filename(rendered, fallback_ext=meta.ext or ".mkv")


def format_caption(template: str, meta: ParsedMedia, file_name: str, file_size: str) -> str:
    if not template:
        return f"{file_name}\n\n💽 Size : {file_size}"
    values = meta.to_format_dict(file_name=file_name, file_size=file_size)
    rendered = template.format(**values)
    rendered = re.sub(r"\(\s*\)", "", rendered)
    rendered = re.sub(r"\[\s*\]", "", rendered)
    rendered = re.sub(r"[ \t]{2,}", " ", rendered)
    return rendered.strip()


def validate_template(template: str, require_non_empty: bool = True) -> tuple[bool, str]:
    text = template.strip()
    if not text:
        return (False, "Template cannot be empty.") if require_non_empty else (True, "")
    formatter = string.Formatter()
    try:
        fields = [field_name for _, field_name, _, _ in formatter.parse(text) if field_name]
    except ValueError as exc:
        return False, f"Invalid template syntax: {exc}"

    unknown = sorted({f for f in fields if f not in ALLOWED_PLACEHOLDERS})
    if unknown:
        return (
            False,
            f"Unknown placeholder(s): {', '.join(unknown)}\n"
            f"Allowed: {', '.join(sorted(ALLOWED_PLACEHOLDERS))}",
        )

    sample = ParsedMedia(
        raw_name="Sample.2024.1080p.WEB-DL.mkv",
        title="Sample",
        year="2024",
        season="01",
        episode="02",
        season_episode="S01E02",
        quality="1080p",
        source="WEB-DL",
        codec="HEVC",
        audio="DDP5.1",
        language="Hindi",
        extra="ESub",
        ext=".mkv",
    )
    try:
        text.format(**sample.to_format_dict(file_name="Sample.mkv", file_size="1.20 GB"))
    except Exception as exc:
        return False, f"Template format error: {exc}"
    return True, ""
