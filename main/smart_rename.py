from dataclasses import dataclass, field
import os
import secrets
import shutil
import tempfile
import time

from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto

from config import (
    ADMIN,
    DEFAULT_MOVIE_TEMPLATE,
    DEFAULT_SERIES_TEMPLATE,
    TEMP_DIR,
    THUMBNAIL_PATH,
)
from main.parser import (
    ParsedMedia,
    format_caption,
    format_media_filename,
    parse_media_metadata,
    sanitize_filename,
    validate_template,
)
from main.settings import (
    DELIVERY_MODE_LABELS,
    PENDING_INPUT,
    SEND_MODE_LABELS,
    THUMB_MODE_LABELS,
    settings_store,
)
from main.tmdb import (
    MediaResult,
    TMDBError,
    download_16x9_poster,
    is_tmdb_configured,
    make_telegram_thumb,
    search_tmdb,
)
from main.utils import (
    TimeFormatter,
    cleanup_task,
    humanbytes,
    is_cancelled,
    progress_message,
    register_task,
    reset_progress,
)

SESSION_TTL_SECONDS = 2 * 60 * 60
MAX_CAPTION_LENGTH = 1000
_IGNORED_COMMANDS = [
    "start",
    "help",
    "about",
    "settings",
    "smart",
    "rename",
    "view",
    "del",
    "del_thumb",
]


@dataclass
class RenameSession:
    sid: str
    admin_id: int
    source_chat_id: int
    source_msg_id: int
    parsed: ParsedMedia
    job_dir: str
    results: list[MediaResult] = field(default_factory=list)
    index: int = 0
    poster_cache: dict[int, str] = field(default_factory=dict)
    selected_poster_path: str | None = None
    final_name: str = ""
    notice: str = ""
    prompt_chat_id: int | None = None
    prompt_msg_id: int | None = None
    created_at: float = field(default_factory=time.time)


SESSIONS: dict[str, RenameSession] = {}


def _cleanup_expired_sessions() -> None:
    now = time.time()
    expired = [sid for sid, sess in SESSIONS.items() if now - sess.created_at > SESSION_TTL_SECONDS]
    for sid in expired:
        _destroy_session(sid)


def _destroy_session(sid: str) -> None:
    sess = SESSIONS.pop(sid, None)
    if not sess:
        return
    shutil.rmtree(sess.job_dir, ignore_errors=True)
    for admin_id, pending in list(PENDING_INPUT.items()):
        if pending[1] == sid:
            PENDING_INPUT.pop(admin_id, None)


def _extract_media_object(msg):
    return msg.video or msg.document or msg.audio


def _build_parsed_from_message(msg) -> ParsedMedia | None:
    media = _extract_media_object(msg)
    if not media:
        return None
    file_name = getattr(media, "file_name", None)
    caption = msg.caption or ""
    width = getattr(media, "width", None)
    height = getattr(media, "height", None)
    duration = getattr(media, "duration", None)
    file_size = getattr(media, "file_size", None)
    mime_type = getattr(media, "mime_type", None)
    audio_title = getattr(media, "title", None)
    return parse_media_metadata(
        file_name=file_name,
        caption=caption,
        width=width,
        height=height,
        duration=duration,
        file_size=file_size,
        audio_title=audio_title,
        mime_type=mime_type,
    )


def _active_template(meta: ParsedMedia, cfg: dict) -> str:
    return cfg["series_template"] if meta.is_series else cfg["movie_template"]


def _format_candidate_caption(sess: RenameSession, cfg: dict) -> str:
    meta = sess.parsed
    detected_bits = []
    if meta.season_episode:
        detected_bits.append(meta.season_episode)
    if meta.quality:
        detected_bits.append(meta.quality)
    if meta.source:
        detected_bits.append(meta.source)
    if meta.codec:
        detected_bits.append(meta.codec)
    if meta.language:
        detected_bits.append(meta.language)
    detected_str = " · ".join(detected_bits) if detected_bits else "—"

    res_str = f"{meta.width}x{meta.height}" if meta.width and meta.height else "—"
    dur_str = TimeFormatter(meta.duration * 1000) if meta.duration else "—"
    size_str = humanbytes(meta.file_size or 0)

    if sess.results:
        item = sess.results[sess.index]
        preview_meta = ParsedMedia(**{**meta.__dict__, "title": item.title, "year": item.year or meta.year})
        if item.media_type == "tv" and meta.season_episode:
            preview_meta.is_series = True
        elif item.media_type == "movie" and not meta.season_episode:
            preview_meta.is_series = False
        preview_name = format_media_filename(_active_template(preview_meta, cfg), preview_meta)

        rating_str = f"⭐ {item.rating:.1f}/10" if item.rating else "⭐ N/A"
        year_str = f" ({item.year})" if item.year else ""
        header = (
            f"🎬 **{item.type_label} Match {sess.index + 1}/{len(sess.results)}**\n"
            f"**{item.title}{year_str}** · {rating_str}\n"
        )
        body = (
            f"\n**Detected:** `{detected_str}`\n"
            f"**Size:** `{size_str}` | **Res:** `{res_str}` | **Dur:** `{dur_str}`\n"
            f"**New Name:** `{preview_name}`"
        )
        overview = item.overview
        if overview:
            budget = MAX_CAPTION_LENGTH - len(header) - len(body) - 10
            if budget > 40:
                short_ov = overview if len(overview) <= budget else overview[: budget - 1].rstrip() + "…"
                return f"{header}\n{short_ov}\n{body}"
        return f"{header}{body}"

    preview_name = format_media_filename(_active_template(meta, cfg), meta)
    notice = f"\nℹ️ {sess.notice}\n" if sess.notice else ""
    return (
        f"📄 **No Poster Match Found**\n{notice}\n"
        f"**Parsed Title:** `{meta.title}`\n"
        f"**Year:** `{meta.year or '—'}`\n"
        f"**Detected:** `{detected_str}`\n"
        f"**Size:** `{size_str}` | **Res:** `{res_str}` | **Dur:** `{dur_str}`\n"
        f"**New Name:** `{preview_name}`"
    )


def _candidate_markup(sess: RenameSession) -> InlineKeyboardMarkup:
    sid = sess.sid
    rows: list[list[InlineKeyboardButton]] = []
    if sess.results:
        if len(sess.results) > 1:
            rows.append(
                [
                    InlineKeyboardButton("◀️ Prev", callback_data=f"sr_prev:{sid}"),
                    InlineKeyboardButton(
                        f"{sess.index + 1}/{len(sess.results)}",
                        callback_data="sr_noop",
                    ),
                    InlineKeyboardButton("Next ▶️", callback_data=f"sr_next:{sid}"),
                ]
            )
        rows.append([InlineKeyboardButton("✅ This is it", callback_data=f"sr_sel:{sid}")])
        rows.append(
            [
                InlineKeyboardButton("🔎 Search Again", callback_data=f"sr_srch:{sid}"),
                InlineKeyboardButton("✏️ Custom Name", callback_data=f"sr_cust:{sid}"),
            ]
        )
        rows.append(
            [
                InlineKeyboardButton("⏭ Use Parsed", callback_data=f"sr_pars:{sid}"),
                InlineKeyboardButton("❌ Cancel", callback_data=f"sr_x:{sid}"),
            ]
        )
    else:
        rows.append([InlineKeyboardButton("✅ Use Parsed Name", callback_data=f"sr_pars:{sid}")])
        rows.append(
            [
                InlineKeyboardButton("🔎 Search Again", callback_data=f"sr_srch:{sid}"),
                InlineKeyboardButton("✏️ Custom Name", callback_data=f"sr_cust:{sid}"),
            ]
        )
        rows.append([InlineKeyboardButton("❌ Cancel", callback_data=f"sr_x:{sid}")])
    return InlineKeyboardMarkup(rows)


def _confirm_text_and_markup(sess: RenameSession, cfg: dict) -> tuple[str, InlineKeyboardMarkup]:
    ch_label = f"`{cfg['channel_id']}`" if cfg["channel_id"] else "`Not set (sends here)`"
    delivery_label = DELIVERY_MODE_LABELS[cfg["delivery_mode"]]
    send_label = SEND_MODE_LABELS[cfg["send_mode"]]
    thumb_label = THUMB_MODE_LABELS[cfg["thumb_mode"]]

    text = (
        "✅ **Confirm Rename**\n\n"
        f"**Original:** `{sess.parsed.raw_name}`\n"
        f"**New Name:** `{sess.final_name}`\n"
        f"**Size:** `{humanbytes(sess.parsed.file_size or 0)}`\n"
        f"**Send As:** {send_label}\n"
        f"**Delivery:** {delivery_label} ({ch_label})\n"
        f"**Thumbnail:** {thumb_label}"
    )

    sid = sess.sid
    rows: list[list[InlineKeyboardButton]] = []
    if cfg["send_mode"] == "ask":
        rows.append(
            [
                InlineKeyboardButton("🎬 Send as Video", callback_data=f"sr_go:{sid}:v"),
                InlineKeyboardButton("📄 Send as Document", callback_data=f"sr_go:{sid}:d"),
            ]
        )
    elif cfg["send_mode"] == "video":
        rows.append([InlineKeyboardButton("🎬 Rename & Send Video", callback_data=f"sr_go:{sid}:v")])
    else:
        rows.append(
            [InlineKeyboardButton("📄 Rename & Send Document", callback_data=f"sr_go:{sid}:d")]
        )

    rows.append(
        [
            InlineKeyboardButton("✏️ Edit Filename", callback_data=f"sr_edit:{sid}"),
            InlineKeyboardButton("❌ Cancel", callback_data=f"sr_x:{sid}"),
        ]
    )
    return text, InlineKeyboardMarkup(rows)


async def _edit_prompt(message, text: str, markup: InlineKeyboardMarkup) -> None:
    if getattr(message, "photo", None):
        await message.edit_caption(caption=text, reply_markup=markup)
    else:
        await message.edit_text(
            text=text, reply_markup=markup, disable_web_page_preview=True
        )


async def _get_poster_for_index(sess: RenameSession, index: int) -> str | None:
    if index in sess.poster_cache and os.path.isfile(sess.poster_cache[index]):
        return sess.poster_cache[index]
    result = sess.results[index]
    out_path = os.path.join(sess.job_dir, f"poster_{index}.jpg")
    poster_path = await download_16x9_poster(result, out_path)
    if poster_path:
        sess.poster_cache[index] = poster_path
    return poster_path


async def _show_candidates(bot, sess: RenameSession, replace_message=None) -> None:
    cfg = settings_store.get()
    caption = _format_candidate_caption(sess, cfg)
    markup = _candidate_markup(sess)
    poster_path = await _get_poster_for_index(sess, sess.index) if sess.results else None

    if replace_message is not None:
        if poster_path and getattr(replace_message, "photo", None):
            await replace_message.edit_media(
                media=InputMediaPhoto(media=poster_path, caption=caption),
                reply_markup=markup,
            )
            sess.prompt_chat_id = replace_message.chat.id
            sess.prompt_msg_id = replace_message.id
            return
        if not poster_path and not getattr(replace_message, "photo", None):
            await replace_message.edit_text(
                text=caption, reply_markup=markup, disable_web_page_preview=True
            )
            sess.prompt_chat_id = replace_message.chat.id
            sess.prompt_msg_id = replace_message.id
            return
        try:
            await replace_message.delete()
        except Exception:
            pass

    if poster_path:
        sent = await bot.send_photo(
            chat_id=sess.admin_id,
            photo=poster_path,
            caption=caption,
            reply_markup=markup,
            reply_to_message_id=sess.source_msg_id,
        )
    else:
        sent = await bot.send_message(
            chat_id=sess.admin_id,
            text=caption,
            reply_markup=markup,
            disable_web_page_preview=True,
            reply_to_message_id=sess.source_msg_id,
        )
    sess.prompt_chat_id = sent.chat.id
    sess.prompt_msg_id = sent.id


async def _start_smart_session(bot, source_msg, status_msg=None) -> None:
    _cleanup_expired_sessions()
    parsed = _build_parsed_from_message(source_msg)
    if not parsed:
        return

    os.makedirs(TEMP_DIR, exist_ok=True)
    sid = secrets.token_hex(4)
    job_dir = tempfile.mkdtemp(dir=TEMP_DIR)
    sess = RenameSession(
        sid=sid,
        admin_id=ADMIN,
        source_chat_id=source_msg.chat.id,
        source_msg_id=source_msg.id,
        parsed=parsed,
        job_dir=job_dir,
    )
    SESSIONS[sid] = sess

    if status_msg is None:
        status_msg = await source_msg.reply_text(
            f"🔎 Analyzing `{parsed.raw_name}`...",
            quote=True,
        )

    if is_tmdb_configured():
        preferred_type = "tv" if parsed.is_series else "movie"
        try:
            sess.results = await search_tmdb(
                parsed.title,
                year=parsed.year or None,
                preferred_type=preferred_type,
            )
            if not sess.results:
                sess.notice = f"No TMDB matches found for `{parsed.title}`."
        except TMDBError as exc:
            sess.notice = str(exc)
    else:
        sess.notice = "`TMDB_API_KEY` is not set — showing parsed metadata."

    await _show_candidates(bot, sess, replace_message=status_msg)


async def _resolve_thumbnail(bot, sess: RenameSession, source_msg, thumb_mode: str) -> str | None:
    media = _extract_media_object(source_msg)

    async def _try_tmdb() -> str | None:
        if not sess.selected_poster_path:
            return None
        thumb_path = os.path.join(sess.job_dir, "tg_thumb.jpg")
        try:
            return make_telegram_thumb(sess.selected_poster_path, thumb_path)
        except Exception as exc:
            print(f"Failed to build TMDB thumbnail: {exc}")
            return None

    async def _try_custom() -> str | None:
        return THUMBNAIL_PATH if os.path.isfile(THUMBNAIL_PATH) else None

    async def _try_original() -> str | None:
        thumbs = getattr(media, "thumbs", None)
        if not thumbs:
            return None
        try:
            out = os.path.join(sess.job_dir, "orig_thumb.jpg")
            saved = await bot.download_media(thumbs[0].file_id, file_name=out)
            return saved if saved and os.path.isfile(saved) else None
        except Exception as exc:
            print(f"Original thumbnail download failed: {exc}")
            return None

    order_map = {
        "tmdb": (_try_tmdb, _try_custom, _try_original),
        "custom": (_try_custom, _try_original),
        "original": (_try_original,),
    }
    for loader in order_map.get(thumb_mode, (_try_custom, _try_original)):
        thumb = await loader()
        if thumb:
            return thumb
    return None


async def _execute_rename(bot, sess: RenameSession, send_as: str, trigger_msg) -> None:
    cfg = settings_store.get()
    source_msg = await bot.get_messages(sess.source_chat_id, sess.source_msg_id)
    media = _extract_media_object(source_msg) if source_msg else None
    if not media:
        _destroy_session(sess.sid)
        return await _edit_prompt(
            trigger_msg,
            "Source message could not be found (it may have been deleted).",
            InlineKeyboardMarkup([]),
        )

    final_name = sanitize_filename(sess.final_name, fallback_ext=sess.parsed.ext)
    filesize_str = humanbytes(sess.parsed.file_size or 0)
    try:
        caption = format_caption(cfg["caption_template"], sess.parsed, final_name, filesize_str)
    except Exception as exc:
        caption = f"{final_name}\n\n💽 Size : {filesize_str}"
        print(f"Caption template error ignored ({exc}); using default caption.")

    sts = await bot.send_message(
        chat_id=sess.admin_id,
        text="Trying to download...",
        reply_to_message_id=sess.source_msg_id,
    )
    register_task(sts.chat.id, sts.id)
    download_target = os.path.join(sess.job_dir, final_name)

    try:
        c_time = time.time()
        try:
            downloaded = await source_msg.download(
                file_name=download_target,
                progress=progress_message,
                progress_args=("Download started...", sts, c_time, bot),
            )
        except Exception as exc:
            if is_cancelled(sts.chat.id, sts.id):
                return await sts.edit_text("❌ Cancelled.")
            return await sts.edit_text(f"Download error: {exc}")

        if is_cancelled(sts.chat.id, sts.id):
            return await sts.edit_text("❌ Cancelled.")
        if not downloaded or not os.path.isfile(downloaded):
            return await sts.edit_text("Download failed: no file was received.")

        thumb = await _resolve_thumbnail(bot, sess, source_msg, cfg["thumb_mode"])

        channel_id = cfg["channel_id"]
        send_direct = cfg["delivery_mode"] == "direct" and bool(channel_id)
        target_chat_id = channel_id if send_direct else sess.admin_id
        missing_channel_note = cfg["delivery_mode"] == "direct" and not channel_id

        reset_progress(sts.chat.id, sts.id)
        dest_label = f"channel `{channel_id}`" if send_direct else "your chat"
        await sts.edit_text(f"Trying to upload to {dest_label}...")
        c_time = time.time()

        async def _upload(dest_chat: int, markup=None):
            if send_as == "video":
                return await bot.send_video(
                    chat_id=dest_chat,
                    video=downloaded,
                    file_name=final_name,
                    caption=caption,
                    duration=sess.parsed.duration or 0,
                    width=sess.parsed.width or 0,
                    height=sess.parsed.height or 0,
                    thumb=thumb,
                    supports_streaming=True,
                    reply_markup=markup,
                    progress=progress_message,
                    progress_args=("Upload started...", sts, c_time, bot),
                )
            return await bot.send_document(
                chat_id=dest_chat,
                document=downloaded,
                file_name=final_name,
                caption=caption,
                thumb=thumb,
                reply_markup=markup,
                progress=progress_message,
                progress_args=("Upload started...", sts, c_time, bot),
            )

        try:
            sent = await _upload(target_chat_id, markup=None)
        except Exception as exc:
            if is_cancelled(sts.chat.id, sts.id):
                return await sts.edit_text("❌ Cancelled.")
            if send_direct:
                return await sts.edit_text(
                    f"Channel upload error: {exc}\n"
                    "Make sure the bot is an admin with post permission in the channel."
                )
            return await sts.edit_text(f"Upload error: {exc}")

        if is_cancelled(sts.chat.id, sts.id) or sent is None:
            return await sts.edit_text("❌ Cancelled.")

        if send_direct:
            await sts.edit_text(
                f"✅ Renamed and sent to channel `{channel_id}`!\n`{final_name}`"
            )
        else:
            btn = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "📢 Send to Channel",
                            callback_data=f"sr_ch:{sent.chat.id}:{sent.id}",
                        )
                    ]
                ]
            )
            try:
                await sent.edit_reply_markup(reply_markup=btn)
            except Exception:
                pass
            if missing_channel_note:
                await sts.edit_text(
                    "✅ Renamed and sent here.\n"
                    "⚠️ Direct channel delivery is ON, but `CHANNEL_ID` is not set. "
                    "Configure it in /settings."
                )
            else:
                await sts.delete()

        # Remove the interactive confirmation prompt once finished to keep chat clean.
        try:
            await trigger_msg.delete()
        except Exception:
            pass
    finally:
        cleanup_task(sts.chat.id, sts.id)
        _destroy_session(sess.sid)


async def _handle_channel_input(msg) -> None:
    PENDING_INPUT.pop(ADMIN, None)
    fwd_chat = getattr(msg, "forward_from_chat", None)
    if fwd_chat is not None:
        updated = await settings_store.update(channel_id=int(fwd_chat.id))
        title = getattr(fwd_chat, "title", None) or str(updated["channel_id"])
        return await msg.reply_text(
            f"✅ Channel saved: **{title}** (`{updated['channel_id']}`)"
        )

    text = (msg.text or "").strip()
    if text.lower() == "clear":
        await settings_store.update(channel_id=None)
        return await msg.reply_text("✅ Target channel cleared.")

    try:
        ch_id = int(text)
    except ValueError:
        return await msg.reply_text(
            "Invalid Channel ID. Send a numeric ID like `-1001234567890`, "
            "forward a message from the channel, or send `clear`."
        )
    updated = await settings_store.update(channel_id=ch_id)
    await msg.reply_text(f"✅ Channel ID saved: `{updated['channel_id']}`")


async def _handle_pending_input(bot, msg) -> None:
    pending = PENDING_INPUT.get(ADMIN)
    if not pending:
        return
    kind, ref_id = pending
    text = (msg.text or "").strip()

    if text.lower() == "/cancel":
        PENDING_INPUT.pop(ADMIN, None)
        return await msg.reply_text("Cancelled.")

    if kind == "set_channel":
        return await _handle_channel_input(msg)

    if not msg.text:
        return

    if kind == "set_movie_tpl":
        PENDING_INPUT.pop(ADMIN, None)
        if text.lower() == "default":
            await settings_store.update(movie_template=DEFAULT_MOVIE_TEMPLATE)
            return await msg.reply_text(f"✅ Movie template reset to `{DEFAULT_MOVIE_TEMPLATE}`")
        ok, err = validate_template(text, require_non_empty=True)
        if not ok:
            return await msg.reply_text(f"❌ {err}")
        await settings_store.update(movie_template=text)
        return await msg.reply_text(f"✅ Movie template updated:\n`{text}`")

    if kind == "set_series_tpl":
        PENDING_INPUT.pop(ADMIN, None)
        if text.lower() == "default":
            await settings_store.update(series_template=DEFAULT_SERIES_TEMPLATE)
            return await msg.reply_text(f"✅ Series template reset to `{DEFAULT_SERIES_TEMPLATE}`")
        ok, err = validate_template(text, require_non_empty=True)
        if not ok:
            return await msg.reply_text(f"❌ {err}")
        await settings_store.update(series_template=text)
        return await msg.reply_text(f"✅ Series template updated:\n`{text}`")

    if kind == "set_caption_tpl":
        PENDING_INPUT.pop(ADMIN, None)
        if text.lower() == "clear":
            await settings_store.update(caption_template="")
            return await msg.reply_text("✅ Caption template reset to default.")
        ok, err = validate_template(text, require_non_empty=False)
        if not ok:
            return await msg.reply_text(f"❌ {err}")
        await settings_store.update(caption_template=text)
        return await msg.reply_text(f"✅ Caption template updated:\n`{text}`")

    sess = SESSIONS.get(ref_id)
    if not sess:
        PENDING_INPUT.pop(ADMIN, None)
        return await msg.reply_text("This rename session has expired. Please resend the file.")

    PENDING_INPUT.pop(ADMIN, None)
    if kind == "sr_search":
        if not is_tmdb_configured():
            return await msg.reply_text("`TMDB_API_KEY` is not set. Use Custom Name instead.")
        status = await msg.reply_text(f"🔎 Searching TMDB for `{text}`...")
        try:
            sess.results = await search_tmdb(
                text,
                year=None,
                preferred_type="tv" if sess.parsed.is_series else "movie",
            )
            sess.index = 0
            sess.poster_cache.clear()
            sess.notice = "" if sess.results else f"No TMDB matches found for `{text}`."
        except TMDBError as exc:
            sess.results = []
            sess.notice = str(exc)
        return await _show_candidates(bot, sess, replace_message=status)

    cfg = settings_store.get()
    if kind == "sr_custom_name":
        parsed_custom = parse_media_metadata(text, mime_type=None)
        sess.parsed.title = parsed_custom.title or text
        if parsed_custom.year:
            sess.parsed.year = parsed_custom.year
        sess.selected_poster_path = None
        sess.final_name = format_media_filename(_active_template(sess.parsed, cfg), sess.parsed)
        txt, markup = _confirm_text_and_markup(sess, cfg)
        return await msg.reply_text(text=txt, reply_markup=markup, disable_web_page_preview=True)

    if kind == "sr_edit_filename":
        sess.final_name = sanitize_filename(text, fallback_ext=sess.parsed.ext)
        txt, markup = _confirm_text_and_markup(sess, cfg)
        return await msg.reply_text(text=txt, reply_markup=markup, disable_web_page_preview=True)


@Client.on_message(filters.private & filters.command("smart") & filters.user(ADMIN))
async def smart_cmd(bot, msg):
    reply = msg.reply_to_message
    if not reply or not _extract_media_object(reply):
        return await msg.reply_text(
            "Reply to a video, document, or audio file with `/smart` to search and rename it."
        )
    await _start_smart_session(bot, reply)


@Client.on_message(
    filters.private & (filters.document | filters.video) & filters.user(ADMIN)
)
async def on_incoming_file(bot, msg):
    # If admin is forwarding a channel post to configure CHANNEL_ID, capture it instead of renaming.
    if PENDING_INPUT.get(ADMIN, (None, None))[0] == "set_channel":
        return await _handle_channel_input(msg)
    if not settings_store.get()["auto_search"]:
        return
    await _start_smart_session(bot, msg)


@Client.on_message(
    filters.private
    & filters.user(ADMIN)
    & ~filters.command(_IGNORED_COMMANDS),
    group=1,
)
async def on_pending_input(bot, msg):
    if ADMIN not in PENDING_INPUT:
        return
    # Avoid swallowing incoming document/video already handled by group 0.
    if (msg.document or msg.video) and PENDING_INPUT[ADMIN][0] != "set_channel":
        return
    await _handle_pending_input(bot, msg)


@Client.on_callback_query(filters.regex(r"^sr_noop$") & filters.user(ADMIN))
async def sr_noop_cb(bot, query):
    await query.answer()


@Client.on_callback_query(filters.regex(r"^sr_(?:prev|next):([0-9a-f]+)$") & filters.user(ADMIN))
async def sr_nav_cb(bot, query):
    action, sid = query.data.split(":", 1)
    sess = SESSIONS.get(sid)
    if not sess or not sess.results:
        return await query.answer("Session expired.", show_alert=True)
    delta = -1 if action == "sr_prev" else 1
    sess.index = (sess.index + delta) % len(sess.results)
    await query.answer()
    await _show_candidates(bot, sess, replace_message=query.message)


@Client.on_callback_query(filters.regex(r"^sr_sel:([0-9a-f]+)$") & filters.user(ADMIN))
async def sr_select_cb(bot, query):
    sid = query.data.split(":", 1)[1]
    sess = SESSIONS.get(sid)
    if not sess or not sess.results:
        return await query.answer("Session expired.", show_alert=True)

    item = sess.results[sess.index]
    sess.parsed.title = item.title
    if item.year:
        sess.parsed.year = item.year
    if item.media_type == "tv" and sess.parsed.season_episode:
        sess.parsed.is_series = True
    elif item.media_type == "movie" and not sess.parsed.season_episode:
        sess.parsed.is_series = False
    sess.selected_poster_path = await _get_poster_for_index(sess, sess.index)

    cfg = settings_store.get()
    sess.final_name = format_media_filename(_active_template(sess.parsed, cfg), sess.parsed)
    await query.answer("Selected!")
    text, markup = _confirm_text_and_markup(sess, cfg)
    await _edit_prompt(query.message, text, markup)


@Client.on_callback_query(filters.regex(r"^sr_pars:([0-9a-f]+)$") & filters.user(ADMIN))
async def sr_use_parsed_cb(bot, query):
    sid = query.data.split(":", 1)[1]
    sess = SESSIONS.get(sid)
    if not sess:
        return await query.answer("Session expired.", show_alert=True)

    sess.selected_poster_path = None
    cfg = settings_store.get()
    sess.final_name = format_media_filename(_active_template(sess.parsed, cfg), sess.parsed)
    await query.answer()
    text, markup = _confirm_text_and_markup(sess, cfg)
    await _edit_prompt(query.message, text, markup)


@Client.on_callback_query(filters.regex(r"^sr_srch:([0-9a-f]+)$") & filters.user(ADMIN))
async def sr_search_again_cb(bot, query):
    sid = query.data.split(":", 1)[1]
    if sid not in SESSIONS:
        return await query.answer("Session expired.", show_alert=True)
    PENDING_INPUT[ADMIN] = ("sr_search", sid)
    await query.answer()
    await query.message.reply_text(
        "Send the Movie or Series name to search on TMDB (or `/cancel`)."
    )


@Client.on_callback_query(filters.regex(r"^sr_cust:([0-9a-f]+)$") & filters.user(ADMIN))
async def sr_custom_name_cb(bot, query):
    sid = query.data.split(":", 1)[1]
    if sid not in SESSIONS:
        return await query.answer("Session expired.", show_alert=True)
    PENDING_INPUT[ADMIN] = ("sr_custom_name", sid)
    await query.answer()
    await query.message.reply_text(
        "Send the Movie or Series name (optionally with year, e.g. `Inception 2010`), "
        "or `/cancel`."
    )


@Client.on_callback_query(filters.regex(r"^sr_edit:([0-9a-f]+)$") & filters.user(ADMIN))
async def sr_edit_filename_cb(bot, query):
    sid = query.data.split(":", 1)[1]
    sess = SESSIONS.get(sid)
    if not sess:
        return await query.answer("Session expired.", show_alert=True)
    PENDING_INPUT[ADMIN] = ("sr_edit_filename", sid)
    await query.answer()
    await query.message.reply_text(
        f"Send the exact final filename (current: `{sess.final_name}`), or `/cancel`."
    )


@Client.on_callback_query(filters.regex(r"^sr_go:([0-9a-f]+):([vd])$") & filters.user(ADMIN))
async def sr_execute_cb(bot, query):
    _, sid, mode_char = query.data.split(":")
    sess = SESSIONS.get(sid)
    if not sess:
        return await query.answer("Session expired.", show_alert=True)
    send_as = "video" if mode_char == "v" else "document"
    await query.answer(f"Renaming as {send_as}...")
    await _execute_rename(bot, sess, send_as, query.message)


@Client.on_callback_query(filters.regex(r"^sr_x:([0-9a-f]+)$") & filters.user(ADMIN))
async def sr_cancel_cb(bot, query):
    sid = query.data.split(":", 1)[1]
    _destroy_session(sid)
    await query.answer("Cancelled.")
    try:
        await query.message.delete()
    except Exception:
        pass


@Client.on_callback_query(
    filters.regex(r"^sr_ch:(-?\d+):(\d+)$") & filters.user(ADMIN)
)
async def sr_send_to_channel_cb(bot, query):
    _, from_chat_s, msg_id_s = query.data.split(":")
    channel_id = settings_store.get()["channel_id"]
    if not channel_id:
        return await query.answer(
            "CHANNEL_ID is not set! Configure it in /settings.", show_alert=True
        )
    try:
        await bot.copy_message(
            chat_id=channel_id,
            from_chat_id=int(from_chat_s),
            message_id=int(msg_id_s),
        )
    except Exception as exc:
        return await query.answer(f"Failed: {exc}", show_alert=True)

    await query.answer("Sent to channel!")
    try:
        await query.message.edit_reply_markup(
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("✅ Sent to Channel", callback_data="sr_noop")]]
            )
        )
    except Exception:
        pass
