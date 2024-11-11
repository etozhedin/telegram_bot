import random
import asyncio
import datetime
from telegram import Update
from telegram.ext import ContextTypes

# Placeholder for "пидор дня" logic and helper functions here
# Example functions: `register`, `pidor_day`, `pidor_count`
chat_participants = {}  # Format: {chat_id: set(user_ids)}
last_played_date = {}   # Format: {chat_id: last_played_date}
pidor_counts = {}

async def register(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id
    user_id = update.message.from_user.id
    user_name = update.message.from_user.first_name

    # Initialize participants set and pidor count for the chat if they don't exist
    if chat_id not in chat_participants:
        chat_participants[chat_id] = set()
    if chat_id not in pidor_counts:
        pidor_counts[chat_id] = {}

    # Check if the user is already registered
    if user_id in chat_participants[chat_id]:
        await update.message.reply_text(f"{user_name}, вы уже зарегистрированы для участия в игре! 🌟")
    else:
        chat_participants[chat_id].add(user_id)
        pidor_counts[chat_id][user_id] = 0  # Initialize pidor count for the user
        await update.message.reply_text(f"{user_name}, ты теперь участвуешь в игре! ✨")

# Command to play the "пидор дня" game
async def pidor_day(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id
    current_date = datetime.datetime.now().date()

    # Check if the game was already played today in this chat
    if chat_id in last_played_date and last_played_date[chat_id] == current_date:
        await update.message.reply_text("Эта игра уже была проведена сегодня. Приходите завтра! 😊")
        return

    # Ensure there are participants in this chat
    if chat_id not in chat_participants or not chat_participants[chat_id]:
        await update.message.reply_text("Ой! Никто еще не зарегистрировался, нэ~ 😅")
        return

    # Save the last played date as today for this chat
    last_played_date[chat_id] = current_date

    # Pools of possible messages for each step in the detection process, in Moka's style
    init_messages = [
        "Запускаем магический алгоритм... ✨",
        "Подготовка системы... почти готово! 🎶",
        "Секундочку, сейчас найдем... 💫",
        "Ммм... initializing... да-да, начинаем! 💖"
    ]
    search_messages = [
        "Поиск супер-кандидатов... 😸",
        "Сканируем всех, кто у нас есть... 💖",
        "Ищем среди всех красавчиков~ 😎",
        "Хммм... где же он, наш пидор дня? 😏"
    ]
    processing_messages = [
        "Почти нашли! Ой, подожди... 💫",
        "Анализируем данные, хихихи... 😆",
        "Проверяем, кто самый-самый сегодня~ 💖",
        "Фильтруем кандидатов, скоро узнаем! 😜"
    ]
    finalizing_messages = [
        "Последние штрихи... почти готово! 😏",
        "Ой, кажется, это сработало... 💥",
        "Финальные приготовления... ✨",
        "Результат скоро, сейчас-сейчас! 💫"
    ]
    result_messages = [
        "Та-да! Поиск завершен! 🎉",
        "Кандидат найден! Результат готов! 🌟",
        "Ура! Пидор дня выявлен! 💖",
        "Все получилось! Вот наш сегодняшний пидор дня! 🥳"
    ]

    # Select random messages from each pool
    selected_messages = [
        random.choice(init_messages),
        random.choice(search_messages),
        random.choice(processing_messages),
        random.choice(finalizing_messages),
        random.choice(result_messages)
    ]

    # Send the selected messages with delays
    for message in selected_messages:
        # await update.message.reply_text(message)
        await context.bot.send_message(chat_id=chat_id, text=message)

        await asyncio.sleep(1)  # Pause between messages

    # Randomly select the "пидор дня"
    pidor_id = random.choice(list(chat_participants[chat_id]))
    pidor_name = await context.bot.get_chat_member(update.effective_chat.id, pidor_id)

    # Increment the pidor count for the selected user
    pidor_counts[chat_id][pidor_id] += 1
    
    mention = f"[{pidor_name.user.first_name}](tg://user?id={pidor_id})"

    await context.bot.send_message(chat_id=chat_id, text=f"✨ Сегодняшний пидор дня: {mention}! Поздравляю~ 💖😹", parse_mode="Markdown")

# Command to display each member's "пидор дня" count
async def pidor_count(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id

    # Ensure there are counts to display for this chat
    if chat_id not in pidor_counts or not pidor_counts[chat_id]:
        # await update.message.reply_text("Пока никто не становился пидором дня! 😊")
        await context.bot.send_message(chat_id=chat_id, text=f"Пока никто не становился пидором дня! 😊")

        return

    # Prepare the results message
    count_messages = ["📊 Статистика пидоров дня:"]
    for user_id, count in pidor_counts[chat_id].items():
        user = await context.bot.get_chat_member(chat_id, user_id)
        count_messages.append(f"{user.user.first_name}: {count} раз(а)")

    await update.message.reply_text("\n".join(count_messages)) 