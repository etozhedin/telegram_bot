import json
import sqlite3
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def open_database(root=ROOT):
    directory = root / "data"
    directory.mkdir(mode=0o700, exist_ok=True)
    db = sqlite3.connect(directory / "bot.sqlite3")
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                migrate(db, root / "src" / "utils")
                version = 1
            if version == 1:
                db.execute("""CREATE TABLE memory (
                    chat_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    notes TEXT NOT NULL DEFAULT '[]',
                    turns INTEGER NOT NULL DEFAULT 0,
                    short INTEGER NOT NULL DEFAULT 0,
                    emoji INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (chat_id, user_id)
                ) STRICT""")
                version = 2
            if version == 2:
                db.execute("ALTER TABLE memory ADD COLUMN learned TEXT NOT NULL DEFAULT '[]'")
                db.execute("PRAGMA user_version = 3")
            elif version != 3:
                raise ValueError(f"Unsupported database version {version}")
        return db
    except Exception:
        db.close()
        raise


def migrate(db, folder):
    def read(name):
        path = folder / (name + ".json")
        if not path.exists():
            return {}
        return {int(k): v for k, v in json.loads(path.read_text()).items()}

    participants = read("pidors")
    scores = read("playerStats")
    counts = read("stats")
    dates = read("playDate")
    db.execute("""CREATE TABLE chats (
        chat_id INTEGER PRIMARY KEY,
        provider TEXT CHECK(provider IN ('deepseek','openai')),
        games INTEGER CHECK(games >= 0),
        last_played TEXT
    ) STRICT""")
    db.execute("""CREATE TABLE players (
        chat_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        registered INTEGER NOT NULL CHECK(registered IN (0,1)),
        wins INTEGER CHECK(wins >= 0),
        PRIMARY KEY (chat_id, user_id)
    ) STRICT""")
    for chat in participants.keys() | scores.keys() | counts.keys() | dates.keys():
        day = date.fromisoformat(dates[chat]).isoformat() if chat in dates else None
        db.execute("INSERT INTO chats(chat_id,games,last_played) VALUES(?,?,?)",
                   (chat, counts.get(chat), day))
        members = set(map(int, participants.get(chat, [])))
        wins = {int(k): v for k, v in scores.get(chat, {}).items()}
        db.executemany("INSERT INTO players VALUES(?,?,?,?)", [
            (chat, user, user in members, wins.get(user)) for user in members | wins.keys()
        ])


def provider_for(db, chat, default):
    row = db.execute("SELECT provider FROM chats WHERE chat_id=?", (chat,)).fetchone()
    return row[0] if row and row[0] else default


def set_provider(db, chat, provider):
    with db:
        db.execute("""INSERT INTO chats(chat_id,provider) VALUES(?,?)
                      ON CONFLICT(chat_id) DO UPDATE SET provider=excluded.provider""", (chat, provider))


def register_player(db, chat, user):
    with db:
        cursor = db.execute("""INSERT INTO players VALUES(?,?,1,0)
            ON CONFLICT(chat_id,user_id) DO UPDATE SET registered=1 WHERE registered=0""",
            (chat, user))
        return cursor.rowcount == 1


def participants(db, chat):
    return [row[0] for row in db.execute(
        "SELECT user_id FROM players WHERE chat_id=? AND registered=1", (chat,))]


def totals(db, chat):
    return db.execute("SELECT games,last_played FROM chats WHERE chat_id=?", (chat,)).fetchone() or (None, None)


def scores(db, chat):
    return db.execute("SELECT user_id,wins FROM players WHERE chat_id=? AND wins IS NOT NULL",
                      (chat,)).fetchall()


def record_game(db, chat, user, day):
    with db:
        result = db.execute("""INSERT INTO chats(chat_id,games,last_played) VALUES(?,1,?)
            ON CONFLICT(chat_id) DO UPDATE SET games=COALESCE(games,0)+1,
            last_played=excluded.last_played WHERE last_played IS NOT excluded.last_played""",
            (chat, day))
        if result.rowcount:
            winner = db.execute("""UPDATE players SET wins=COALESCE(wins,0)+1
                WHERE chat_id=? AND user_id=? AND registered=1""", (chat, user))
            if not winner.rowcount:
                raise ValueError("Winner is not registered")
