import asyncio
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, patch

import httpx
from telegram import Update, User
from telegram.error import BadRequest, TimedOut

import main
from src import database
from src.handlers import memory, moka, pidor
from src.utils import prompt, search
from src.utils.knowledge import FACTS


class Review(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = database.open_database(self.root, "new")
        self.addCleanup(self.db.close)
        self.key = self.db, 12, 12
        self.msg = Obj(text="привет!", sender_chat=None, reply_to_message=None, reply_text=AsyncMock())
        self.update = Obj(
            effective_message=self.msg,
            effective_chat=Obj(id=12),
            effective_user=Obj(id=12, first_name="A", is_bot=False),
        )
        self.ctx = Obj(
            bot_data={"db": self.db}, chat_data={}, bot=Obj(username="bot", send_chat_action=AsyncMock())
        )

    def test_schema(self):
        for mode in ("new", "import"):
            with self.assertRaises(ValueError):
                database.open_database(self.root, mode)
        self.db.execute("DROP TABLE players")
        with self.assertRaises(sqlite3.Error):
            database.open_database(self.root, "existing")

    def test_import(self):
        root = self.root / "legacy"
        folder = root / "src/utils"
        folder.mkdir(parents=True)
        for name in ("pidors", "playerStats", "stats", "playDate"):
            (folder / (name + ".json")).write_text("{}")
        for name, value in (
            ("pidors", '"123"'),
            ("playerStats", '{"1":3,"01":2}'),
            ("stats", "true"),
            ("playerStats", '{"1":2,"1":3}'),
        ):
            path = folder / (name + ".json")
            path.write_text('{"-1":' + value + "}")
            with self.assertRaises(ValueError):
                database.open_database(root, "import")
            path.write_text("{}")
        database.open_database(root, "import").close()

    def test_rollback(self):
        memory.observe(*self.key, "зови меня Дэн", [])
        old = database.list_notes(*self.key, "auto")
        original = memory.profile(*self.key)
        self.db.execute(
            "CREATE TRIGGER fail BEFORE UPDATE OF turns ON memory BEGIN SELECT RAISE(ABORT,'test'); END"
        )
        with self.assertRaises(sqlite3.Error):
            memory.observe(*self.key, "зови меня Саша", [])
        with closing(database.open_database(self.root, "existing")) as reopened:
            self.assertEqual(database.list_notes(reopened, 12, 12, "auto"), old)
            self.assertEqual(memory.profile(reopened, 12, 12), original)

    def test_preferences(self):
        old = ["Предпочтение — зови меня Дэн"]
        for text in (
            "зови меня завтра",
            "зови меня не",
            "Я предпочитаю сегодня чай",
            "Я предпочитаю пин 1234",
            "Я предпочитаю PIN-код 1234",
        ):
            for changes in ([], [{"kind": "preference", "quote": text}]):
                self.assertEqual(memory.merge(old.copy(), changes, text), old)
        for text, fact in (
            ("Привет, зови меня Саша!", "зови меня Саша"),
            ("Я предпочитаю чай!", "предпочитаю чай"),
        ):
            expected = memory.merge(old.copy(), [], text)
            self.assertIn("Предпочтение — " + fact, expected)
            for quote in (text, fact, fact + "!", text[:-1]):
                item = dict(kind="preference", quote=quote)
                self.assertEqual(memory.merge(old.copy(), [item], text), expected)

    def test_dispatch(self):
        app = main.build_application("123:test")
        app.bot._bot_user = User(123, "test", True, username="bot")
        for text in (
            "/forget",
            "/register",
            "привет",
            "/start",
            "/help",
            "/clear",
            "/openai",
            "/deepseek",
            "/moka",
        ):
            msg = dict(date=1, chat=dict(id=1, type="private"), message_id=1, text=text)
            if text.startswith("/"):
                msg["entities"] = [dict(type="bot_command", offset=0, length=len(text))]
            for event in ("message", "edited_message"):
                u = Update.de_json({"update_id": 1, event: msg}, app.bot)
                self.assertEqual(
                    sum(bool(h.check_update(u)) for h in app.handlers[0]), int(event == "message")
                )

    async def test_slots(self):
        processor = main.ChatProcessor()
        release = asyncio.Event()
        other = asyncio.Event()
        order = []

        async def work(i):
            order.append(i)
            if i == 0:
                await release.wait()
            if i == 8:
                other.set()

        tasks = [
            asyncio.create_task(processor.process_update(Obj(effective_chat=Obj(id=i // 8)), work(i)))
            for i in range(9)
        ]
        try:
            await asyncio.wait_for(other.wait(), 1)
        finally:
            release.set()
            await asyncio.gather(*tasks)
        self.assertEqual(order, [0, 8, 1, 2, 3, 4, 5, 6, 7])

    async def test_delivery(self):
        self.ctx.bot_data["http"] = None
        self.ctx.bot.send_chat_action.side_effect = TimedOut()
        with patch.object(moka, "generate_reply", return_value=("ok", [])) as ai:
            with patch.object(memory, "consent", side_effect=sqlite3.Error):
                await moka.handle_message(self.update, self.ctx)
                request = ai.await_args.args[-1][-1]
                self.assertFalse(request["learn"])
                self.assertIsNone(request["profile"])
            with patch.object(memory, "observe", side_effect=sqlite3.Error):
                await moka.handle_message(self.update, self.ctx)
            self.assertEqual(len(self.ctx.chat_data["history"]), 4)
            self.msg.reply_text.side_effect = TimedOut()
            with patch.object(memory, "observe") as observe:
                await moka.handle_message(self.update, self.ctx)
                observe.assert_not_called()
            self.assertEqual(len(self.ctx.chat_data["history"]), 4)

    async def test_transport(self):
        def respond(req):
            body = json.loads(req.content)
            self.assertEqual("response_format" in body, learn)
            self.assertEqual("memories" in body["messages"][0]["content"], learn)
            content = json.dumps({"reply": "ok", "memories": []}) if learn else "ok"
            return httpx.Response(
                200, json={"choices": [{"finish_reason": reason, "message": {"content": content}}]}
            )

        with (
            patch.dict(os.environ, OPENAI_API_KEY="test", DEEPSEEK_API_KEY="test"),
            patch("src.utils.prompt.search", return_value=[]),
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                self.ctx.bot_data["http"] = client
                for provider in ("openai", "deepseek"):
                    database.set_provider(self.db, 12, provider)
                    memory.activate(*self.key)
                    for flag in (None, "0", "1"):
                        with patch.dict(os.environ):
                            if flag is None:
                                os.environ.pop("MOKA_SKIP_GREETING", None)
                            else:
                                os.environ["MOKA_SKIP_GREETING"] = flag
                            for text in ("@bot привет!", "Привет, зови меня Дэн!"):
                                self.msg.text = text
                                learn = flag == "0" or "Дэн" in text
                                for reason in ("length", "content_filter", "stop"):
                                    self.ctx.chat_data.clear()
                                    await moka.handle_message(self.update, self.ctx)
                                    self.assertEqual(
                                        bool(self.ctx.chat_data.get("history")), reason == "stop"
                                    )
                    self.assertIn("Дэн", memory.describe(*self.key))

    async def test_member(self):
        bot = Obj(get_chat_member=AsyncMock(side_effect=BadRequest("missing")))
        self.assertIsNone(await pidor.member_name(bot, -1, 2))

    def test_context(self):
        with patch.object(prompt, "search", return_value=[]) as lookup:
            for text in (
                "привет!",
                "Я потерял работу",
                "У меня ужасный день",
                "Как восстановить потерянный файл?",
            ):
                body = prompt.build_messages([dict(role="user", sender={"name": "A"}, content=text)])
                if text == "привет!":
                    lookup.assert_not_called()
                for key in ("wallet", "movie"):
                    self.assertNotIn(FACTS[key][2], body[0]["content"])

    def test_recovery(self):
        import numpy as np

        model = Obj(embed=lambda texts: iter([np.ones(2)]))
        data = model, np.ones((len(FACTS) * 2, 2))
        with (
            patch.object(search, "retry_at", 0),
            patch.object(search, "monotonic", side_effect=[0, 0, 59, 60]),
            patch.object(search, "index", side_effect=[RuntimeError(), data]) as index,
        ):
            self.assertEqual(search.search("test"), [])
            self.assertEqual(search.search("test"), [])
            self.assertTrue(search.search("test"))
            self.assertEqual(index.call_count, 2)

    def test_revision_only_for_same_fact(self):
        old = ["Интерес — люблю читать книги"]
        for quote in ("не люблю читать мангу", "люблю читать мангу"):
            change = dict(kind="interest", quote=quote, replaces=old[0])
            self.assertEqual(memory.merge(old.copy(), [change], "Сегодня не сплю, " + quote), old)
        change = dict(kind="interest", quote="не люблю читать книги", replaces=old[0])
        self.assertEqual(
            memory.merge(old.copy(), [change], change["quote"]), ["Интерес — не люблю читать книги"]
        )

    def test_note_persistence(self):
        for text in ("Я предпочитаю пин 1234", "Я предпочитаю PIN-код 1234"):
            for candidates in ([], [dict(kind="preference", quote=text)]):
                memory.observe(*self.key, text, candidates)
                self.assertNotIn("1234", memory.describe(*self.key))
                self.assertEqual(database.list_notes(*self.key, "auto"), [])
        with self.db:
            database.add_note(*self.key, "manual", "чай")
        memory.observe(*self.key, "зови меня дэн", [])
        for text in ("люблю читать книги", "люблю читать мангу"):
            memory.observe(*self.key, text, [dict(kind="interest", quote=text)])
        interests = database.list_notes(*self.key, "auto")[1:]
        self.assertEqual(len(interests), 2)
        for _ in range(2):
            memory.observe(*self.key, "называй меня саша", [])
        with closing(database.open_database(self.root, "existing")) as reopened:
            notes = database.list_notes(reopened, 12, 12, "auto")
            self.assertEqual(notes[:-1], interests)
            self.assertEqual(notes[-1][1], "Предпочтение — называй меня саша")
            self.assertEqual(database.list_notes(reopened, 12, 12, "manual")[0][1], "чай")

    async def test_manual_rollback(self):
        self.db.execute(
            "CREATE TRIGGER fail BEFORE INSERT ON memory_notes BEGIN SELECT RAISE(ABORT,'test'); END"
        )
        self.ctx.args = ["чай"]
        with self.assertRaises(sqlite3.Error):
            await memory.remember(self.update, self.ctx)
        self.assertFalse(self.db.execute("SELECT * FROM memory").fetchall())

    def test_eviction_rollback(self):
        for i in range(8):
            memory.observe(*self.key, f"предпочитаю чай {i}", [])
        before = list(self.db.iterdump())
        self.db.execute(
            "CREATE TRIGGER fail BEFORE UPDATE OF turns ON memory BEGIN SELECT RAISE(ABORT,'test'); END"
        )
        with self.assertRaises(sqlite3.Error):
            memory.observe(*self.key, "предпочитаю кофе", [])
        self.db.execute("DROP TRIGGER fail")
        with closing(database.open_database(self.root, "existing")) as reopened:
            self.assertEqual(list(reopened.iterdump()), before)

    async def test_long_scores(self):
        self.msg.chat_id = 12
        self.update.message = self.msg
        self.ctx.bot.get_chat_member = AsyncMock(
            side_effect=[BadRequest("missing"), *[Obj(user=Obj(first_name="А" * 60)) for _ in range(80)]]
        )
        with (
            patch.object(database, "scores", return_value=[(i, 1) for i in range(81)]),
            patch.object(database, "totals", return_value=(81, "2025-01-02")),
        ):
            await pidor.pidor_count(self.update, self.ctx)
        chunks = [call.args[0] for call in self.msg.reply_text.await_args_list]
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 4096 for chunk in chunks))
        self.assertEqual("".join(chunks).count("2025-01-02"), 1)
        self.assertEqual("".join(chunks).count("Участник"), 1)
        self.assertEqual("".join(chunks).count("Игр сыграно"), 1)

    async def test_split_failure_and_redaction(self):
        marker = "synthetic-secret-7829"
        self.ctx.bot_data["http"] = None
        self.msg.text = marker
        self.msg.reply_text.side_effect = [None, TimedOut(marker)]
        with (
            self.assertLogs(level="WARNING") as logs,
            patch.object(moka, "generate_reply", return_value=("a" * 4097, [])) as ai,
            patch.object(memory, "observe") as save,
        ):
            await moka.handle_message(self.update, self.ctx)
            self.assertEqual(self.msg.reply_text.await_count, 2)
            self.assertNotIn("history", self.ctx.chat_data)
            save.assert_not_called()
            ai.reset_mock()
            self.msg.reply_text.side_effect = None
            with patch.object(database, "provider_for", side_effect=sqlite3.Error(marker)):
                await moka.handle_message(self.update, self.ctx)
            ai.assert_not_called()
        self.assertNotIn(marker, str(logs.output))

    async def test_memory_contract(self):
        from src.services.ai import PROVIDERS, generate_reply

        text = "Я предпочитаю чай"
        history = [{"role": "user", "sender": {"name": "A"}, "content": text, "learn": True}]
        note = {"kind": "preference", "quote": "предпочитаю чай"}

        def respond(req):
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(payload)}}]})

        with (
            patch.dict(os.environ, OPENAI_API_KEY="test", DEEPSEEK_API_KEY="test"),
            patch("src.utils.prompt.search", return_value=[]),
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                for provider in PROVIDERS:
                    for extra, expected in (
                        ({}, None),
                        ({"memories": 42}, None),
                        ({"memories": [42]}, None),
                        ({"memories": []}, []),
                        ({"memories": [42, note]}, [note]),
                    ):
                        payload = {"reply": "ok", **extra}
                        answer, changes = await generate_reply(client, provider, history)
                        self.assertEqual(answer, "ok")
                        self.assertEqual(changes, expected)
                        self.assertEqual(bool(memory.merge([], changes, text)), expected is not None)

    async def test_greeting_profile(self):
        self.ctx.bot_data["http"] = None
        memory.observe(*self.key, "зови меня ди", [])
        with patch.object(moka, "generate_reply", return_value=("ok", [])) as mock:
            for flag in ("1", "0"):
                with patch.dict(os.environ, MOKA_SKIP_GREETING=flag):
                    for enabled in (True, False):
                        self.ctx.args = ["on" if enabled else "off"]
                        if not enabled:
                            await memory.show(self.update, self.ctx)
                        else:
                            memory.activate(*self.key)
                            memory.observe(*self.key, "зови меня ди", [])
                        for text in ("Привет!", "Привет, зови меня Дэн!"):
                            self.msg.text = text
                            before = memory.profile(*self.key)[2]
                            await moka.handle_message(self.update, self.ctx)
                            last = mock.await_args.args[-1][-1]
                            self.assertEqual(last["learn"], enabled and (flag == "0" or "Дэн" in text))
                            self.assertEqual(bool(last["profile"]), enabled)
                            self.assertEqual(memory.profile(*self.key)[2], before + int(enabled))

    async def test_unavailable_winner(self):
        self.msg.chat_id = 12
        self.update.message = self.msg
        self.ctx.bot.get_chat_member = AsyncMock(side_effect=BadRequest("missing"))
        self.ctx.bot.send_message = AsyncMock()
        database.register_player(self.db, 12, 123456)
        with patch.object(pidor.asyncio, "sleep", AsyncMock()):
            await pidor.pidor_day(self.update, self.ctx)
            await pidor.pidor_day(self.update, self.ctx)
        result = self.ctx.bot.send_message.await_args.kwargs["text"]
        self.assertIn("Участник", result)
        self.assertNotIn("123456", result)
        self.assertEqual(database.totals(self.db, 12)[0], 1)
        self.assertEqual(database.scores(self.db, 12), [(123456, 1)])
        self.assertEqual(self.db.execute("SELECT confirmed FROM draws").fetchall(), [(1,)])

    async def test_redacted_handler_errors(self):
        marker = "secret-update-http-token"
        app = main.build_application("123:test")
        with self.assertLogs(level="ERROR") as errors:
            await app.process_error(Obj(text=marker), RuntimeError(marker))
        self.assertIn("RuntimeError", str(errors.output))
        self.assertNotIn(marker, str(errors.output))

    async def test_all_command_routes(self):
        app = main.build_application("123:test")
        app.bot._bot_user = User(123, "test", True, username="bot")
        for handler in app.handlers[0]:
            for command in getattr(handler, "commands", ()):
                text = f"/{command}@bot"
                message = dict(
                    date=1,
                    chat=dict(id=-7, type="group"),
                    message_id=1,
                    text=text,
                    entities=[dict(type="bot_command", offset=0, length=len(text))],
                )
                for event in ("edited_message", "message"):
                    update = Update.de_json({"update_id": 1, event: message}, app.bot)
                    self.assertEqual(
                        [h for h in app.handlers[0] if h.check_update(update)],
                        [handler] if event == "message" else [],
                    )
        for sender in (None, Obj(id=1, is_bot=True), Obj(id=2, is_bot=False)):
            msg = Obj(
                chat_id=-7,
                from_user=sender,
                sender_chat=Obj(id=-7) if sender and not sender.is_bot else None,
            )
            with patch.object(database, "register_player") as register:
                await pidor.register(Obj(message=msg), self.ctx)
                register.assert_not_called()

    async def test_offline_secret_and_consent(self):
        self.ctx.bot_data["http"] = None
        for text in ("Я предпочитаю ПИН 1234", "Я предпочитаю PIN-код 1234"):
            self.msg.text = text
            with patch.object(moka, "generate_reply", return_value=("ok", [])) as ai:
                await moka.handle_message(self.update, self.ctx)
                self.assertFalse(ai.await_args.args[-1][-1]["learn"])
        self.assertNotIn("1234", memory.describe(*self.key))
        self.assertEqual(database.list_notes(*self.key, "auto"), [])
        self.assertEqual(
            memory.merge([], [], "Я предпочитаю чай 2 раза"), ["Предпочтение — предпочитаю чай 2 раза"]
        )

    def test_new_interest_survives_restart(self):
        first = "люблю читать книги"
        second = "люблю читать мангу"
        memory.observe(*self.key, first, [dict(kind="interest", quote=first)])
        existing = database.list_notes(*self.key, "auto")
        memory.observe(*self.key, second, [dict(kind="interest", quote=second, replaces=existing[0][1])])
        with closing(database.open_database(self.root, "existing")) as reopened:
            notes = database.list_notes(reopened, 12, 12, "auto")
            self.assertEqual(notes[:1], existing)
            self.assertEqual(len(notes), 2)
            self.assertTrue(notes[1][1].endswith(second))

    def test_sensitive_marker_with_digits(self):
        for word in ("PIN1234", "ПИН1234", "pin 4321", "пин-код 1234"):
            self.assertTrue(memory.PRIVATE.search(word))
        self.assertFalse(memory.PRIVATE.search("Я предпочитаю пинг-понг"))

    def test_capacity_preserves_surviving_ids(self):
        for n in range(8):
            memory.observe(*self.key, f"предпочитаю чай {n}", [])
        original = database.list_notes(*self.key, "auto")
        self.assertEqual(len(original), 8)
        memory.observe(*self.key, "предпочитаю кофе", [])
        self.assertEqual(database.list_notes(*self.key, "auto")[:-1], original[1:])

    async def test_bare_greeting_with_consent_off(self):
        self.ctx.args = ["off"]
        await memory.show(self.update, self.ctx)
        self.ctx.bot_data["http"] = None
        with patch.dict(os.environ), patch.object(moka, "generate_reply", return_value=("ok", [])) as ai:
            os.environ.pop("MOKA_SKIP_GREETING", None)
            for self.msg.text in ("Привет!", "Привет, зови меня Дэн!"):
                await moka.handle_message(self.update, self.ctx)
                last = ai.await_args.args[-1][-1]
                self.assertFalse(last["learn"])
                self.assertIsNone(last["profile"])
            self.assertIsNone(memory.describe(*self.key))

    def test_invalid_replacement_at_capacity(self):
        for i in range(8):
            memory.observe(*self.key, f"предпочитаю чай {i}", [])
        before = database.list_notes(*self.key, "auto")
        change = dict(kind="interest", quote="люблю читать мангу", replaces=before[0][1])
        memory.observe(*self.key, change["quote"], [change])
        self.assertEqual(database.list_notes(*self.key, "auto"), before)
