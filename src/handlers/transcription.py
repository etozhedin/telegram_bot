import asyncio
import logging
from tempfile import TemporaryDirectory

from telegram import Update
from telegram.ext import ContextTypes

from src.services.metrics import timing
from src.services.speech import transcribe
from .basic import reply_long


async def transcribe_voice(update: Update, context: ContextTypes.DEFAULT_TYPE, voice_message=None):
    message = update.effective_message
    voice = voice_message or message.voice
    if getattr(voice, "duration", 0) > 300 or (getattr(voice, "file_size", None) or 0) > 20 * 1024**2:
        await message.reply_text("Пришли голосовое до пяти минут и 20 МБ.")
        return
    # Admission happens before the first await in the single event loop.
    queue = context.bot_data if hasattr(context, "bot_data") else {}
    if queue.get("voices", 0) >= 2:
        await message.reply_text("Сейчас разбираю другие голосовые. Попробуй чуть позже.")
        return
    queue["voices"] = queue.get("voices", 0) + 1
    try:
        with TemporaryDirectory() as folder:
            audio = await context.bot.get_file(voice.file_id)
            path = await audio.download_to_drive(f"{folder}/voice.oga")
            with timing("voice"):
                job = asyncio.create_task(asyncio.to_thread(transcribe, str(path)))
                try:
                    text = await asyncio.shield(job)
                except asyncio.CancelledError:
                    await asyncio.gather(job, return_exceptions=True)
                    raise
    except Exception as error:
        logging.warning("Voice processing failed (%s)", type(error).__name__)
        text = ""
    finally:
        queue["voices"] -= 1
    await reply_long(message, text or "Не получилось разобрать голосовое.")


async def transcribe_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    reply = message.reply_to_message
    if not reply or not reply.voice:
        await message.reply_text("Отправь /huh в ответ на голосовое сообщение.")
        return
    await transcribe_voice(update, context, reply.voice)
