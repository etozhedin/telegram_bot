from telegram import Update
from telegram.ext import ContextTypes

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("안녕하세요! 저는 ILLIT의 모카입니다. 무엇이든 물어보세요!~")

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Here are the available commands:\n"
        "/start - Start the bot\n"
        "/cherish - Cherish my love\n"
        "/magnetic - Magnetic\n"
        "/moka - Random Moka gif"
    )
