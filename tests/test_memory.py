import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock

from src import database
from src.handlers import memory
from src.utils.prompt import build_messages


class MemoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = database.open_database(self.root)
        self.addCleanup(self.db.close)
        self.key = self.db, -1, 11
        self.update = Obj(effective_user=Obj(id=11, is_bot=False), effective_chat=Obj(id=-1),
                          effective_message=Obj(sender_chat=None, reply_text=AsyncMock()))
        self.ctx = Obj(bot_data={"db": self.db}, chat_data={}, args=["Зови меня Дэн"])

    async def test_isolation_and_restart(self):
        await memory.remember(self.update, self.ctx)
        await memory.remember(self.update, self.ctx)
        for _ in range(5):
            memory.observe(*self.key, "Привет 😄")
        with database.open_database(self.root) as db:
            self.addCleanup(db.close)
            profile = memory.describe(db, -1, 11)
            self.assertEqual(profile.count("Дэн"), 1)
            self.assertIn("коротко", profile)
            self.assertIn("часто", profile)
            self.assertNotIn("Привет", profile)
            self.assertIsNone(memory.describe(db, -2, 11))
            self.assertIsNone(memory.describe(db, -1, 12))
        request = build_messages([{"role": "user", "content": "@bot", "sender": {"name": "A"},
                                   "profile": profile}])
        self.assertNotIn("Дэн", request[0]["content"])
        self.assertIn("Дэн", request[-1]["content"])

    async def test_controls(self):
        await memory.remember(self.update, self.ctx)
        self.ctx.args = ["1"]
        await memory.forget(self.update, self.ctx)
        self.assertIsNone(memory.describe(*self.key))
        self.ctx.chat_data["history"] = [{"owner": 11}, {"owner": 12}]
        self.ctx.args = ["off"]
        await memory.show(self.update, self.ctx)
        memory.observe(*self.key, "тест")
        self.assertEqual(memory.profile(*self.key)[2], 0)
        self.assertEqual(self.ctx.chat_data["history"], [{"owner": 12}])
        self.ctx.args = ["on"]
        await memory.show(self.update, self.ctx)
        memory.observe(*self.key, "тест")
        self.assertEqual(memory.profile(*self.key)[2], 1)
        self.ctx.args = []
        await memory.forget(self.update, self.ctx)
        self.assertIsNone(memory.describe(*self.key))

    async def test_automatic_notes(self):
        await memory.remember(self.update, self.ctx)
        changes = [{"kind": "interest", "quote": "люблю походы"},
                   {"kind": "preference", "quote": "люблю кофе"}]
        for _ in range(2):
            memory.observe(*self.key, "Я люблю походы, люблю кофе", changes)
        memory.observe(*self.key, "Больше не люблю кофе", [
            {"kind": "preference", "quote": "не люблю кофе", "replaces": "Предпочтение — люблю кофе"},
            {"kind": "joke", "quote": "выдуманная шутка"}])
        self.assertEqual(memory.profile(*self.key)[2], 3)
        with database.open_database(self.root) as db:
            self.addCleanup(db.close)
            data = json.loads(memory.describe(db, -1, 11))
            self.assertEqual(data["автоматически"], ["Интерес — люблю походы", "Предпочтение — не люблю кофе"])
            self.assertEqual(data["заметки"], ["Зови меня Дэн"])
        self.ctx.args = ["2"]
        await memory.forget(self.update, self.ctx)
        self.assertNotIn("походы", memory.describe(*self.key))
        self.ctx.args = ["off"]
        await memory.show(self.update, self.ctx)
        memory.observe(*self.key, "люблю походы", changes)
        self.assertIsNone(memory.describe(*self.key))

    async def test_provider_memory_flow(self):
        import os
        from unittest.mock import patch
        import httpx
        from src.handlers import moka

        requests = []
        def respond(request):
            body = json.loads(request.content)
            requests.append(body)
            self.assertEqual(body["response_format"], {"type": "json_object"})
            result = {"reply": "Опять?", "memories": [{"kind": "joke", "quote": "деплой по пятницам"}]}
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(result)}}]})

        self.update.effective_user.first_name = "A"
        message = self.update.effective_message
        message.text = "@bot наш мем — деплой по пятницам"
        message.reply_to_message = None
        self.ctx.bot = Obj(username="bot", send_chat_action=AsyncMock())
        with patch.dict(os.environ, OPENAI_API_KEY="mock", DEEPSEEK_API_KEY="mock"):
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                self.ctx.bot_data["http"] = client
                await moka.handle_message(self.update, self.ctx)
                message.reply_text.assert_awaited_once_with("Опять?")
                database.set_provider(self.db, -1, "openai")
                self.ctx.chat_data.clear()
                message.text = "@bot сегодня пятница!"
                await moka.handle_message(self.update, self.ctx)
        self.assertEqual(len(requests), 2)
        self.assertIn("Шутка — деплой по пятницам", requests[1]["messages"][-1]["content"])
        self.assertNotIn("деплой", requests[1]["messages"][0]["content"])

    def test_filter_and_bound(self):
        notes = []
        for i in range(12):
            text = f"люблю игру {i}"
            notes = memory.merge(notes, [{"kind": "interest", "quote": text}], text)
        self.assertEqual(len(notes), 8)
        self.assertEqual(memory.merge([], [{"kind": "joke", "quote": "пароль"}], "пароль 123456"), [])
