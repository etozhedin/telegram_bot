import asyncio
import logging
import os
import sys
from weakref import WeakValueDictionary

import httpx
from dotenv import load_dotenv
from telegram.ext import Application, BaseUpdateProcessor, CommandHandler, MessageHandler, filters

from src.services.metrics import timing
from src import database
from src.handlers import basic, memory, moka, pidor
# from src.handlers import transcription  # Whisper is disabled on the low-memory VPS.


class ChatProcessor(BaseUpdateProcessor):
    """Preserve update order within each chat while other chats make progress."""

    def __init__(self):
        # PTB counts queued updates too. Limit active work only after the chat lock.
        super().__init__(max_concurrent_updates=sys.maxsize)
        self.active = asyncio.Semaphore(8)
        self.locks = WeakValueDictionary()

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    async def do_process_update(self, update, coroutine):
        try:
            chat = update.effective_chat
            lock = self.locks.setdefault(chat.id if chat else None, asyncio.Lock())
            with timing("chat_wait"):
                await lock.acquire()
            try:
                async with self.active:
                    await coroutine
            finally:
                lock.release()
        finally:
            # Cancellation while waiting leaves the handler coroutine unstarted.
            if asyncio.iscoroutine(coroutine):
                coroutine.close()


async def startup(application):
    application.bot_data["db"] = database.open_database(mode=os.getenv("DB_MODE", "existing"))
    application.bot_data["http"] = httpx.AsyncClient(timeout=httpx.Timeout(45, connect=10))


async def shutdown(application):
    db = application.bot_data.pop("db", None)
    if db is not None:
        db.close()
    client = application.bot_data.pop("http", None)
    if client:
        await client.aclose()


async def log_update_error(update, context):
    logging.error("Update failed (%s)", type(context.error).__name__)


def build_application(token):
    app = (
        Application.builder()
        .token(token)
        .connect_timeout(20)
        .read_timeout(100)
        .concurrent_updates(ChatProcessor())
        .post_init(startup)
        .post_shutdown(shutdown)
        .build()
    )
    app.add_error_handler(log_update_error)
    commands = {
        "start": basic.start,
        "help": basic.help_command,
        "cherish": moka.cherish,
        "magnetic": moka.magnetic,
        "moka": moka.moka,
        "openai": moka.openai_command,
        "deepseek": moka.deepseek_command,
        "check_api": moka.check_api,
        "memory": memory.show,
        "remember": memory.remember,
        "forget": memory.forget,
        "clear": moka.clear_conversation,
        "register": pidor.register,
        "pidorgame": pidor.pidor_day,
        "pidor_count": pidor.pidor_count,
        # "huh": transcription.transcribe_command,
        # "transcribe_command": transcription.transcribe_command,
    }
    for command, handler in commands.items():
        app.add_handler(CommandHandler(command, handler, filters=filters.UpdateType.MESSAGE))
    app.add_handler(MessageHandler(filters.UpdateType.MESSAGE & filters.TEXT & ~filters.COMMAND, moka.handle_message))
    # app.add_handler(MessageHandler(filters.VOICE, transcription.transcribe_voice))
    return app


def main():
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    load_dotenv()
    token = os.getenv("API_TOKEN")
    if not token:
        raise ValueError("API_TOKEN is required")
    build_application(token).run_polling()


if __name__ == "__main__":
    main()
