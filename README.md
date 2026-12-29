# Label

Personal-use Telegram file rename bot built with Pyrogram, based on [MrMKN/Simple-Rename-Bot](https://github.com/MrMKN/Simple-Rename-Bot) (MIT License).

> **Branch layout**
> - `main` — Exact unmodified copy of `MrMKN/Simple-Rename-Bot`
> - `web` (`v1.0.0`) — Bug audit ([`BUGS.md`](BUGS.md)) and fixes
> - `web-v1.1` (`v1.1.0`) — Smart movie/series metadata search with **TMDB 16:9 HD posters**, custom rename templates, `/settings` (Video / Docs / Ask, Direct / Manual channel delivery), and optional MongoDB persistence

## What's New in `v1.1.0` (`web-v1.1`)

1. **Smart Auto-Search & Rename:** Send or forward any movie/series file (or reply with `/smart`). The bot reads Telegram metadata (`file_name`, caption, resolution, duration, size) and extracts title, year, `SxxExx`, resolution (`240p`–`2160p`/`4K`), source (`WEB-DL`, `WEBRip`, `BluRay`, `CAMRip`, `HDTC`, etc.), codec, audio, and languages.
2. **16:9 HD Poster Confirmation Carousel:** Queries TMDB (`/search/multi`) and displays matches with crisp **1280×720 (16:9 HD)** backdrops (vertical-only posters are automatically framed onto a blurred 16:9 dark canvas). Flip through candidates with `Prev / Next`, select `This is it`, `Search Again`, enter a `Custom Name`, or fall back to the parsed name if `TMDB_API_KEY` is unset.
3. **Custom Rename & Caption Templates:** Configure movie and series templates in `/settings` (e.g. `{title} ({year}) {quality} {source}{ext}` or `{title} ({year}) {season_episode} {quality} {source}{ext}`), with empty optional fields collapsed automatically and an inline `Edit Filename` button before upload.
4. **Channel Delivery & Media Mode Settings (`/settings`):**
   - **Send As:** `Video` (streaming), `Document`, or `Ask every time`
   - **Channel Delivery:** `Direct to channel` or `Manual (Send button)` (uses `copy_message` — zero re-upload!)
   - **Thumbnail:** `TMDB 16:9 Poster` (auto-compressed `320×180` JPEG ≤ 200 KB), `Custom Thumbnail`, or `Original File Thumb`
   - **Auto Search on File:** `ON` / `OFF`
   - **Channel ID:** set by sending `-100...` or forwarding any message from your channel
5. **Persistence:** Uses MongoDB (`MONGO_URI`) when configured and automatically falls back to local `./DOWNLOADS/settings.json` if unset or unreachable.
6. **Lightweight Docker Image:** No `ffmpeg` required — metadata is parsed directly from Telegram attributes, filename, and caption.

## Environment Variables

| Variable | Required | Description |
| :--- | :--- | :--- |
| `API_ID` | Yes | Numeric API ID from https://my.telegram.org |
| `API_HASH` | Yes | API hash from https://my.telegram.org |
| `BOT_TOKEN` | Yes | Bot token from [@BotFather](https://t.me/BotFather) |
| `ADMIN` | Yes | Numeric Telegram user ID allowed to use the bot |
| `TMDB_API_KEY` | No | TMDB v3 API key or v4 Bearer Read Access Token for movie/series search & 16:9 HD posters |
| `CHANNEL_ID` | No | Default target channel ID (e.g. `-1001234567890`); bot must be admin in the channel |
| `MONGO_URI` | No | MongoDB connection URI for persistent `/settings` (falls back to `settings.json`) |
| `MONGO_DB` | No | MongoDB database name (default: `label_bot`) |
| `DEFAULT_MOVIE_TEMPLATE` | No | Default movie rename template (`{title} ({year}) {quality} {source}{ext}`) |
| `DEFAULT_SERIES_TEMPLATE` | No | Default series rename template (`{title} ({year}) {season_episode} {quality} {source}{ext}`) |
| `CAPTION` / `DEFAULT_CAPTION_TEMPLATE` | No | Optional caption template |

### Supported Template Placeholders

`{title}`, `{year}`, `{season}`, `{episode}`, `{season_episode}`, `{quality}`, `{source}`, `{codec}`, `{audio}`, `{language}`, `{extra}`, `{ext}`, `{file_name}`, `{file_size}`

## BotFather Commands

```text
start - Start the bot
settings - Configure Video/Docs/Ask, channel delivery, templates & thumbnail
smart - Reply to a file to search TMDB and rename
rename - Reply to a file for quick manual rename
view - View current custom thumbnail
del - Delete your custom thumbnail
```

Sending a photo directly saves it as your permanent custom thumbnail (until the server filesystem resets).

## Deployment

### Koyeb

Personal use, 1 worker process at a time:

[![Deploy to Koyeb](https://www.koyeb.com/static/images/deploy/button.svg)](https://app.koyeb.com/deploy?type=git&repository=github.com/SampleTrack/Label&env[BOT_TOKEN]&env[API_ID]&env[API_HASH]&env[ADMIN]&env[TMDB_API_KEY]&env[CHANNEL_ID]&env[MONGO_URI]&env[CAPTION]&run_command=python%20bot.py&branch=web-v1.1&name=label)

### Heroku

[![Deploy](https://www.herokucdn.com/deploy/button.svg)](https://heroku.com/deploy?template=https://github.com/SampleTrack/Label)

### Docker

```bash
docker build -t label-bot .
docker run --rm \
  -e API_ID=... -e API_HASH=... -e BOT_TOKEN=... -e ADMIN=... \
  -e TMDB_API_KEY=... -e CHANNEL_ID=... -e MONGO_URI=... \
  label-bot
```

## Credits

Original project by [MrMKN](https://github.com/MrMKN/Simple-Rename-Bot). See [`LICENSE`](LICENSE) for MIT license terms.
