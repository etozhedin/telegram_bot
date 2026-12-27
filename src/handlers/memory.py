import os
import json
import re
from telegram.error import TelegramError
from src.database import provider_for, add_note, list_notes
from src.services.ai import DEFAULT_PROVIDER


def consent(db, chat, user):
    provider = provider_for(db, chat, DEFAULT_PROVIDER)
    row = db.execute("SELECT enabled,approved_provider FROM memory WHERE chat_id=? AND user_id=?",
                     (chat, user)).fetchone()
    return bool(row[0] and row[1] == provider) if row else chat > 0


def activate(db, chat, user):
    with db:
        _activate(db, chat, user)


def _activate(db, chat, user):
    db.execute("""INSERT INTO memory(chat_id,user_id,approved_provider) VALUES(?,?,?)
        ON CONFLICT(chat_id,user_id) DO UPDATE SET enabled=1,approved_provider=excluded.approved_provider""",
        (chat, user, provider_for(db, chat, DEFAULT_PROVIDER)))


def identity(update, context):
    user = update.effective_user
    if not user or user.is_bot or not update.effective_chat or not update.effective_message or update.effective_message.sender_chat:
        return None
    return context.bot_data["db"], update.effective_chat.id, user.id


LABELS = {"interest": "Интерес", "preference": "Предпочтение", "joke": "Шутка"}
PRIVATE = re.compile(r"@|https?://|\d{5}|(?:\d[ ()+-]*){7}|\b(?:пин|pin)(?:\b|(?=\d))|парол|токен|password|api.key|secret", re.I)


ADDRESS = r"(?:зови|называй) меня [а-яёa-z]+(?:-[а-яёa-z]+)?"
PREFERENCE = re.compile(
    rf"(?:(?:привет|здравствуй|спасибо)[!, ]+)?(?:пожалуйста,? )?(?:я )?"
    rf"(?P<fact>{ADDRESS}|предпочитаю [\w-]+(?: [\w-]+){{0,4}})[!.]*", re.I
)


def merge(learned, changes, text):
    if not isinstance(changes, list) or PRIVATE.search(text):
        return learned
    explicit = PREFERENCE.fullmatch(text.strip())
    if explicit:
        if re.search(r"\b(?:или|ли|нет|если|но|потому|хотя|сегодня|завтра|вчера|сейчас|потом|"
                     r"позже|утром|вечером|временно|пока|не|ни)\b", text, re.I):
            return learned
        fact = explicit["fact"]

        def confirms(candidate):
            if not isinstance(candidate, dict) or candidate.get("kind") != "preference":
                return False
            phrase = candidate.get("quote")
            if not isinstance(phrase, str) or phrase not in text:
                return False
            match = PREFERENCE.fullmatch(phrase.strip())
            return match and match["fact"] == fact

        if changes and not any(confirms(candidate) for candidate in changes[:2]):
            return learned
        changes = [{"kind": "preference", "quote": fact}]
    for item in changes[:2]:
        if not isinstance(item, dict):
            continue
        kind, quote = item.get("kind"), item.get("quote")
        if not isinstance(kind, str) or kind not in LABELS or not isinstance(quote, str):
            continue
        quote = quote.strip()
        if not 3 <= len(quote) <= 100 or quote not in text or not quote.isprintable():
            continue
        if re.search(r'["«»“”?]|\b(?:сказал\w*|шучу|сарказм|якобы|он|она|они)\b', text, re.I):
            continue
        if not re.search(r"(?<!\w)" + re.escape(quote) + r"(?!\w)", text):
            continue
        if re.search(r"\b(?:не|ни|никогда|перестал\w*|not|never|don't)\b", text, re.I) and not re.search(r"\b(?:не|ни|никогда|перестал\w*|not|never|don't)\b", quote, re.I):
            continue
        if "!" in text and not (explicit and quote == explicit["fact"]):
            continue
        note = f"{LABELS[kind]} — {quote}"
        if any(note.casefold() == old.casefold() for old in learned):
            continue
        if kind == "preference" and explicit and quote == explicit["fact"] and re.fullmatch(ADDRESS, quote, re.I):
            prefix = LABELS[kind] + " — "
            learned = [n for n in learned if not (n.startswith(prefix) and re.fullmatch(ADDRESS, n[len(prefix):], re.I))]
            learned.append(note)
            continue
        previous = item.get("replaces")
        if previous is not None:
            if previous not in learned or not previous.startswith(LABELS[kind] + " — "):
                continue
            # A shared verb alone does not identify the preference being withdrawn.
            old_fact = previous.split(" — ", 1)[1].casefold().removeprefix("я ")
            new_fact = re.sub(r"^(?:я )?(?:больше )?не ", "", quote.casefold())
            if new_fact != quote.casefold() and new_fact == old_fact:
                learned = [body for body in learned if body != previous]
            else:
                # A new affirmative interest may coexist with an earlier one.
                if kind != "interest" or len(learned) >= 8 or re.search(r"\b(?:не|ни)\b", text, re.I):
                    continue
                words = old_fact.split()
                if len(words) < 3 or words[:2] != quote.casefold().split()[:2]:
                    continue
        learned.append(note)
    return learned[-8:]


def observe(db, chat, user, text, changes=None):
    if not consent(db, chat, user):
        return
    old = dict(list_notes(db, chat, user, "auto"))
    learned = merge(list(old.values()), changes, text)
    text = re.sub(r"@\w+", "", text).strip()
    if not text:
        return
    short = len(text) <= 60
    emoji = bool(re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", text))
    with db:
        for number, body in old.items():
            if body not in learned:
                db.execute("DELETE FROM memory_notes WHERE id=?", (number,))
        for body in learned:
            if body not in old.values():
                add_note(db, chat, user, "auto", body)
        _activate(db, chat, user)
        db.execute("""INSERT INTO memory(chat_id,user_id,turns,short,emoji) VALUES(?,?,1,?,?)
            ON CONFLICT(chat_id,user_id) DO UPDATE SET turns=turns+1,
            short=short+excluded.short, emoji=emoji+excluded.emoji WHERE enabled=1""",
            (chat, user, short, emoji))


def profile(db, chat, user):
    row = db.execute("SELECT turns,short,emoji FROM memory WHERE chat_id=? AND user_id=?",
                     (chat,user)).fetchone() or (0,0,0)
    def texts(source):
        return json.dumps([body for _,body in list_notes(db,chat,user,source)], ensure_ascii=False)
    return consent(db, chat, user), texts("manual"), *row, texts("auto")


def describe(db, chat, user):
    enabled, notes, turns, short, emoji, learned = profile(db, chat, user)
    notes = json.loads(notes)
    if not enabled or not (turns or notes or json.loads(learned)):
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
    if os.getenv("MOKA_COMPACT_PROFILE") == "1":
        return json.dumps({k:v for k,v in data.items() if v != []}, ensure_ascii=False, separators=(",", ":"))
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
        with db:
            _activate(db, chat, user)
            add_note(db, chat, user, "manual", note)
        reply = "Запомнила для этого чата. Заметка будет доступна выбранному ИИ. Удалить — /forget."
    await update.effective_message.reply_text(reply)


def clear_user(context, key, disabled):
    db, chat, user = key
    with db:
        db.execute("DELETE FROM memory_notes WHERE chat_id=? AND user_id=?", (chat,user))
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
        match = re.fullmatch(r"n([1-9]\d{0,17})", " ".join(context.args))
        if match:
            with db:
                deleted = db.execute("DELETE FROM memory_notes WHERE chat_id=? AND user_id=? AND id=?",
                                     (chat,user,int(match[1]))).rowcount
        reply = "Удалила заметку." if match and deleted else "Обнови /memory и укажи ID, например /forget n42."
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
        activate(*key)
        reply = f"Память включена для {provider_for(db, chat, DEFAULT_PROVIDER)}. В группе ответы видят все."
    elif context.args:
        reply = "Используй /memory, /memory on или /memory off."
    else:
        enabled, raw, turns, short, emoji, learned = profile(*key)
        if chat < 0:
            status = "включена" if enabled else "выключена"
            await update.effective_message.reply_text(f"Память {status}. Для передачи заметок текущему ИИ — /memory on.")
        if enabled or turns or json.loads(raw) or json.loads(learned):
            reply = f"Память в этом чате {'включена' if enabled else 'приостановлена'}. Сообщений с ответом — {turns}, коротких — {short}, с эмодзи — {emoji}."
            for source in ("manual", "auto"):
                for number, body in list_notes(*key, source):
                    reply += f"\nn{number}. {body}"
        else:
            reply = "Память выключена. Включить — /memory on."
        if chat < 0:
            try:
                await context.bot.send_message(user, reply, disable_web_page_preview=True)
            except TelegramError:
                await update.effective_message.reply_text("Открой личку со мной, нажми /start и повтори /memory в группе.")
            return
    await update.effective_message.reply_text(reply, disable_web_page_preview=True)
