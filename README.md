# Label

Simple personal-use Telegram file rename bot built with Pyrogram, based on [MrMKN/Simple-Rename-Bot](https://github.com/MrMKN/Simple-Rename-Bot) (MIT License).

> **Branch layout**
> - `main` — Exact unmodified copy of `MrMKN/Simple-Rename-Bot`
> - `fix/bugs-and-errors` — Bug audit ([`BUGS.md`](BUGS.md)) and fixes for crashes, leaks, security issues, and deployment quirks

## Environment Variables

| Variable | Required | Description |
| :--- | :--- | :--- |
| `API_ID` | Yes | Numeric API ID from https://my.telegram.org |
| `API_HASH` | Yes | API hash from https://my.telegram.org |
| `BOT_TOKEN` | Yes | Bot token from [@BotFather](https://t.me/BotFather) |
| `ADMIN` | Yes | Numeric Telegram user ID allowed to use the bot |
| `CAPTION` | No | Custom caption template supporting `{file_name}` and `{file_size}` |

## BotFather Commands

```text
start - Start the bot
rename - Reply to a file to rename it
view - View current custom thumbnail
del - Delete your custom thumbnail
```

Sending a photo directly saves it as your permanent custom thumbnail (until the server filesystem resets).

## Deployment

### Koyeb

Personal use, 1 worker process at a time:

[![Deploy to Koyeb](https://www.koyeb.com/static/images/deploy/button.svg)](https://app.koyeb.com/deploy?type=git&repository=github.com/SampleTrack/Label&env[BOT_TOKEN]&env[API_ID]&env[API_HASH]&env[ADMIN]&env[CAPTION]&run_command=python%20bot.py&branch=fix/bugs-and-errors&name=label)

### Heroku

[![Deploy](https://www.herokucdn.com/deploy/button.svg)](https://heroku.com/deploy?template=https://github.com/SampleTrack/Label)

### Docker

```bash
docker build -t label-bot .
docker run --rm -e API_ID=... -e API_HASH=... -e BOT_TOKEN=... -e ADMIN=... label-bot
```

## Credits

Original project by [MrMKN](https://github.com/MrMKN/Simple-Rename-Bot). See [`LICENSE`](LICENSE) for MIT license terms.
