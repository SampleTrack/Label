from pyrogram import Client, enums, filters
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from config import ADMIN, BOT_VERSION
from main.utils import request_cancel


def _start_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🤖 Bot Updates", url="https://t.me/mkn_bots_updates")],
            [
                InlineKeyboardButton("⚙️ Settings", callback_data="st_open"),
                InlineKeyboardButton("ℹ️ Help", callback_data="help"),
            ],
            [InlineKeyboardButton("📡 About", callback_data="about")],
        ]
    )


def _start_text(mention: str) -> str:
    return (
        f"Hi {mention}, I am a simple rename bot for personal use.\n"
        'This bot is originally made by <b><a href="https://github.com/MrMKN">MrMKN</a></b>.'
    )


@Client.on_message(filters.command("start") & filters.private)
async def start_cmd(bot, msg):
    if msg.from_user is None or msg.from_user.id != ADMIN:
        txt = "This is a personal-use bot 🙏. Want your own? 👇 Check the source code to deploy."
        btn = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "🤖 SOURCE CODE",
                        url="https://github.com/MrMKN/Simple-Rename-Bot",
                    )
                ],
                [
                    InlineKeyboardButton(
                        "🖥️ How To Deploy",
                        url="https://youtu.be/oc847WvOUaI",
                    )
                ],
            ]
        )
        return await msg.reply_text(
            text=txt,
            reply_markup=btn,
            disable_web_page_preview=True,
        )

    await msg.reply_text(
        text=_start_text(msg.from_user.mention),
        reply_markup=_start_markup(),
        disable_web_page_preview=True,
        parse_mode=enums.ParseMode.HTML,
    )


@Client.on_callback_query(filters.regex(r"^start$") & filters.user(ADMIN))
async def start_cb(bot, query):
    await query.answer()
    await query.message.edit(
        text=_start_text(query.from_user.mention),
        reply_markup=_start_markup(),
        disable_web_page_preview=True,
        parse_mode=enums.ParseMode.HTML,
    )


@Client.on_callback_query(filters.regex(r"^help$") & filters.user(ADMIN))
async def help_cb(bot, query):
    await query.answer()
    txt = (
        "**Smart Rename (Auto-Search + 16:9 HD Poster)**\n"
        "Just send/forward a movie or series file to the bot.\n"
        "The bot reads metadata/filename, searches TMDB, shows 16:9 HD poster(s) "
        "to pick the right title, renames using your template, and sends it as "
        "Video/Document directly to your channel or with a manual Send button.\n\n"
        "**Commands**\n"
        "/settings — Video/Docs/Ask, Direct/Manual channel, Channel ID, templates & thumb\n"
        "/smart — reply to a file to trigger TMDB search manually\n"
        "/rename `<new name>` — reply to a file for quick manual rename\n"
        "/view — see your current custom thumbnail\n"
        "/del or /del_thumb — delete your custom thumbnail\n\n"
        "Send a photo directly to save a permanent custom thumbnail."
    )
    button = [
        [
            InlineKeyboardButton("⚙️ Settings", callback_data="st_open"),
            InlineKeyboardButton("⬅️ Back", callback_data="start"),
        ],
        [InlineKeyboardButton("🚫 Close", callback_data="del")],
    ]
    await query.message.edit(
        text=txt,
        reply_markup=InlineKeyboardMarkup(button),
        disable_web_page_preview=True,
    )


@Client.on_callback_query(filters.regex(r"^about$") & filters.user(ADMIN))
async def about_cb(bot, query):
    await query.answer()
    me = await bot.get_me()
    masters = (
        '<a href="https://t.me/Mo_Tech_YT">MoTech</a> & '
        '<a href="https://t.me/venombotupdates">MhdRzn</a>'
    )
    source = '<a href="https://github.com/MrMKN/Simple-Rename-Bot">Click Here</a>'
    txt = (
        f"<b>Bot Name: {me.mention}\n"
        f"Version: <code>v{BOT_VERSION}</code>\n"
        'Developer: <a href="https://github.com/MrMKN">MrMKN</a>\n'
        'Bot Updates: <a href="https://t.me/mkn_bots_updates">Mᴋɴ Bᴏᴛᴢ™</a>\n'
        f"My Masters: {masters}\n"
        f"Source Code: {source}</b>"
    )
    button = [
        [
            InlineKeyboardButton("🚫 Close", callback_data="del"),
            InlineKeyboardButton("⬅️ Back", callback_data="start"),
        ]
    ]
    await query.message.edit(
        text=txt,
        reply_markup=InlineKeyboardMarkup(button),
        disable_web_page_preview=True,
        parse_mode=enums.ParseMode.HTML,
    )


@Client.on_callback_query(filters.regex(r"^cancel_rename$") & filters.user(ADMIN))
async def cancel_rename_cb(bot, query):
    request_cancel(query.message.chat.id, query.message.id)
    await query.answer("Cancelling...")
    try:
        await query.message.edit_text("Cancelling...")
    except Exception:
        pass


@Client.on_callback_query(filters.regex(r"^del$") & filters.user(ADMIN))
async def closed(bot, query):
    await query.answer()
    try:
        await query.message.delete()
    except Exception:
        return
