import asyncio
import logging
from tempfile import TemporaryDirectory

from telegram import Update
from telegram.ext import ContextTypes

from src.services.speech import transcribe
from .basic import reply_long


async def transcribe_voice(update: Update, context: ContextTypes.DEFAULT_TYPE, voice_message=None):
    message = update.effective_message
    voice = voice_message or message.voice
    try:
        with TemporaryDirectory() as folder:
            audio = await context.bot.get_file(voice.file_id)
            path = await audio.download_to_drive(f"{folder}/voice.oga")
            text = await asyncio.to_thread(transcribe, str(path))
    except Exception as error:
        logging.warning("Voice processing failed (%s)", type(error).__name__)
        text = ""
    await reply_long(message, text or "Не получилось разобрать голосовое.")


async def transcribe_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    reply = message.reply_to_message
    if not reply or not reply.voice:
        await message.reply_text("Отправь /huh в ответ на голосовое сообщение.")
        return
    await transcribe_voice(update, context, reply.voice)
