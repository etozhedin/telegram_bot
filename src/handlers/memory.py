import json
import re


def identity(update, context):
    user = update.effective_user
    if not user or user.is_bot or update.effective_message.sender_chat:
        return None
    return context.bot_data["db"], update.effective_chat.id, user.id


LABELS = {"interest": "Интерес", "preference": "Предпочтение", "joke": "Шутка"}
PRIVATE = re.compile(r"@|https?://|\d{5}|(?:\d[ ()+-]*){7}|парол|токен|password|api.key|secret", re.I)


def merge(learned, changes, text):
    if not isinstance(changes, list) or PRIVATE.search(text):
        return learned
    for item in changes[:2]:
        if not isinstance(item, dict):
            continue
        kind, quote = item.get("kind"), item.get("quote")
        if not isinstance(kind, str) or kind not in LABELS or not isinstance(quote, str):
            continue
        quote = quote.strip()
        if not 3 <= len(quote) <= 100 or quote not in text or not quote.isprintable():
            continue
        note = f"{LABELS[kind]} — {quote}"
        if any(note.casefold() == old.casefold() for old in learned):
            continue
        previous = item.get("replaces")
        if previous in learned:
            learned.remove(previous)
        learned.append(note)
    return learned[-8:]


def observe(db, chat, user, text, changes=None):
    enabled, *_, learned = profile(db, chat, user)
    if not enabled:
        return
    learned = merge(json.loads(learned), changes, text)
    text = re.sub(r"@\w+", "", text).strip()
    if not text:
        return
    short = len(text) <= 60
    emoji = bool(re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", text))
    with db:
        db.execute("""INSERT INTO memory(chat_id,user_id,turns,short,emoji,learned) VALUES(?,?,1,?,?,?)
            ON CONFLICT(chat_id,user_id) DO UPDATE SET turns=turns+1,
            short=short+excluded.short, emoji=emoji+excluded.emoji, learned=excluded.learned WHERE enabled=1""",
            (chat, user, short, emoji, json.dumps(learned, ensure_ascii=False)))


def profile(db, chat, user):
    return db.execute("""SELECT enabled,notes,turns,short,emoji,learned FROM memory
        WHERE chat_id=? AND user_id=?""", (chat, user)).fetchone() or (1, "[]", 0, 0, 0, "[]")


def describe(db, chat, user):
    enabled, notes, turns, short, emoji, learned = profile(db, chat, user)
    notes = json.loads(notes)
    if not enabled or not (turns or notes):
        return None
    data = {"автоматически": json.loads(learned), "заметки": notes, "обменов сообщениями": turns}
    if turns >= 5:
        if short / turns >= .75:
            data["стиль"] = "обычно пишет коротко"
        elif short / turns <= .25:
            data["стиль"] = "обычно пишет развёрнуто"
        if emoji / turns >= .5:
            data["эмодзи"] = "часто использует"
        elif not emoji:
            data["эмодзи"] = "пока не использует"
    return json.dumps(data, ensure_ascii=False)


async def remember(update, context):
    key = identity(update, context)
    if not key:
        return
    db, chat, user = key
    enabled, raw, *_ = profile(*key)
    notes = json.loads(raw)
    note = " ".join(context.args).strip()
    if not enabled:
        reply = "Память выключена. Включить её можно командой /memory on."
    elif not 1 <= len(note) <= 200:
        reply = "Напиши до 200 символов. Например, /remember зови меня Дэн."
    elif note in notes:
        reply = "Я это уже помню."
    elif len(notes) >= 10:
        reply = "У тебя уже 10 заметок. Удали одну командой /forget номер."
    else:
        notes.append(note)
        with db:
            db.execute("""INSERT INTO memory(chat_id,user_id,notes) VALUES(?,?,?)
                ON CONFLICT(chat_id,user_id) DO UPDATE SET notes=excluded.notes""",
                (chat, user, json.dumps(notes, ensure_ascii=False)))
        reply = "Запомнила для этого чата. Заметка будет доступна выбранному ИИ. Удалить — /forget."
    await update.effective_message.reply_text(reply)


def clear_user(context, key, disabled):
    db, chat, user = key
    with db:
        db.execute("DELETE FROM memory WHERE chat_id=? AND user_id=?", (chat, user))
        if disabled:
            db.execute("INSERT INTO memory(chat_id,user_id,enabled) VALUES(?,?,0)", (chat, user))
    history = context.chat_data.get("history", [])
    context.chat_data["history"] = [m for m in history if m.get("owner") != user]


async def forget(update, context):
    key = identity(update, context)
    if not key:
        return
    db, chat, user = key
    enabled, raw, *_ = profile(*key)
    if not context.args:
        clear_user(context, key, not enabled)
        reply = "Удалила твою память в этом чате."
    else:
        notes = json.loads(raw)
        learned = json.loads(profile(*key)[-1])
        numbers = [str(i + 1) for i in range(len(notes) + len(learned))]
        if len(context.args) != 1 or context.args[0] not in numbers:
            reply = "Укажи номер заметки из /memory."
        else:
            index = int(context.args[0]) - 1
            if index < len(notes):
                notes.pop(index)
            else:
                learned.pop(index - len(notes))
            with db:
                db.execute("UPDATE memory SET notes=?, learned=? WHERE chat_id=? AND user_id=?",
                           (json.dumps(notes, ensure_ascii=False), json.dumps(learned, ensure_ascii=False), chat, user))
            reply = "Удалила заметку."
    await update.effective_message.reply_text(reply)


async def show(update, context):
    key = identity(update, context)
    if not key:
        return
    db, chat, user = key
    if context.args == ["off"]:
        clear_user(context, key, True)
        reply = "Удалила твою память и отключила её в этом чате."
    elif context.args == ["on"]:
        with db:
            db.execute("DELETE FROM memory WHERE chat_id=? AND user_id=? AND enabled=0", (chat, user))
        reply = "Память включена."
    elif context.args:
        reply = "Используй /memory, /memory on или /memory off."
    else:
        enabled, raw, turns, short, emoji, learned = profile(*key)
        if enabled:
            reply = f"Память в этом чате включена. Сообщений с ответом — {turns}, коротких — {short}, с эмодзи — {emoji}."
            notes = json.loads(raw)
            for i, note in enumerate(notes, 1):
                reply += f"\n{i}. {note}"
            if json.loads(learned):
                reply += "\nЗапомнила из разговоров"
                for i, note in enumerate(json.loads(learned), len(notes) + 1):
                    reply += f"\n{i}. {note}"
        else:
            reply = "Память выключена. Включить — /memory on."
    await update.effective_message.reply_text(reply, disable_web_page_preview=True)
