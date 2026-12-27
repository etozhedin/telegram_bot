from telegram import Update
from telegram.ext import ContextTypes

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("안녕하세요! 저는 ILLIT의 모카입니다. 무엇이든 물어보세요!~")

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Here are the available commands:\n"
        "/start - Start the bot\n"
        "/help - Show this help message\n"
        "/cherish - Cherish my love\n"
        "/magnetic - Magnetic\n"
        "/moka - Random Moka gif\n"
        "/openai - Use OpenAI API for responses\n"
        "/deepseek - Use Deepseek API for responses\n"
        "/check_api - Check which API is currently being used\n"
        "/clear - Clear conversation history\n\n"
        "В личке пиши напрямую. В группе упомяни меня или ответь мне.\n"
        "/register, /pidorgame, /pidor_count — игра и статистика\n"
        "/huh — расшифровать голосовое в ответе\n"
        "В группе включи память через /memory on. Список пришлю в личку.\n"
        "Из обращений ко мне я запоминаю интересы, предпочтения и местные шутки. "
        "Заметки доступны выбранному ИИ. В группе ответы видят все.\n"
        "/remember текст — запомнить факт или пожелание\n"
        "/memory — посмотреть свою память\n"
        "/forget n42 — удалить заметку по ID из лички\n"
        "/forget — удалить свою память\n"
        "/memory off — удалить и отключить память\n"
        "/memory on — включить память"
    )


async def reply_long(message, text):
    for start in range(0, len(text), 4096):
        await message.reply_text(text[start:start + 4096])
