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
        memory.activate(self.db, -1, 11)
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
        self.ctx.args = ["n1"]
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
        self.ctx.args = ["n2"]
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
            if len(requests) == 1:
                self.assertEqual(body["response_format"], {"type": "json_object"})
            else:
                return httpx.Response(200, json={"choices": [{"message": {"content": "Ура"}}]})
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
        self.assertNotIn("деплой", requests[1]["messages"][-1]["content"])
        self.assertNotIn("деплой", requests[1]["messages"][0]["content"])

    def test_filter_and_bound(self):
        notes = []
        for i in range(12):
            text = f"люблю игру {i}"
            notes = memory.merge(notes, [{"kind": "interest", "quote": text}], text)
        self.assertEqual(len(notes), 8)
        self.assertEqual(memory.merge([], [{"kind": "joke", "quote": "пароль"}], "пароль 123456"), [])

    async def test_group_default(self):
        self.assertFalse(memory.profile(self.db, -1, 12)[0])

    def test_negation(self):
        self.assertFalse(memory.merge([], [{"kind":"interest","quote":"люблю кофе"}], "я не люблю кофе"))

    async def test_compact(self):
        from unittest.mock import patch
        import os
        await memory.remember(self.update, self.ctx)
        before = memory.describe(*self.key)
        with patch.dict(os.environ, MOKA_COMPACT_PROFILE="1"):
            after = memory.describe(*self.key)
        self.assertLess(len(after),len(before))
        self.assertEqual(json.loads(after),{k:v for k,v in json.loads(before).items() if v != []})

    async def test_private_delivery_denied(self):
        from telegram.error import Forbidden
        await memory.remember(self.update,self.ctx)
        self.ctx.bot = Obj(send_message=AsyncMock(side_effect=Forbidden("blocked")))
        self.ctx.args = []
        await memory.show(self.update,self.ctx)
        self.assertNotIn("Дэн",str(self.update.effective_message.reply_text.await_args_list))
        self.assertIn("Дэн",self.ctx.bot.send_message.await_args.args[1])

    async def test_switch_role(self):
        from src.handlers import moka
        from unittest.mock import patch
        self.ctx.bot = Obj(get_chat_member=AsyncMock())
        self.ctx.chat_data["history"] = ["marker"]
        with patch.dict("os.environ",OPENAI_API_KEY="mock"):
            for status in ["member","administrator"]:
                self.ctx.bot.get_chat_member.return_value = Obj(status=status)
                await moka.openai_command(self.update,self.ctx)
                self.assertEqual("history" in self.ctx.chat_data,status=="member")
        self.assertFalse(memory.consent(*self.key))

    async def test_group_isolation_and_disable(self):
        await memory.remember(self.update, self.ctx)
        for chat, user in [(-1,12),(-2,11)]:
            memory.activate(self.db,chat,user)
            self.assertIsNone(memory.describe(self.db,chat,user))
        self.ctx.args = ["off"]
        await memory.show(self.update,self.ctx)
        with database.open_database(self.root) as db:
            self.addCleanup(db.close)
            self.assertFalse(memory.consent(db,-1,11))
            self.assertEqual(database.list_notes(db,-1,11,"manual"),[])

    async def test_stable_note(self):
        await memory.remember(self.update,self.ctx)
        for i in range(9):
            text = f"люблю игру {i}"
            memory.observe(*self.key,text,[{"kind":"interest","quote":text}])
        self.ctx.args = ["n2"]
        await memory.forget(self.update,self.ctx)
        self.assertEqual(len(database.list_notes(*self.key,"auto")),8)
        self.assertIn("Дэн",memory.describe(*self.key))

    def test_sarcasm_and_quotes(self):
        for text in ("«люблю кофе»", "он сказал что люблю кофе", "люблю кофе, шучу"):
            self.assertFalse(memory.merge([], [{"kind":"interest","quote":"люблю кофе"}],text))

    async def test_switch_payload_matrix(self):
        import os
        import httpx
        from unittest.mock import patch
        from src.handlers import moka
        for chat, role, token, changed in [(-9,"member","mock",False),(-8,"administrator","mock",True),
                                           (11,None,"mock",True),(12,None,"",False)]:
            memory.activate(self.db,chat,11)
            self.update.effective_chat.id = chat
            self.update.effective_user.first_name = "A"
            self.ctx.args = ["private_marker"]
            await memory.remember(self.update,self.ctx)
            self.ctx.chat_data["history"] = [{"role":"assistant","content":"history_marker"}]
            self.ctx.bot = Obj(username="bot",send_chat_action=AsyncMock(),get_chat_member=AsyncMock(return_value=Obj(status=role)))
            msg = self.update.effective_message
            msg.text = "@bot тест"
            msg.reply_to_message = None
            def respond(req):
                body=json.loads(req.content)
                self.assertEqual(req.url.host,"api.openai.com" if changed else "api.deepseek.com")
                for marker in ("history_marker","private_marker"):
                    self.assertEqual(marker in str(body), not changed)
                content=json.dumps({"reply":"ok"}) if "response_format" in body else "ok"
                return httpx.Response(200,json={"choices":[{"message":{"content":content}}]})
            with patch.dict(os.environ,OPENAI_API_KEY=token,DEEPSEEK_API_KEY="mock"):
                async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    self.ctx.bot_data["http"]=client
                    await moka.openai_command(self.update,self.ctx)
                    await moka.handle_message(self.update,self.ctx)
                    self.assertEqual(self.ctx.chat_data["history"][-1]["content"],"ok")

    def test_profile_and_prefix(self):
        import os
        from unittest.mock import patch
        database.add_note(*self.key,"manual","marker")
        history = [{"role":"user","sender":{"name":"B"},"content":"вчера"},
                   {"role":"assistant","content":"ответ"},
                   {"role":"user","sender":{"name":"A"},"content":"откуда ты?","learn":True}]
        baseline = json.loads(memory.describe(*self.key))
        with patch.dict(os.environ,MOKA_COMPACT_PROFILE="1",MOKA_STATIC_PREFIX="1"):
            compact = memory.describe(*self.key)
            self.assertEqual(json.loads(compact),{k:v for k,v in baseline.items() if v != []})
            messages=build_messages(history[:-1]+[{**history[-1],"profile":compact}])
            self.assertIn("B",messages[1]["content"])
            self.assertEqual(messages[2],history[1])
            self.assertNotIn("marker",messages[0]["content"])
            self.assertIn("marker",messages[-1]["content"])
            self.assertIn("A",messages[-1]["content"])
            self.assertTrue(messages[-1]["content"].endswith("откуда ты?"))

    async def test_after_backup_and_login(self):
        import httpx
        from unittest.mock import patch
        from src.handlers import moka
        self.ctx.bot = Obj(username="bot",send_chat_action=AsyncMock())
        self.update.effective_user.first_name = "A"
        message = self.update.effective_message
        message.reply_to_message = None
        message.text = "@bot как меня зовут?"
        await memory.remember(self.update,self.ctx)
        def respond(req):
            self.assertIn("Дэн",json.loads(req.content)["messages"][-1]["content"])
            content=json.dumps({"reply":"Дэн","memories":[]})
            return httpx.Response(200,json={"choices":[{"message":{"content":content}}]})
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ",DEEPSEEK_API_KEY="mock"):
            db=database.open_database(Path(folder))
            self.db.backup(db)
            db.close()
            for _ in range(2):
                db=database.open_database(Path(folder),mode="existing")
                async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    ctx=Obj(chat_data={},bot_data={"db":db,"http":client},bot=self.ctx.bot)
                    await moka.handle_message(self.update,ctx)
                    self.assertEqual(ctx.chat_data["history"][-1]["content"],"Дэн")
                db.close()

    async def test_group_view_then_delete(self):
        self.ctx.bot = Obj(send_message=AsyncMock())
        await memory.remember(self.update,self.ctx)
        self.ctx.args=[]
        await memory.show(self.update,self.ctx)
        self.assertNotIn("Дэн",str(self.update.effective_message.reply_text.await_args_list))
        self.assertIn("n1",self.ctx.bot.send_message.await_args.args[1])
        self.ctx.args=["n1"]
        await memory.forget(self.update,self.ctx)
        self.assertIsNone(memory.describe(*self.key))

    def test_unrelated_replacement(self):
        old = ["Интерес — люблю кофе"]
        item = {"kind":"interest","quote":"люблю шахматы","replaces":old[0]}
        self.assertEqual(memory.merge(old.copy(),[item],"люблю шахматы"),old)

    async def test_greeting_and_name_without_model_notes(self):
        from unittest.mock import patch
        from src.handlers import moka
        import os

        self.update.effective_user.first_name = "A"
        message = self.update.effective_message
        message.reply_to_message = None
        self.ctx.bot = Obj(username="bot", send_chat_action=AsyncMock())
        self.ctx.bot_data["http"] = None
        with patch.dict("os.environ"), patch.object(
            moka, "generate_reply", return_value=("ок", [])
        ) as reply:
            os.environ.pop("MOKA_SKIP_GREETING", None)
            for text, learn in [("привет!", False), ("Привет, зови меня Дэн!", True),
                                ("называй меня Саша", True), ("спасибо", False)]:
                message.text = "@bot " + text
                await moka.handle_message(self.update, self.ctx)
                self.assertEqual(reply.await_args.args[-1][-1]["learn"], learn)
            profile = reply.await_args.args[-1][-1]["profile"]
            self.assertIn("Саша", profile)
            self.assertNotIn("Дэн", profile)

    def test_direct_preference(self):
        for text in ("не зови меня Дэн", "зови меня Дэн?", "она просит зови меня Дэн", "зови меня Дэн, шучу"):
            self.assertEqual(memory.merge([], [], text), [])
        self.assertEqual(memory.merge([], [], "Я предпочитаю чай"), ["Предпочтение — предпочитаю чай"])
