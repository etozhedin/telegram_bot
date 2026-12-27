import random
import re
from telegram import Update
from telegram.ext import ContextTypes
from telegram.constants import ChatAction

from src import database
from src.services.ai import DEFAULT_PROVIDER, generate_reply
from . import memory
from .basic import reply_long

HISTORY_LIMIT = 10
cherish_text = "if you🫵🏻 if you🫵🏻 if you🫵🏻 love me💖 or not🚫 gunggeumhae🤔 neoui🫵🏻 mam❤️gomineun😔 samchoman nan3️⃣ my way 🛣ne mameun💖 du beonjjae2️⃣ nae gagoga cheot beonjjae☝🏻jeoldae kkeutkkaji  jikyeo nae gamjeong💗"
magnetic_text ="you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 like it's magnetic🧲 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 super✨ 이끌림💫 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 like it's magnetic🧲 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 super✨ 이끌림💫"

async def clear_conversation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.chat_data.pop("history", None)
    await update.effective_message.reply_text("История диалога очищена.")


async def set_api_preference(update, context, api_type):
    database.set_provider(context.bot_data["db"], update.effective_chat.id, api_type)
    await update.effective_message.reply_text(f"Теперь отвечаю через {api_type.upper()}.")


async def openai_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await set_api_preference(update, context, 'openai')

async def deepseek_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await set_api_preference(update, context, 'deepseek')

async def check_api(update: Update, context: ContextTypes.DEFAULT_TYPE):
    provider = database.provider_for(context.bot_data["db"], update.effective_chat.id, DEFAULT_PROVIDER)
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

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    sender = update.effective_user
    if not sender:
        return
    reply = message.reply_to_message
    addressed = f"@{context.bot.username}".lower() in message.text.lower()
    if not addressed and not (reply and reply.from_user and reply.from_user.id == context.bot.id):
        return

    provider = database.provider_for(context.bot_data["db"], update.effective_chat.id, DEFAULT_PROVIDER)
    history = context.chat_data.get("history", [])
    question = {
        "role": "user",
        "content": message.text,
        "sender": {"name": sender.first_name or sender.username or "Unknown"},
    }
    key = memory.identity(update, context)
    profile = memory.describe(*key) if key else None
    original = re.sub(rf"@{re.escape(context.bot.username)}\b", "", message.text, flags=re.I).strip()
    learn = bool(key and memory.profile(*key)[0] and original
                 and not getattr(message, "forward_date", None) and not memory.PRIVATE.search(original))
    request = {**question, "profile": profile, "learn": learn}
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
    result = await generate_reply(context.bot_data["http"], provider, history + [request])
    if result is None:
        await message.reply_text("Не получилось получить ответ. Попробуй чуть позже.")
        return

    answer, changes = result
    await reply_long(message, answer)
    if key:
        memory.observe(*key, original, changes if learn else None)
    history.extend([{**question, "owner": sender.id},
                    {"role": "assistant", "content": answer, "owner": sender.id}])
    context.chat_data["history"] = history[-HISTORY_LIMIT:]
