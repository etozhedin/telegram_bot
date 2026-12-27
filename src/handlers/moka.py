import sqlite3
import logging
import os
from telegram.error import TelegramError
import random
import re
from telegram import Update
from telegram.ext import ContextTypes
from telegram.constants import ChatAction

from src import database
from src.services.ai import DEFAULT_PROVIDER, generate_reply
from src.utils.greeting import trivial
from . import memory
from .basic import reply_long

HISTORY_LIMIT = 10
cherish_text = "if you🫵🏻 if you🫵🏻 if you🫵🏻 love me💖 or not🚫 gunggeumhae🤔 neoui🫵🏻 mam❤️gomineun😔 samchoman nan3️⃣ my way 🛣ne mameun💖 du beonjjae2️⃣ nae gagoga cheot beonjjae☝🏻jeoldae kkeutkkaji  jikyeo nae gamjeong💗"
magnetic_text ="you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 like it's magnetic🧲 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 super✨ 이끌림💫 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 like it's magnetic🧲 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 super✨ 이끌림💫"

async def clear_conversation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.chat_data.pop("history", None)
    await update.effective_message.reply_text("История диалога очищена.")


async def set_api_preference(update, context, api_type):
    chat = update.effective_chat.id
    db = context.bot_data["db"]
    if chat < 0:
        if not memory.identity(update, context):
            return
        try:
            member = await context.bot.get_chat_member(chat, update.effective_user.id)
        except TelegramError:
            await update.effective_message.reply_text("Не удалось проверить права.")
            return
        if member.status not in ("administrator", "creator"):
            await update.effective_message.reply_text("Сменить ИИ может администратор группы.")
            return
    if not os.getenv(f"{api_type.upper()}_API_KEY"):
        await update.effective_message.reply_text("Для этого ИИ нужен ключ API.")
        return
    if database.provider_for(db, chat, DEFAULT_PROVIDER) != api_type:
        database.set_provider(db, chat, api_type)
        context.chat_data.pop("history", None)
    await update.effective_message.reply_text(f"Теперь отвечаю через {api_type.upper()}. Чтобы передать ему свои заметки, используй /memory on.")


async def openai_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await set_api_preference(update, context, 'openai')

async def deepseek_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await set_api_preference(update, context, 'deepseek')

async def check_api(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        provider = database.provider_for(context.bot_data["db"], update.effective_chat.id, DEFAULT_PROVIDER)
    except sqlite3.Error:
        logging.warning("Provider lookup failed")
        await update.effective_message.reply_text("Не получилось проверить настройки чата.")
        return
    await update.effective_message.reply_text(f"Сейчас использую {provider.upper()}.")


async def cherish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await context.bot.send_message(chat_id=update.effective_chat.id, text=cherish_text)
    gif_url = 'https://media1.tenor.com/m/OZXGk8wnla4AAAAd/illit-cherish-my-love.gif'
    await context.bot.send_animation(chat_id=update.effective_chat.id, animation=gif_url)

async def magnetic(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await context.bot.send_message(chat_id=update.effective_chat.id, text=magnetic_text)
    gif_url ='https://media1.tenor.com/m/4sdFzSms8foAAAAd/illit-magnetic.gif'
    await context.bot.send_animation(chat_id=update.effective_chat.id, animation=gif_url)

async def moka(update: Update, context: ContextTypes.DEFAULT_TYPE):
    gifs =['https://media1.tenor.com/m/lTIZfnIPT_gAAAAd/moka-moka-pout.gif',
           'https://media1.tenor.com/m/2mfGlW9FnZ8AAAAd/foimka-fomoka.gif',
           'https://media1.tenor.com/m/kAlOqyBlHeoAAAAC/moka-illit.gif',
           'https://media1.tenor.com/m/2WOpF6Nsn1QAAAAC/foimka-illashes.gif',
           'https://media1.tenor.com/m/j09r-514E7AAAAAd/moka-sakai-moka.gif',
           'https://media1.tenor.com/m/ROnCRmsLmdQAAAAd/illiner-illiners.gif',]
    
    chosen_gif = random.choice(gifs)
    await context.bot.send_animation(chat_id=update.effective_chat.id, animation=chosen_gif)

def addressed_to_bot(message, bot, chat):
    if not message.text or message.text.startswith("/"):
        return False
    reply = message.reply_to_message
    return bool(chat > 0 or re.search(rf"(?<!\w)@{re.escape(bot.username)}\b", message.text, re.I)
                or (reply and reply.from_user and reply.from_user.id == bot.id))


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    sender = update.effective_user
    key = memory.identity(update, context)
    if not key or not addressed_to_bot(message, context.bot, update.effective_chat.id):
        return

    try:
        provider = database.provider_for(context.bot_data["db"], update.effective_chat.id, DEFAULT_PROVIDER)
    except sqlite3.Error:
        logging.warning("Provider lookup failed")
        await update.effective_message.reply_text("Не получилось проверить настройки чата.")
        return
    history = context.chat_data.get("history", [])
    question = {
        "role": "user",
        "content": message.text,
        "sender": {"name": sender.first_name or sender.username or "Unknown"},
    }
    try:
        allowed = memory.consent(*key)
        profile = memory.describe(*key) if allowed else None
    except (ValueError, TypeError, sqlite3.Error):
        allowed = False
        logging.warning("Invalid memory data")
        key = profile = None
    original = re.sub(rf"@{re.escape(context.bot.username)}\b", "", message.text, flags=re.I).strip()
    learn = bool(allowed and original
                 and not getattr(message, "forward_date", None) and not memory.PRIVATE.search(original))
    if os.getenv("MOKA_SKIP_GREETING", "1") == "1" and trivial(original):
        learn = False
    request = {**question, "profile": profile, "learn": learn}
    try:
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
    except TelegramError:
        logging.warning("Typing indicator failed")
    result = await generate_reply(context.bot_data["http"], provider, history + [request])
    if result is None:
        await message.reply_text("Не получилось получить ответ. Попробуй чуть позже.")
        return

    answer, changes = result
    try:
        await reply_long(message, answer)
    except TelegramError:
        logging.warning("Reply delivery failed")
        return
    if key and not getattr(message, "forward_date", None):
        try:
            memory.observe(*key, original, changes if learn else None)
        except sqlite3.Error:
            logging.warning("Memory write failed after delivery")
    history.extend([{**question, "owner": sender.id},
                    {"role": "assistant", "content": answer, "owner": sender.id}])
    context.chat_data["history"] = history[-HISTORY_LIMIT:]
