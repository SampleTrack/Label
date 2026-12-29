import os

from pyrogram import Client, filters

from config import ADMIN, DOWNLOAD_LOCATION, THUMBNAIL_PATH


@Client.on_message(filters.private & filters.photo & filters.user(ADMIN))
async def set_tumb(bot, msg):
    os.makedirs(DOWNLOAD_LOCATION, exist_ok=True)
    tmp_path = f"{THUMBNAIL_PATH}.tmp"
    try:
        saved = await bot.download_media(
            message=msg.photo.file_id,
            file_name=tmp_path,
        )
        if not saved or not os.path.isfile(saved):
            return await msg.reply_text("Failed to save thumbnail.")
        os.replace(saved, THUMBNAIL_PATH)
    except Exception as exc:
        if os.path.isfile(tmp_path):
            os.remove(tmp_path)
        return await msg.reply_text(f"Failed to save thumbnail: {exc}")

    return await msg.reply_text(
        "Your permanent thumbnail is saved in directory ✅\n"
        "If you change your server or recreate the app, send a photo again to reset your thumbnail ⚠️"
    )


@Client.on_message(filters.private & filters.command("view") & filters.user(ADMIN))
async def view_tumb(bot, msg):
    if not os.path.isfile(THUMBNAIL_PATH):
        return await msg.reply_text("You don't have any thumbnail saved.")
    try:
        await msg.reply_photo(photo=THUMBNAIL_PATH, caption="This is your current thumbnail.")
    except Exception as exc:
        print(f"Failed to send thumbnail: {exc}")
        return await msg.reply_text("Could not display your saved thumbnail.")


@Client.on_message(
    filters.private & filters.command(["del", "del_thumb"]) & filters.user(ADMIN)
)
async def del_tumb(bot, msg):
    if not os.path.isfile(THUMBNAIL_PATH):
        return await msg.reply_text("You don't have any thumbnail saved.")
    try:
        os.remove(THUMBNAIL_PATH)
    except FileNotFoundError:
        return await msg.reply_text("You don't have any thumbnail saved.")
    except Exception as exc:
        print(f"Failed to delete thumbnail: {exc}")
        return await msg.reply_text("Failed to delete thumbnail.")
    return await msg.reply_text("Your thumbnail was removed 🚫")
