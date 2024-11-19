import random
import asyncio
import datetime
from telegram import Update
from telegram.ext import ContextTypes
import json
import os

# Placeholder for "пидор дня" logic and helper functions here
# Example functions: `register`, `pidor_day`, `pidor_count`
chat_participants = {}  # Format: {chat_id: set(user_ids)}
last_played_date = {}   # Format: {chat_id: last_played_date}
game_stats = {} # Format: {chat_id: games played(int)}
player_stats = {}

# Initialise directory variables for json files
pidorsDir = "./src/utils/pidors.json"
statsDir = "./src/utils/stats.json"
playDateDir = "./src/utils/playDate.json"
playerStatsDir = "./src/utils/playerStats.json"

# Default content for each JSON file
default_pidors = {}
default_stats = {}
default_play_date = {}
default_player_stats = {}

# Function to ensure the JSON files exist
def ensure_json_file(filepath, default_content):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)  # Ensure the directory exists
    if not os.path.exists(filepath):
        with open(filepath, 'w') as file:
            json.dump(default_content, file, indent=4)
            print(f"Created missing JSON file: {filepath}")

# Ensure all JSON files are initialized
ensure_json_file(pidorsDir, default_pidors)
ensure_json_file(statsDir, default_stats)
ensure_json_file(playDateDir, default_play_date)
ensure_json_file(playerStatsDir, default_player_stats)


try:
    with open(pidorsDir, 'r') as pidorFile:
        chat_participants_raw = json.load(pidorFile)
        chat_participants = {
            int(chat_id): set(map(int, user_ids))
            for chat_id, user_ids in chat_participants_raw.items()
        }
except (FileNotFoundError, json.JSONDecodeError):
    chat_participants = {}

try:
   with open(statsDir, 'r') as statsFile:
        game_stats_raw = json.load(statsFile)
        game_stats = {int(chat_id): games_played for chat_id, games_played in game_stats_raw.items()}
except (FileNotFoundError, json.JSONDecodeError):
    game_stats = {}

try:
    with open(playDateDir, 'r') as dayFile:
        last_played_date_raw = json.load(dayFile)
        last_played_date = {
            int(chat_id): datetime.datetime.strptime(date_str, "%Y-%m-%d").date()
            for chat_id, date_str in last_played_date_raw.items()
        }
except (FileNotFoundError, json.JSONDecodeError):
    last_played_date = {}

try:
    with open(playerStatsDir, 'r') as playerStatsFile:
        player_stats_raw = json.load(playerStatsFile)
        player_stats = {
            int(chat_id): {int(user_id): games_won for user_id, games_won in user_stats.items()}
            for chat_id, user_stats in player_stats_raw.items()
        }
except (FileNotFoundError, json.JSONDecodeError):
    player_stats = {}

async def register(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id
    user_id = update.message.from_user.id
    user_name = update.message.from_user.first_name

    # Initialize participants set and player stats for the chat if they don't exist
    if chat_id not in chat_participants:
        chat_participants[chat_id] = set()
    if chat_id not in player_stats:
        player_stats[chat_id] = {}

    # Check if the user is already registered
    if user_id in chat_participants[chat_id]:
        await update.message.reply_text(f"{user_name}, вы уже зарегистрированы для участия в игре! 🌟")
    else:
        chat_participants[chat_id].add(user_id)
        player_stats[chat_id][user_id] = 0  # Initialize the user's stats
        await update.message.reply_text(f"{user_name}, ты теперь участвуешь в игре! ✨")

        # Save changes to JSON
        with open(pidorsDir, 'w') as userFile:
            chat_participants_serializable = {
                chat_id: list(users) for chat_id, users in chat_participants.items()
            }
            json.dump(chat_participants_serializable, userFile, indent=4)

        with open(playerStatsDir, 'w') as playerStatsFile:
            json.dump(player_stats, playerStatsFile, indent=4)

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
    with open(playDateDir, 'w') as dayFile:
        json.dump(
            {chat_id: date_obj.strftime("%Y-%m-%d") for chat_id, date_obj in last_played_date.items()},
            dayFile,
            indent=4
        )

    if chat_id not in game_stats or not game_stats[chat_id]:
        game_stats[chat_id] = 0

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

    # Ensure pidor_counts is initialized
    if chat_id not in player_stats:
        player_stats[chat_id] = {}
    if pidor_id not in player_stats[chat_id]:
        player_stats[chat_id][pidor_id] = 0
    player_stats[chat_id][pidor_id] += 1

    with open(playerStatsDir, 'w') as playerStatsFile:
        json.dump(player_stats, playerStatsFile, indent=4)
    
    mention = f"[{pidor_name.user.first_name}](tg://user?id={pidor_id})"

    await context.bot.send_message(chat_id=chat_id, text=f"✨ Сегодняшний пидор дня: {mention}! Поздравляю~ 💖😹", parse_mode="Markdown")
   
   # Updating the json files
    last_played_date_serializable = {
    chat_id: date_obj.strftime("%Y-%m-%d")
    for chat_id, date_obj in last_played_date.items()
    }

    game_stats[chat_id] += 1

    with open(statsDir, 'w') as statsFile:
        json.dump(game_stats, statsFile, indent=4)

# Command to display each member's "пидор дня" count
async def pidor_count(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id

    # Ensure there are counts to display for this chat
    if chat_id not in player_stats or not player_stats[chat_id] or chat_id not in game_stats:
        await context.bot.send_message(chat_id=chat_id, text="Пока никто не становился пидором дня! 😊")
        return

    # Prepare the results message
    count_messages = ["📊 Статистика пидоров дня:"]
    for user_id, games_won in player_stats[chat_id].items():
        user = await context.bot.get_chat_member(chat_id, user_id)
        count_messages.append(f"{user.user.first_name}: {games_won} раз(а)")

    await update.message.reply_text("\n".join(count_messages)+f"\n\n📆 Последняя игра:{last_played_date[int(chat_id)]}\n\n#️⃣ Игр сыграно:{game_stats[int(chat_id)]}")
