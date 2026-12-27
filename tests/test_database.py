import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from src import database as storage


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "src/utils"
        self.folder.mkdir(parents=True)
        for name, data in [("pidors", [1, 2]), ("playerStats", {"1": 4, "3": 0}),
                           ("stats", 5), ("playDate", "2024-12-18")]:
            (self.folder / f"{name}.json").write_text(json.dumps({"-7": data}))

    def test_migration_and_restart(self):
        with closing(storage.open_database(self.root)) as db:
            self.assertEqual(set(storage.participants(db, -7)), {1, 2})
            self.assertEqual(dict(storage.scores(db, -7)), {1: 4, 3: 0})
            self.assertEqual(storage.totals(db, -7), (5, "2024-12-18"))
            storage.set_provider(db, -7, "openai")
            for _ in range(2):
                storage.record_game(db, -7, 2, "2024-12-19")
        with closing(storage.open_database(self.root)) as db:
            self.assertEqual(storage.provider_for(db, -7, "deepseek"), "openai")
            self.assertEqual(storage.provider_for(db, -8, "deepseek"), "deepseek")
            self.assertEqual(storage.totals(db, -7), (6, "2024-12-19"))
            self.assertEqual(dict(storage.scores(db, -7)), {1: 4, 2: 1, 3: 0})
            with self.assertRaises(ValueError):
                storage.record_game(db, -7, 99, "2024-12-20")
            self.assertEqual(storage.totals(db, -7), (6, "2024-12-19"))

    def test_retry_invalid_import(self):
        path = self.folder / "playDate.json"
        path.write_text('{"-7":"bad"}')
        with self.assertRaises(ValueError):
            storage.open_database(self.root)
        path.write_text('{"-7":"2024-12-18"}')
        with closing(storage.open_database(self.root)) as db:
            self.assertEqual(storage.totals(db, -7), (5, "2024-12-18"))

    def test_partial_and_missing(self):
        (self.folder / "stats.json").unlink()
        with self.assertRaises(ValueError):
            storage.open_database(self.root)
        with self.assertRaises(ValueError):
            storage.open_database(self.root, mode="existing")

    def test_pending_restart(self):
        with closing(storage.open_database(self.root)) as db:
            storage.reserve(db,-7,1,"2025-01-01")
        with closing(storage.open_database(self.root)) as db:
            self.assertEqual(storage.reserve(db,-7,2,"2025-01-01"),1)
            storage.record_game(db,-7,1,"2025-01-01")
            storage.record_game(db,-7,1,"2025-01-01")
            self.assertEqual(storage.totals(db,-7)[0],6)

    def test_backups(self):
        import sqlite3
        for old in (1,2,3):
            folder = self.root / str(old)
            folder.mkdir()
            with closing(storage.open_database(folder)) as db:
                storage.set_provider(db, -5, "openai")
                db.execute("DROP TABLE draws")
                db.execute("DROP TABLE memory_notes")
                db.execute("ALTER TABLE memory DROP COLUMN approved_provider")
                if old < 3:
                    db.execute("ALTER TABLE memory DROP COLUMN learned")
                if old == 1:
                    db.execute("DROP TABLE memory")
                else:
                    db.execute("INSERT INTO memory(chat_id,user_id,notes) VALUES(-5,7,?)", (json.dumps(["тест"]),))
                db.execute(f"PRAGMA user_version={old}")
                db.commit()
            with closing(storage.open_database(folder,mode="existing")) as db:
                if old > 1:
                    self.assertEqual(storage.list_notes(db,-5,7,"manual"),[(1,"тест")])
                with closing(sqlite3.connect(folder/"copy.db")) as copy:
                    db.backup(copy)
                    self.assertEqual(copy.execute("pragma integrity_check").fetchone(),("ok",))
                    self.assertEqual(list(db.iterdump()),list(copy.iterdump()))

    def test_refuse_invalid_schema_before_start(self):
        import sqlite3
        folder = self.root / "data"
        folder.mkdir()
        path = folder / "bot.sqlite3"
        with closing(sqlite3.connect(path)) as db:
            for version, error in ((6, sqlite3.Error), (7, ValueError)):
                db.execute(f"PRAGMA user_version={version}")
                with self.assertRaises(error):
                    storage.open_database(self.root, "existing")
                self.assertEqual(db.execute("SELECT name FROM sqlite_master").fetchall(), [])
            db.execute("PRAGMA user_version=0")
        with closing(storage.open_database(self.root, "import")) as db:
            before = list(db.iterdump())
            for mode in ("new", "import"):
                with self.assertRaises(ValueError):
                    storage.open_database(self.root, mode)
                self.assertEqual(list(db.iterdump()), before)
            db.execute("ALTER TABLE draws DROP COLUMN confirmed")
            damaged = list(db.iterdump())
            with self.assertRaises(sqlite3.Error):
                storage.open_database(self.root, "existing")
            self.assertEqual(list(db.iterdump()), damaged)

    def test_import_bad_id_and_retry(self):
        import sqlite3
        path = self.folder / "pidors.json"
        for players in ('[null]', '[{}]', '[1,"1"]', '[1,1]', '[-1]', '[true]', '[1.0]', '[9223372036854775808]'):
            path.write_text('{"-7":' + players + '}')
            with self.assertRaises(ValueError):
                storage.open_database(self.root, "import")
            with closing(sqlite3.connect(self.root / "data/bot.sqlite3")) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (0,))
                self.assertEqual(db.execute("SELECT name FROM sqlite_master").fetchall(), [])
        path.write_text('{"-7":[1,"2"]}')
        with closing(storage.open_database(self.root, "import")) as db:
            self.assertEqual(set(storage.participants(db, -7)), {1, 2})
            self.assertEqual(dict(storage.scores(db, -7)), {1: 4, 3: 0})
