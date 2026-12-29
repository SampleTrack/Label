import os
import shutil
import tempfile
import time

from pyrogram import Client, filters

from config import ADMIN, CAPTION, TEMP_DIR, THUMBNAIL_PATH
from main.utils import (
    cleanup_task,
    humanbytes,
    is_cancelled,
    progress_message,
    register_task,
    reset_progress,
)

USAGE_TEXT = (
    "Please reply to a document, video, or audio file with "
    "`/rename filename.ext` (e.g. `.mkv`, `.mp4`, or `.zip`)."
)


def _validate_filename(raw_name: str) -> str | None:
    name = raw_name.strip()
    if not name or name in {".", ".."}:
        return None
    if "/" in name or "\\" in name or "\x00" in name:
        return None
    if os.path.basename(name) != name:
        return None
    if len(name.encode("utf-8")) > 255:
        return None
    return name


@Client.on_message(filters.private & filters.command("rename") & filters.user(ADMIN))
async def rename_file(bot, msg):
    reply = msg.reply_to_message
    if not reply or not msg.text:
        return await msg.reply_text(USAGE_TEXT)

    parts = msg.text.split(None, 1)
    if len(parts) < 2:
        return await msg.reply_text(USAGE_TEXT)

    new_name = _validate_filename(parts[1])
    if not new_name:
        return await msg.reply_text(
            "Invalid filename. Provide a plain filename without path separators "
            "(`/`, `\\`) and under 255 UTF-8 bytes."
        )

    og_media = reply.document or reply.audio or reply.video
    if not og_media:
        return await msg.reply_text(USAGE_TEXT)

    filesize = humanbytes(og_media.file_size or 0)
    if CAPTION:
        try:
            cap = CAPTION.format(file_name=new_name, file_size=filesize)
        except Exception as exc:
            return await msg.reply_text(f"Your CAPTION format has an error: {exc}")
    else:
        cap = f"{new_name}\n\n💽 Size : {filesize}"

    os.makedirs(TEMP_DIR, exist_ok=True)
    job_dir = tempfile.mkdtemp(dir=TEMP_DIR)
    sts = await msg.reply_text("Trying to download...")
    register_task(sts.chat.id, sts.id)
    downloaded = None

    try:
        download_target = os.path.join(job_dir, new_name)
        c_time = time.time()
        try:
            downloaded = await reply.download(
                file_name=download_target,
                progress=progress_message,
                progress_args=("Download started...", sts, c_time, bot),
            )
        except Exception as exc:
            if is_cancelled(sts.chat.id, sts.id):
                return await sts.edit("❌ Cancelled.")
            return await sts.edit(f"Download error: {exc}")

        if is_cancelled(sts.chat.id, sts.id):
            return await sts.edit("❌ Cancelled.")
        if not downloaded or not os.path.isfile(downloaded):
            return await sts.edit("Download failed: no file was received.")

        og_thumbnail = None
        if os.path.isfile(THUMBNAIL_PATH):
            og_thumbnail = THUMBNAIL_PATH
        elif og_media.thumbs:
            try:
                thumb_target = os.path.join(job_dir, "thumb.jpg")
                downloaded_thumb = await bot.download_media(
                    og_media.thumbs[0].file_id, file_name=thumb_target
                )
                if downloaded_thumb and os.path.isfile(downloaded_thumb):
                    og_thumbnail = downloaded_thumb
            except Exception as exc:
                print(f"Thumbnail download failed: {exc}")
                og_thumbnail = None

        reset_progress(sts.chat.id, sts.id)
        await sts.edit("Trying to upload...")
        c_time = time.time()
        try:
            sent = await bot.send_document(
                msg.chat.id,
                document=downloaded,
                thumb=og_thumbnail,
                caption=cap,
                progress=progress_message,
                progress_args=("Upload started...", sts, c_time, bot),
            )
        except Exception as exc:
            if is_cancelled(sts.chat.id, sts.id):
                return await sts.edit("❌ Cancelled.")
            return await sts.edit(f"Upload error: {exc}")

        if is_cancelled(sts.chat.id, sts.id) or sent is None:
            return await sts.edit("❌ Cancelled.")

        await sts.delete()
    finally:
        cleanup_task(sts.chat.id, sts.id)
        shutil.rmtree(job_dir, ignore_errors=True)
