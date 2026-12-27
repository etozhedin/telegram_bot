from telegram.error import BadRequest
from .basic import reply_long
import random
import asyncio
import datetime
from telegram import Update
from telegram.ext import ContextTypes
from html import escape

from src import database


async def register(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id
    sender = update.message.from_user
    if getattr(update.message, "sender_chat", None) or not sender or getattr(sender, "is_bot", False):
        return
    user_id = sender.id
    user_name = sender.first_name

    if database.register_player(context.bot_data["db"], chat_id, user_id):
        await update.message.reply_text(f"{user_name}, ты теперь участвуешь в игре! ✨")
    else:
        await update.message.reply_text(f"{user_name}, вы уже зарегистрированы для участия в игре! 🌟")


async def member_name(bot, chat, user):
    try:
        member = await bot.get_chat_member(chat, user)
        return member.user.first_name
    except BadRequest:
        return None


async def pidor_day(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id
    db = context.bot_data["db"]
    current_date = datetime.date.today().isoformat()
    if database.totals(db, chat_id)[1] == current_date:
        await update.message.reply_text("Эта игра уже была проведена сегодня. Приходите завтра! 😊")
        return
    
    # Ensure there are participants in this chat
    participants = database.participants(db, chat_id)
    if not participants:
        await update.message.reply_text("Ой! Никто еще не зарегистрировался, нэ~ 😅")
        return
    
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
    pidor_id = database.reserve(db, chat_id, random.choice(participants), current_date)
    pidor_name = await member_name(context.bot, chat_id, pidor_id)

    mention = f'<a href="tg://user?id={pidor_id}">{escape(pidor_name)}</a>' if pidor_name else "Участник"
    await context.bot.send_message(
        chat_id=chat_id,
        text=f"✨ Сегодняшний пидор дня: {mention}! Поздравляю~ 💖😹",
        parse_mode="HTML",
    )

    database.record_game(db, chat_id, pidor_id, current_date)


async def pidor_count(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id

    db = context.bot_data["db"]
    games, last_played = database.totals(db, chat_id)
    scores = database.scores(db, chat_id)
    if not scores or games is None:
        await context.bot.send_message(chat_id=chat_id, text="Пока никто не становился пидором дня! 😊")
        return

    # Prepare the results message
    count_messages = ["📊 Статистика пидоров дня:"]
    for user_id, games_won in scores:
        name = await member_name(context.bot, chat_id, user_id)
        count_messages.append(f"{name or 'Участник'}: {games_won} раз(а)")

    await reply_long(update.message, "\n".join(count_messages)+f"\n\n📆 Последняя игра:{last_played or '—'}\n\n#️⃣ Игр сыграно:{games}")
