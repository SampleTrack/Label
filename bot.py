import os
import shutil

from pyrogram import Client

from config import API_HASH, API_ID, BOT_TOKEN, BOT_VERSION, DOWNLOAD_LOCATION, TEMP_DIR
from main.settings import settings_store


class Bot(Client):
    def __init__(self):
        os.makedirs(DOWNLOAD_LOCATION, exist_ok=True)
        os.makedirs(TEMP_DIR, exist_ok=True)
        super().__init__(
            name="simple-renamer",
            api_id=API_ID,
            api_hash=API_HASH,
            bot_token=BOT_TOKEN,
            workers=16,
            plugins={"root": "main"},
            sleep_threshold=10,
        )

    async def start(self):
        os.makedirs(DOWNLOAD_LOCATION, exist_ok=True)
        # Clear leftover temporary downloads from any previous crash without touching thumbnail.jpg.
        shutil.rmtree(TEMP_DIR, ignore_errors=True)
        os.makedirs(TEMP_DIR, exist_ok=True)
        backend = await settings_store.initialize()
        await super().start()
        me = await self.get_me()
        print(f"{me.first_name} | @{me.username} v{BOT_VERSION} ({backend}) STARTED...")

    async def stop(self, *args, **kwargs):
        await super().stop(*args, **kwargs)
        print("Bot stopped.")


if __name__ == "__main__":
    bot = Bot()
    bot.run()
