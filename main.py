from telegram.ext import Application, CommandHandler, MessageHandler, filters
from dotenv import load_dotenv
import os

from src.handlers.basic import start, help_command
from src.handlers.moka import cherish, clear_conversation, magnetic, moka, handle_message
from src.handlers.pidor import register, pidor_day, pidor_count
from src.handlers.transcription import transcribe_voice, transcribe_command

# Load environment variables from .env
load_dotenv()
API_TOKEN = os.getenv("API_TOKEN")
if not API_TOKEN:
    raise ValueError("API_TOKEN not found. Please check your .env file.")

def main():
    application = Application.builder().token(API_TOKEN).connect_timeout(20).read_timeout(100).build()

    # Add handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("cherish", cherish))
    application.add_handler(CommandHandler("magnetic", magnetic))
    application.add_handler(CommandHandler("moka", moka))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    application.add_handler(CommandHandler("register", register))
    application.add_handler(CommandHandler("pidorgame", pidor_day))
    application.add_handler(CommandHandler("pidor_count", pidor_count))
    application.add_handler(CommandHandler('huh', transcribe_command))    

    application.add_handler(MessageHandler(filters.VOICE, transcribe_voice))
    application.add_handler(CommandHandler("transcribe_command", help_command))
    application.add_handler(CommandHandler("clear", clear_conversation))

    application.run_polling()

if __name__ == '__main__':
    main()
