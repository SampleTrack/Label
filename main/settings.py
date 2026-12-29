import asyncio
import json
import os

from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from config import (
    ADMIN,
    CHANNEL_ID,
    DEFAULT_CAPTION_TEMPLATE,
    DEFAULT_MOVIE_TEMPLATE,
    DEFAULT_SERIES_TEMPLATE,
    DOWNLOAD_LOCATION,
    MONGO_DB,
    MONGO_URI,
    SETTINGS_PATH,
)
from main.parser import ALLOWED_PLACEHOLDERS

SEND_MODES = ("ask", "video", "document")
DELIVERY_MODES = ("manual", "direct")
THUMB_MODES = ("tmdb", "custom", "original")

SEND_MODE_LABELS = {
    "ask": "Ask every time",
    "video": "Video",
    "document": "Document",
}
DELIVERY_MODE_LABELS = {
    "manual": "Manual (Send button)",
    "direct": "Direct to channel",
}
THUMB_MODE_LABELS = {
    "tmdb": "TMDB 16:9 Poster",
    "custom": "Custom Thumbnail",
    "original": "Original File Thumb",
}

# Shared per-admin pending text input state: admin_id -> (kind, ref_id)
# kind is one of: "set_channel", "set_movie_tpl", "set_series_tpl", "set_caption_tpl",
#                 "sr_search", "sr_custom_name", "sr_edit_filename"
PENDING_INPUT: dict[int, tuple[str, str]] = {}


def default_settings() -> dict:
    return {
        "send_mode": "ask",
        "delivery_mode": "manual",
        "thumb_mode": "tmdb",
        "channel_id": CHANNEL_ID,
        "movie_template": DEFAULT_MOVIE_TEMPLATE,
        "series_template": DEFAULT_SERIES_TEMPLATE,
        "caption_template": DEFAULT_CAPTION_TEMPLATE,
        "auto_search": True,
    }


class SettingsStore:
    """Persists admin settings in MongoDB when MONGO_URI is set, else local settings.json."""

    def __init__(self):
        self._data: dict = default_settings()
        self._mongo_col = None
        self._mongo_client = None
        self._doc_id = f"admin_{ADMIN}"
        self.backend: str = "json"
        self._initialized = False

    def _connect_mongo_sync(self):
        from pymongo import MongoClient

        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        client.admin.command("ping")
        return client, client[MONGO_DB]["bot_settings"]

    def _load_json_sync(self) -> dict:
        if not os.path.isfile(SETTINGS_PATH):
            return {}
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            return raw if isinstance(raw, dict) else {}
        except Exception as exc:
            print(f"Failed to read {SETTINGS_PATH}: {exc}")
            return {}

    def _save_json_sync(self, data: dict) -> None:
        os.makedirs(DOWNLOAD_LOCATION, exist_ok=True)
        tmp_path = f"{SETTINGS_PATH}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
        os.replace(tmp_path, SETTINGS_PATH)

    def _sanitize(self, merged: dict) -> dict:
        defaults = default_settings()
        send_mode = merged.get("send_mode", defaults["send_mode"])
        if send_mode not in SEND_MODES:
            send_mode = defaults["send_mode"]
        delivery_mode = merged.get("delivery_mode", defaults["delivery_mode"])
        if delivery_mode not in DELIVERY_MODES:
            delivery_mode = defaults["delivery_mode"]
        thumb_mode = merged.get("thumb_mode", defaults["thumb_mode"])
        if thumb_mode not in THUMB_MODES:
            thumb_mode = defaults["thumb_mode"]
        channel_id = merged.get("channel_id", defaults["channel_id"])
        if channel_id is not None:
            try:
                channel_id = int(channel_id)
            except (TypeError, ValueError):
                channel_id = defaults["channel_id"]
        return {
            "send_mode": send_mode,
            "delivery_mode": delivery_mode,
            "thumb_mode": thumb_mode,
            "channel_id": channel_id,
            "movie_template": str(merged.get("movie_template") or defaults["movie_template"]),
            "series_template": str(merged.get("series_template") or defaults["series_template"]),
            "caption_template": str(merged.get("caption_template") or ""),
            "auto_search": bool(merged.get("auto_search", defaults["auto_search"])),
        }

    async def initialize(self) -> str:
        defaults = default_settings()
        loaded: dict = {}

        if MONGO_URI:
            try:
                client, col = await asyncio.to_thread(self._connect_mongo_sync)
                self._mongo_client = client
                self._mongo_col = col
                self.backend = "mongodb"
                doc = await asyncio.to_thread(col.find_one, {"_id": self._doc_id})
                if isinstance(doc, dict):
                    loaded = {k: v for k, v in doc.items() if k != "_id"}
            except Exception as exc:
                print(f"MongoDB unavailable ({exc}); falling back to {SETTINGS_PATH}.")
                self._mongo_client = None
                self._mongo_col = None
                self.backend = "json"
                loaded = await asyncio.to_thread(self._load_json_sync)
        else:
            self.backend = "json"
            loaded = await asyncio.to_thread(self._load_json_sync)

        self._data = self._sanitize({**defaults, **loaded})
        self._initialized = True
        return self.backend

    def get(self) -> dict:
        return dict(self._data)

    async def update(self, **kwargs) -> dict:
        if not self._initialized:
            await self.initialize()
        merged = {**self._data, **kwargs}
        self._data = self._sanitize(merged)
        await self._persist()
        return self.get()

    async def reset(self) -> dict:
        self._data = default_settings()
        await self._persist()
        return self.get()

    async def _persist(self) -> None:
        if self._mongo_col is not None:
            try:
                await asyncio.to_thread(
                    self._mongo_col.replace_one,
                    {"_id": self._doc_id},
                    {"_id": self._doc_id, **self._data},
                    True,
                )
                return
            except Exception as exc:
                print(f"MongoDB save failed ({exc}); saving locally to {SETTINGS_PATH}.")
        await asyncio.to_thread(self._save_json_sync, self._data)


settings_store = SettingsStore()


def _cycle(value: str, options: tuple[str, ...]) -> str:
    try:
        idx = options.index(value)
    except ValueError:
        return options[0]
    return options[(idx + 1) % len(options)]


def render_settings_panel(cfg: dict) -> tuple[str, InlineKeyboardMarkup]:
    ch_display = f"`{cfg['channel_id']}`" if cfg["channel_id"] else "`Not set`"
    cap_display = f"`{cfg['caption_template']}`" if cfg["caption_template"] else "`Default`"
    auto_display = "ON" if cfg["auto_search"] else "OFF"
    backend_display = "MongoDB" if settings_store.backend == "mongodb" else "Local JSON"

    text = (
        "⚙️ **Bot Settings**\n\n"
        f"**Send As:** {SEND_MODE_LABELS[cfg['send_mode']]}\n"
        f"**Channel Delivery:** {DELIVERY_MODE_LABELS[cfg['delivery_mode']]}\n"
        f"**Thumbnail:** {THUMB_MODE_LABELS[cfg['thumb_mode']]}\n"
        f"**Auto Search on File:** {auto_display}\n"
        f"**Channel ID:** {ch_display}\n"
        f"**Movie Template:** `{cfg['movie_template']}`\n"
        f"**Series Template:** `{cfg['series_template']}`\n"
        f"**Caption Template:** {cap_display}\n"
        f"**Storage:** {backend_display}"
    )

    markup = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    f"🎬 Media: {SEND_MODE_LABELS[cfg['send_mode']]}",
                    callback_data="st_send",
                ),
            ],
            [
                InlineKeyboardButton(
                    f"📢 Delivery: {DELIVERY_MODE_LABELS[cfg['delivery_mode']]}",
                    callback_data="st_deliv",
                ),
            ],
            [
                InlineKeyboardButton(
                    f"🖼 Thumb: {THUMB_MODE_LABELS[cfg['thumb_mode']]}",
                    callback_data="st_thumb",
                ),
            ],
            [
                InlineKeyboardButton(
                    f"🔎 Auto Search: {auto_display}",
                    callback_data="st_auto",
                ),
                InlineKeyboardButton("📡 Channel ID", callback_data="st_chan"),
            ],
            [
                InlineKeyboardButton("📝 Movie Template", callback_data="st_mtpl"),
                InlineKeyboardButton("📺 Series Template", callback_data="st_stpl"),
            ],
            [
                InlineKeyboardButton("💬 Caption Template", callback_data="st_ctpl"),
            ],
            [
                InlineKeyboardButton("♻️ Reset Defaults", callback_data="st_rst"),
                InlineKeyboardButton("🚫 Close", callback_data="del"),
            ],
        ]
    )
    return text, markup


def placeholder_hint() -> str:
    return ", ".join(f"`{{{k}}}`" for k in sorted(ALLOWED_PLACEHOLDERS))


@Client.on_message(filters.private & filters.command("settings") & filters.user(ADMIN))
async def settings_cmd(bot, msg):
    cfg = settings_store.get()
    text, markup = render_settings_panel(cfg)
    await msg.reply_text(text=text, reply_markup=markup, disable_web_page_preview=True)


@Client.on_callback_query(filters.regex(r"^st_open$") & filters.user(ADMIN))
async def settings_open_cb(bot, query):
    await query.answer()
    text, markup = render_settings_panel(settings_store.get())
    await query.message.edit_text(text=text, reply_markup=markup, disable_web_page_preview=True)


@Client.on_callback_query(filters.regex(r"^st_send$") & filters.user(ADMIN))
async def settings_send_cb(bot, query):
    cfg = settings_store.get()
    updated = await settings_store.update(send_mode=_cycle(cfg["send_mode"], SEND_MODES))
    await query.answer(f"Send mode: {SEND_MODE_LABELS[updated['send_mode']]}")
    text, markup = render_settings_panel(updated)
    await query.message.edit_text(text=text, reply_markup=markup, disable_web_page_preview=True)


@Client.on_callback_query(filters.regex(r"^st_deliv$") & filters.user(ADMIN))
async def settings_deliv_cb(bot, query):
    cfg = settings_store.get()
    updated = await settings_store.update(
        delivery_mode=_cycle(cfg["delivery_mode"], DELIVERY_MODES)
    )
    await query.answer(f"Delivery: {DELIVERY_MODE_LABELS[updated['delivery_mode']]}")
    text, markup = render_settings_panel(updated)
    await query.message.edit_text(text=text, reply_markup=markup, disable_web_page_preview=True)


@Client.on_callback_query(filters.regex(r"^st_thumb$") & filters.user(ADMIN))
async def settings_thumb_cb(bot, query):
    cfg = settings_store.get()
    updated = await settings_store.update(thumb_mode=_cycle(cfg["thumb_mode"], THUMB_MODES))
    await query.answer(f"Thumbnail: {THUMB_MODE_LABELS[updated['thumb_mode']]}")
    text, markup = render_settings_panel(updated)
    await query.message.edit_text(text=text, reply_markup=markup, disable_web_page_preview=True)


@Client.on_callback_query(filters.regex(r"^st_auto$") & filters.user(ADMIN))
async def settings_auto_cb(bot, query):
    cfg = settings_store.get()
    updated = await settings_store.update(auto_search=not cfg["auto_search"])
    await query.answer(f"Auto search: {'ON' if updated['auto_search'] else 'OFF'}")
    text, markup = render_settings_panel(updated)
    await query.message.edit_text(text=text, reply_markup=markup, disable_web_page_preview=True)


@Client.on_callback_query(filters.regex(r"^st_rst$") & filters.user(ADMIN))
async def settings_reset_cb(bot, query):
    updated = await settings_store.reset()
    await query.answer("Settings reset to defaults.")
    text, markup = render_settings_panel(updated)
    await query.message.edit_text(text=text, reply_markup=markup, disable_web_page_preview=True)


@Client.on_callback_query(filters.regex(r"^st_chan$") & filters.user(ADMIN))
async def settings_channel_cb(bot, query):
    PENDING_INPUT[ADMIN] = ("set_channel", str(query.message.id))
    await query.answer()
    await query.message.reply_text(
        "Send your target **Channel ID** (e.g. `-1001234567890`), "
        "**forward any message** from that channel, send `clear` to remove it, "
        "or send `/cancel` to abort.\n\n"
        "Make sure this bot is an **admin** in the channel."
    )


@Client.on_callback_query(filters.regex(r"^st_mtpl$") & filters.user(ADMIN))
async def settings_movie_tpl_cb(bot, query):
    PENDING_INPUT[ADMIN] = ("set_movie_tpl", str(query.message.id))
    await query.answer()
    await query.message.reply_text(
        "Send the new **Movie Filename Template** (or `default` / `/cancel`).\n\n"
        f"Example: `{{title}} ({{year}}) {{quality}} {{source}}{{ext}}`\n"
        f"Placeholders: {placeholder_hint()}"
    )


@Client.on_callback_query(filters.regex(r"^st_stpl$") & filters.user(ADMIN))
async def settings_series_tpl_cb(bot, query):
    PENDING_INPUT[ADMIN] = ("set_series_tpl", str(query.message.id))
    await query.answer()
    await query.message.reply_text(
        "Send the new **Series Filename Template** (or `default` / `/cancel`).\n\n"
        f"Example: `{{title}} ({{year}}) {{season_episode}} {{quality}} {{source}}{{ext}}`\n"
        f"Placeholders: {placeholder_hint()}"
    )


@Client.on_callback_query(filters.regex(r"^st_ctpl$") & filters.user(ADMIN))
async def settings_caption_tpl_cb(bot, query):
    PENDING_INPUT[ADMIN] = ("set_caption_tpl", str(query.message.id))
    await query.answer()
    await query.message.reply_text(
        "Send the new **Caption Template** (or `clear` / `/cancel`).\n\n"
        f"Example: `{{file_name}}\\n\\n💽 Size : {{file_size}}`\n"
        f"Placeholders: {placeholder_hint()}"
    )
