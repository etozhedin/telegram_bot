import json
import sqlite3
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def open_database(root=ROOT, mode="auto"):
    if mode not in ("existing", "import", "new", "auto"):
        raise ValueError("Unknown database mode")
    directory = root / "data"
    directory.mkdir(mode=0o700, exist_ok=True)
    path = directory / "bot.sqlite3"
    if mode == "existing" and not path.is_file():
        raise FileNotFoundError("Restore data/bot.sqlite3 before starting")
    db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True) if mode == "existing" else sqlite3.connect(path)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version and mode in ("new", "import"):
                raise ValueError("Already initialized, use existing")
            if version == 0:
                folder = root / "src" / "utils"
                files = [(folder / f"{name}.json").is_file() for name in ("pidors","playerStats","stats","playDate")]
                if mode == "existing" or (mode == "import" and not all(files)) or (any(files) and not all(files)):
                    raise ValueError("Check database and legacy JSON files")
                if mode not in ("auto", "import", "new") or (mode == "new" and any(files)):
                    raise ValueError("Invalid initialization mode")
                migrate(db, folder)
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
                version = 3
            if version == 3:
                db.execute("ALTER TABLE memory ADD COLUMN approved_provider TEXT CHECK(approved_provider IN ('openai','deepseek'))")
                version = 4
            if version == 4:
                db.execute("""CREATE TABLE memory_notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL, source TEXT NOT NULL, body TEXT NOT NULL
                ) STRICT""")
                db.execute("CREATE INDEX owner_notes ON memory_notes(chat_id,user_id,id)")
                for chat, user, manual, auto in db.execute("SELECT chat_id,user_id,notes,learned FROM memory"):
                    for source, raw in (("manual",manual), ("auto",auto)):
                        notes = json.loads(raw)
                        if not isinstance(notes, list) or not all(isinstance(n,str) for n in notes):
                            raise ValueError("Invalid memory")
                        for note in notes:
                            add_note(db, chat, user, source, note)
                        if [n for _, n in list_notes(db, chat, user, source)] != notes:
                            raise ValueError("Migration mismatch")
                db.execute("UPDATE memory SET notes='[]',learned='[]'")
                version = 5
            if version == 5:
                db.execute("""CREATE TABLE draws(chat_id INTEGER, day TEXT, winner_id INTEGER NOT NULL,
                    confirmed INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(chat_id,day)) STRICT""")
                db.execute("PRAGMA user_version = 6")
            elif version != 6:
                raise ValueError(f"Unsupported database version {version}")
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for columns, table in [
                ("chat_id,provider,games,last_played", "chats"),
                ("chat_id,user_id,registered,wins", "players"),
                ("chat_id,user_id,enabled,approved_provider,turns,short,emoji", "memory"),
                ("id,chat_id,user_id,source,body", "memory_notes"),
                ("chat_id,day,winner_id,confirmed", "draws"),
            ]:
                if table not in tables:
                    raise sqlite3.DatabaseError(f"Missing table {table}")
                db.execute(f"SELECT {columns} FROM {table} LIMIT 0")
        return db
    except Exception:
        db.close()
        raise


def migrate(db, folder):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate JSON key")
        return result

    def identifier(value):
        if type(value) not in (str, int):
            raise ValueError("Invalid ID type")
        number = int(value)
        if str(number) != str(value) or not 0 < abs(number) < 2**63:
            raise ValueError("Invalid ID")
        return number

    def player_id(value):
        user = identifier(value)
        if user < 0:
            raise ValueError("Invalid user ID")
        return user

    def counter(value):
        if type(value) is not int or not 0 <= value < 2**63:
            raise ValueError("Invalid count")
        return value

    def read(name):
        path = folder / (name + ".json")
        if not path.exists():
            return {}
        data = json.loads(path.read_text(), object_pairs_hook=unique)
        if not isinstance(data, dict):
            raise ValueError("Expected chat mapping")
        return {identifier(k): v for k, v in data.items()}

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
        if not isinstance(participants.get(chat, []), list) or not isinstance(scores.get(chat, {}), dict):
            raise ValueError("Invalid players")
        if chat in counts:
            counter(counts[chat])
        if chat in dates and not isinstance(dates[chat], str):
            raise ValueError("Invalid game date")
        day = date.fromisoformat(dates[chat]).isoformat() if chat in dates else None
        db.execute("INSERT INTO chats(chat_id,games,last_played) VALUES(?,?,?)",
                   (chat, counts.get(chat), day))
        players = participants.get(chat, [])
        members = {player_id(user) for user in players}
        if len(members) != len(players):
            raise ValueError("Duplicate player ID")
        wins = {player_id(k): counter(v) for k, v in scores.get(chat, {}).items()}
        db.executemany("INSERT INTO players VALUES(?,?,?,?)", [
            (chat, user, user in members, wins.get(user)) for user in members | wins.keys()
        ])


def provider_for(db, chat, default):
    row = db.execute("SELECT provider FROM chats WHERE chat_id=?", (chat,)).fetchone()
    return row[0] if row and row[0] else default


def set_provider(db, chat, provider):
    with db:
        if provider_for(db, chat, "deepseek") != provider:
            db.execute("UPDATE memory SET approved_provider=NULL WHERE chat_id=?", (chat,))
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


def reserve(db, chat, user, day):
    with db:
        return reserve_winner(db, chat, user, day)


def reserve_winner(db, chat, user, day):
    db.execute("INSERT INTO draws(chat_id,day,winner_id) VALUES(?,?,?) ON CONFLICT DO NOTHING",
                   (chat,day,user))
    return db.execute("SELECT winner_id FROM draws WHERE chat_id=? AND day=?", (chat,day)).fetchone()[0]


def record_game(db, chat, user, day):
    with db:
        if user != reserve_winner(db, chat, user, day):
            raise ValueError("Unexpected winner")
        if not db.execute("UPDATE draws SET confirmed=1 WHERE chat_id=? AND day=? AND confirmed=0",
                          (chat,day)).rowcount:
            return
        result = db.execute("""INSERT INTO chats(chat_id,games,last_played) VALUES(?,1,?)
            ON CONFLICT(chat_id) DO UPDATE SET games=COALESCE(games,0)+1,
            last_played=excluded.last_played WHERE last_played IS NULL OR last_played < excluded.last_played""",
            (chat, day))
        if result.rowcount:
            winner = db.execute("""UPDATE players SET wins=COALESCE(wins,0)+1
                WHERE chat_id=? AND user_id=? AND registered=1""", (chat, user))
            if not winner.rowcount:
                raise ValueError("Winner is not registered")


def list_notes(db, chat, user, source):
    return db.execute("""SELECT id,body FROM memory_notes
        WHERE chat_id=? AND user_id=? AND source=? ORDER BY id""", (chat,user,source)).fetchall()


def add_note(db, chat, user, source, body):
    db.execute("INSERT INTO memory_notes(chat_id,user_id,source,body) VALUES(?,?,?,?)",
               (chat,user,source,body))
