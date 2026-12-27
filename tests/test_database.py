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
