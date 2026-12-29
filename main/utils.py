import math
import time

from pyrogram.errors import FloodWait, MessageNotModified
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

PROGRESS_BAR = "\n\n📁 : {b} | {c}\n🚀 : {a}%\n⚡ : {d}/s\n⏱️ : {elapsed} | ETA: {eta}"
EDIT_INTERVAL_SECONDS = 5.0

_LAST_EDIT: dict[tuple[int, int], float] = {}
_CANCELLED: set[tuple[int, int]] = set()


def _task_key(chat_id: int, message_id: int) -> tuple[int, int]:
    return (chat_id, message_id)


def register_task(chat_id: int, message_id: int) -> None:
    key = _task_key(chat_id, message_id)
    _CANCELLED.discard(key)
    _LAST_EDIT.pop(key, None)


def request_cancel(chat_id: int, message_id: int) -> None:
    _CANCELLED.add(_task_key(chat_id, message_id))


def is_cancelled(chat_id: int, message_id: int) -> bool:
    return _task_key(chat_id, message_id) in _CANCELLED


def reset_progress(chat_id: int, message_id: int) -> None:
    _LAST_EDIT.pop(_task_key(chat_id, message_id), None)


def cleanup_task(chat_id: int, message_id: int) -> None:
    key = _task_key(chat_id, message_id)
    _CANCELLED.discard(key)
    _LAST_EDIT.pop(key, None)


async def progress_message(current, total, ud_type, message, start, client=None):
    key = _task_key(message.chat.id, message.id)
    if client is not None and key in _CANCELLED:
        client.stop_transmission()

    now = time.time()
    is_done = total > 0 and current >= total
    last_edit = _LAST_EDIT.get(key)
    if not is_done and last_edit is not None and (now - last_edit) < EDIT_INTERVAL_SECONDS:
        return

    diff = max(now - start, 1e-6)
    if total and total > 0:
        percentage = min(max((current * 100.0) / total, 0.0), 100.0)
        speed = current / diff
        remaining = max(total - current, 0)
        eta_ms = round(remaining / speed) * 1000 if speed > 0 else 0
        total_label = humanbytes(total)
    else:
        percentage = 0.0
        speed = current / diff
        eta_ms = 0
        total_label = "Unknown"

    elapsed_ms = round(max(now - start, 0.0)) * 1000
    elapsed_str = TimeFormatter(milliseconds=elapsed_ms)
    eta_str = TimeFormatter(milliseconds=eta_ms)

    filled = min(max(math.floor(percentage / 5), 0), 20)
    progress = "\n{0}{1}".format("⬢" * filled, "⬡" * (20 - filled))
    tmp = progress + PROGRESS_BAR.format(
        a=round(percentage, 2),
        b=humanbytes(current),
        c=total_label,
        d=humanbytes(speed),
        elapsed=elapsed_str,
        eta=eta_str,
    )

    _LAST_EDIT[key] = now
    try:
        buttons = [[InlineKeyboardButton("🚫 Cancel", callback_data="cancel_rename")]]
        await message.edit(
            text=f"{ud_type}\n{tmp}",
            reply_markup=InlineKeyboardMarkup(buttons),
        )
    except MessageNotModified:
        pass
    except FloodWait as exc:
        _LAST_EDIT[key] = now + float(getattr(exc, "value", EDIT_INTERVAL_SECONDS))
    except Exception:
        pass


def humanbytes(size) -> str:
    if size is None:
        return "0 Bytes"
    units = ["Bytes", "KB", "MB", "GB", "TB", "PB", "EB"]
    size = float(size)
    sign = "-" if size < 0 else ""
    size = abs(size)
    i = 0
    while size >= 1024.0 and i < len(units) - 1:
        i += 1
        size /= 1024.0
    return f"{sign}{size:.2f} {units[i]}"


def TimeFormatter(milliseconds: int) -> str:
    milliseconds = max(0, int(milliseconds))
    seconds, milliseconds = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    tmp = (
        (f"{days}d, " if days else "")
        + (f"{hours}h, " if hours else "")
        + (f"{minutes}m, " if minutes else "")
        + (f"{seconds}s, " if seconds else "")
        + (f"{milliseconds}ms, " if milliseconds else "")
    )
    return tmp[:-2] if tmp else "0s"
