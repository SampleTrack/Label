# Bug & Error Audit — `MrMKN/Simple-Rename-Bot` (`main`)

Audit of the unmodified upstream copy on `main` (commit `e8b5b0e`) and fixes applied on branch `fix/bugs-and-errors`.

## Summary

| Severity | Count | Status |
| :--- | ---: | :--- |
| Critical (crashes / disk leaks / broken features) | 8 | Fixed |
| High (security / authorization / flood / data corruption) | 5 | Fixed |
| Medium (edge cases / error handling / startup reliability) | 6 | Fixed |
| Low (typos / hygiene / deployment / docs) | 7 | Fixed / Noted |

---

## Critical

### 1. Missing `return` after non-media check (`main/rename.py:12-14`)
- **Problem:** When replying to a text message (no document, audio, or video), the handler sends the usage message and **falls through** to `getattr(reply, reply.media.value)`, crashing with `AttributeError: 'NoneType' object has no attribute 'value'`. Replying to an unsupported media type (photo, sticker, voice) also falls through.
- **Fix:** Check `og_media = reply.document or reply.audio or reply.video` directly and `return` immediately when missing.

### 2. Crash on files without embedded thumbnails (`main/rename.py:32`)
- **Problem:** `og_media.thumbs[0].file_id` crashes with `TypeError: 'NoneType' object is not subscriptable` or `IndexError: list index out of range` for files without thumbnails (common for `.zip`, `.pdf`, `.txt`, `.apk`, and audio without cover art).
- **Fix:** Guard with `elif og_media.thumbs:` and wrap thumbnail download in `try/except`, falling back to `og_thumbnail = None`.

### 3. `UnboundLocalError` leaks downloaded files when custom thumbnail is set (`main/rename.py:30-52`)
- **Problem:** When `DOWNLOAD_LOCATION` is non-empty, `file_thumb` is never initialized. At line 48, `if file_thumb:` raises `UnboundLocalError`, which is silently caught by bare `except:` on line 51 **before** line 50 `os.remove(downloaded)` runs — so renamed files stay on disk forever.
- **Fix:** Use a dedicated per-request temporary directory (`tempfile.mkdtemp(dir=TEMP_DIR)`) removed unconditionally in `finally:` via `shutil.rmtree(..., ignore_errors=True)`.

### 4. Stale module-level directory cache crashes thumbnail replacement (`main/thumbnail.py:5-15`)
- **Problem:** `dir = os.listdir(DOWNLOAD_LOCATION)` runs **once at import time** and is never updated. If `thumbnail.jpg` existed at startup, is deleted via `/del`, and the user later sends a new photo, `len(dir)` is still `1` and `os.remove(...)` crashes with `FileNotFoundError`. Also shadows Python's built-in `dir()`.
- **Fix:** Remove the module-level list, download to `thumbnail.jpg.tmp`, and atomically swap into place with `os.replace()` (so failed downloads never destroy the previous thumbnail).

### 5. `ZeroDivisionError` in progress bar (`main/utils.py:12-15`)
- **Problem:** Fast/small transfers can invoke `progress_message` with `now == start` (`diff == 0.0`), `total == 0`, or `current == 0` (`speed == 0`), causing `ZeroDivisionError` on `current * 100 / total`, `current / diff`, or `(total - current) / speed`.
- **Fix:** Clamp `diff = max(now - start, 1e-6)`, guard `total > 0` and `speed > 0`, and clamp percentage and bar segments to `[0, 100]` / `[0, 20]`.

### 6. `IndexError` in `humanbytes` (`main/utils.py:39-42`)
- **Problem:** Loop condition `i < len(units)` allows `i` to reach `len(units)` (`7`), raising `IndexError` on `units[i]` for values `>= 1024**7`. Also does not handle `None` or negative sizes.
- **Fix:** Use `i < len(units) - 1` and handle `None` and negative inputs cleanly.

### 7. Fake "Cancel" button (`main/utils.py:29`, `main/start_text.py:60-65`)
- **Problem:** The `"🚫 Cancel"` button uses `callback_data="del"`, which only deletes the status message. The download/upload continues running in the background while subsequent edits fail silently.
- **Fix:** Add task cancellation tracking (`register_task`, `request_cancel`, `is_cancelled`, `cleanup_task`), switch button to `callback_data="cancel_rename"` restricted to `ADMIN`, and call `client.stop_transmission()` inside `progress_message` with clean post-transfer cancellation checks.

### 8. Startup crash on unset/invalid env vars (`config.py:3-6`)
- **Problem:** `int(environ.get("API_ID", ""))` and `int(environ.get("ADMIN", ""))` immediately fail with cryptic `ValueError: invalid literal for int() with base 10: ''` when unset; `API_HASH` and `BOT_TOKEN` default to empty strings without validation.
- **Fix:** Add `_get_required_str()` and `_get_required_int()` with explicit `RuntimeError` messages naming the missing/invalid variable.

---

## High

### 9. Filename path traversal & invalid characters (`main/rename.py:15-18`)
- **Problem:** `new_name = msg.text.split(" ", 1)[1]` is not stripped or validated. Inputs containing `/`, `\`, `..`, `\x00`, or >255 UTF-8 bytes allow writing outside the intended directory or fail with OS errors.
- **Fix:** Use `msg.text.split(None, 1)` and validate with `_validate_filename()` (strips whitespace, rejects path separators, `.`, `..`, null bytes, and >255-byte names).

### 10. Non-admin access & unanchored callback regexes (`main/start_text.py:19-65`)
- **Problem:** None of the callback handlers (`start`, `help`, `about`, `closed`) enforce `filters.user(ADMIN)`, and regexes (`"start"`, `"help"`, `"about"`, `"del"`) match substrings instead of exact callback data. Callback queries are also never answered (`query.answer()`), leaving the Telegram spinner hanging.
- **Fix:** Add `filters.user(ADMIN)` to all callback handlers, anchor regexes (`^start$`, `^help$`, `^about$`, `^del$`, `^cancel_rename$`), and call `await query.answer()` on every callback.

### 11. Progress edit flood-wait spam (`main/utils.py:11, 31`)
- **Problem:** `round(diff % 10.00) == 0` stays `True` across an entire ~0.5s window every 10 seconds, triggering rapid repeated `message.edit()` calls and Telegram `FloodWait` errors (which were swallowed by bare `except:`).
- **Fix:** Track last-edit timestamp per `(chat_id, message_id)` with `EDIT_INTERVAL_SECONDS = 5.0` and honor `FloodWait.value` by backing off `_LAST_EDIT`.

### 12. Disk leak on download, upload, or caption errors (`main/rename.py:20-52`)
- **Problem:** Returning early on a `CAPTION.format(...)` error or upload failure leaves the downloaded file (and thumbnail) on disk; download failures have no error handler at all.
- **Fix:** Validate `CAPTION.format(...)` **before** downloading (since `og_media.file_size` is already known), wrap download/upload in `try/except`, and clean up the entire per-request temp directory in `finally:`.

### 13. Thumbnail existence check uses directory listing (`main/rename.py:30-39`)
- **Problem:** `if len(dir) == 0:` assumes any file inside `DOWNLOAD_LOCATION` means `thumbnail.jpg` exists; leftover downloads or `.gitkeep` break thumbnail lookup. Lines 35-39 also wrap a plain f-string in a dead `try/except`.
- **Fix:** Check `os.path.isfile(THUMBNAIL_PATH)` directly and keep temp downloads isolated in `DOWNLOAD_LOCATION/temp`.

---

## Medium

### 14. Import-time side effect & `stop()` signature (`bot.py:6-7, 24-30`)
- **Problem:** `os.makedirs` runs inside the `class Bot` body at import time without `exist_ok=True`; `super().stop()` discards `*args`; `bot.run()` runs at import time without `if __name__ == "__main__":`; `workers=100` is excessive for a single-admin personal bot.
- **Fix:** Move directory creation into `__init__`/`start` with `exist_ok=True`, clear stale `TEMP_DIR` files on startup, forward `*args, **kwargs` to `super().stop()`, guard the entrypoint, and reduce `workers` to `16`.

### 15. Bare `except:` clauses (`main/rename.py:51`, `main/start_text.py:64`, `main/utils.py:31`)
- **Problem:** Bare `except:` swallows `KeyboardInterrupt`, `SystemExit`, and unexpected bugs.
- **Fix:** Catch `MessageNotModified`, `FloodWait`, `FileNotFoundError`, or `Exception` specifically.

### 16. `TimeFormatter(0)` returns empty string & misleading ETA label (`main/utils.py:16, 45-55`)
- **Problem:** `estimated_total_time` adds `elapsed + remaining` (total duration) instead of showing ETA, and `TimeFormatter(0)` returns `""` (also fails on negative values).
- **Fix:** Display both `Elapsed` and `ETA`, clamp `milliseconds >= 0`, and return `"0s"` when empty.

### 17. Unhandled download/delete edge cases (`main/thumbnail.py:10-33`)
- **Problem:** `set_tumb` has no error handling around `download_media`, and `view_tumb`/`del_tumb` catch broad `Exception` instead of checking `os.path.isfile(THUMBNAIL_PATH)`.
- **Fix:** Explicit existence checks, atomic replacement, and `FileNotFoundError` handling.

### 18. Unquoted HTML `href` attributes (`main/start_text.py:21, 50-52`)
- **Problem:** Links use `<a href=https://...>` without quotes.
- **Fix:** Quote all `href="..."` attributes properly.

### 19. Missing `from_user` guard (`main/start_text.py:14`)
- **Problem:** `msg.from_user.id` assumes `msg.from_user` is never `None`.
- **Fix:** Check `if msg.from_user is None or msg.from_user.id != ADMIN:`.

---

## Low / Maintenance & Deployment Notes

### 20. Wildcard & unused imports, shadowed built-ins
- Fixed `from config import *` (`bot.py`), `from pyrogram.types import *` (`main/utils.py`), unused `enums` (`main/rename.py`), unused `os` (`main/utils.py`), and shadowing of `dir` (`main/rename.py`, `main/thumbnail.py`) and `help` (`main/start_text.py`).

### 21. Unpinned dependencies & casing (`requirements.txt`)
- Pinned `pyrogram==2.0.106` and `TgCrypto==1.2.5` (fixing `Tgcrypto` casing and stray blank whitespace line).
- **Note (deferred):** `pyrogram==2.0.106` is unmaintained on PyPI and targets Python 3.10 (matching `Dockerfile`). For Python 3.12+ or newer Telegram API layer features, consider migrating to an active fork such as `Kurigram` or `pyrofork` in a separate PR.

### 22. Docker image hygiene (`Dockerfile`, `.dockerignore`, `.gitignore`)
- Reordered `COPY requirements.txt` before `COPY .`, added `--no-cache-dir`, and added `.dockerignore`/`.gitignore` so `.git`, `.env`, `*.session`, `__pycache__`, and `DOWNLOADS/` are excluded.

### 23. Unused `env[THUMBNAIL]` in Koyeb deploy link (`README.md:17`)
- `README.md` passed `env[THUMBNAIL]` even though `config.py` never reads `THUMBNAIL`. Removed from the Koyeb link on this branch.

### 24. Typos in user-facing text & docs
- Fixed `"Trying to Downloading"`, `"Uploade Started"`, `"saved in dictionary"`, `"yur server"`, `"with replayed your file"`, `"replay with file"`, and added `/del_thumb` to `/help`.

### 25. `app.json` metadata cleanup
- Updated repo URL/name for `SampleTrack/Label`, cleaned trailing blank lines, and removed hardcoded third-party channel promo from default `CAPTION`.

### 26. Note on Pyrogram `send_document` vs `send_video`/`send_audio`
- Intentionally preserved: upstream always re-uploads renamed files via `send_document`. Switching to `send_video`/`send_audio` would change user-visible behavior and is left out of this bug-fix branch.
