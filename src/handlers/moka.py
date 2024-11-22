import random
from telegram import Update
from telegram.ext import ContextTypes
from src.services.openai_service import get_gpt_response
from telegram.constants import ChatAction
import asyncio

conversation_histories = {}
cherish_text = "if you🫵🏻 if you🫵🏻 if you🫵🏻 love me💖 or not🚫 gunggeumhae🤔 neoui🫵🏻 mam❤️gomineun😔 samchoman nan3️⃣ my way 🛣ne mameun💖 du beonjjae2️⃣ nae gagoga cheot beonjjae☝🏻jeoldae kkeutkkaji  jikyeo nae gamjeong💗"
magnetic_text ="you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 like it’s magnetic🧲 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 super✨ 이끌림💫 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 like it’s magnetic🧲 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 you🫵🏻 super✨ 이끌림💫"

async def clear_conversation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    conversation_histories[chat_id] = []  # Clear the history for this chat
    await update.message.reply_text("Conversation history has been cleared.")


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
    bot_username = context.bot.username.lower()
    chat_id = update.effective_chat.id

    if chat_id not in conversation_histories:
        conversation_histories[chat_id] = []

    message_text = update.message.text
    is_tagged = f"@{bot_username}" in message_text.lower()
    is_reply = (
        update.message.reply_to_message
        and update.message.reply_to_message.from_user.id == context.bot.id
    )

    if is_tagged or is_reply:
        conversation_histories[chat_id].append({"role": "user", "content": message_text})

        # Simulate typing
        await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
        await asyncio.sleep(2)

        # Get GPT response
        gpt_response = await get_gpt_response(conversation_histories[chat_id])
        await update.message.reply_text(gpt_response)

        conversation_histories[chat_id].append({"role": "assistant", "content": gpt_response})

        # Limit conversation history length
        if len(conversation_histories[chat_id]) > 10:
            conversation_histories[chat_id].pop(0)
