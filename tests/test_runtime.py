import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, patch

import httpx

import main
from src import database
from src.handlers import moka, pidor, transcription
from src.services.ai import generate_reply


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_chat_order(self):
        processor = main.ChatProcessor()
        release = asyncio.Event()
        order = []

        async def work(i):
            order.append(i)
            if i == 1:
                await release.wait()
            if i == 3:
                release.set()

        tasks = [processor.process_update(Obj(effective_chat=Obj(id=chat)), work(i))
                 for i, chat in [(1, 1), (2, 1), (3, 2)]]
        await asyncio.wait_for(asyncio.gather(*tasks), 2)
        self.assertEqual(order, [1, 3, 2])

    async def test_providers(self):
        def respond(request):
            data = json.loads(request.content)
            self.assertEqual(data["messages"][0]["role"], "system")
            if request.url.host == "api.openai.com":
                self.assertEqual(data["reasoning_effort"], "none")
                return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})
            self.assertEqual(data["thinking"]["type"], "disabled")
            return httpx.Response(503)

        with patch.dict(os.environ, OPENAI_API_KEY="test", DEEPSEEK_API_KEY="test"):
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                self.assertEqual(await generate_reply(client, "openai", []), ("ok", []))
                with self.assertLogs(level="WARNING"):
                    self.assertIsNone(await generate_reply(client, "deepseek", []))

    async def test_history(self):
        message = Obj(sender_chat=None, text="@bot привет", reply_to_message=None, reply_text=AsyncMock())
        update = Obj(effective_message=message, effective_user=Obj(first_name="A", id=2, is_bot=False), effective_chat=Obj(id=1))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = database.open_database(Path(folder.name))
        self.addCleanup(db.close)
        ctx = Obj(bot=Obj(username="bot", send_chat_action=AsyncMock()), chat_data={}, bot_data={"http": None, "db": db})
        with patch.object(moka, "generate_reply", side_effect=[("ok", [])] * 12 + [None]):
            for _ in range(13):
                await moka.handle_message(update, ctx)
        self.assertEqual(len(ctx.chat_data["history"]), 10)
        self.assertEqual(ctx.chat_data["history"][-1]["content"], "ok")
        await moka.clear_conversation(update, ctx)
        self.assertNotIn("history", ctx.chat_data)

    async def test_startup_and_failed_game(self):
        app = main.build_application("123:test")
        with tempfile.TemporaryDirectory() as folder:
            db = database.open_database(Path(folder))
            with patch.object(database, "open_database", return_value=db):
                await app.post_init(app)
            client = app.bot_data["http"]
            try:
                message = Obj(chat_id=1, from_user=Obj(id=2, first_name="A"), reply_text=AsyncMock())
                update = Obj(message=message, effective_chat=Obj(id=1))
                bot = Obj(send_message=AsyncMock(side_effect=TimeoutError), get_chat_member=AsyncMock())
                ctx = Obj(bot=bot, bot_data=app.bot_data)
                await pidor.register(update, ctx)
                with self.assertRaises(TimeoutError):
                    await pidor.pidor_day(update, ctx)
                self.assertEqual(database.totals(db, 1), (None, None))
                bot.send_message.side_effect = None
                bot.get_chat_member.return_value = Obj(user=message.from_user)
                with patch.object(pidor.asyncio, "sleep", AsyncMock()):
                    await pidor.pidor_day(update, ctx)
                self.assertEqual(database.totals(db, 1)[0], 1)
                self.assertEqual(database.scores(db, 1), [(2, 1)])
            finally:
                await app.post_shutdown(app)
            self.assertTrue(client.is_closed)

    async def test_voice_cleanup(self):
        paths = []

        async def download(name):
            path = Path(name)
            path.write_bytes(b"audio")
            paths.append(path)
            return path

        bot = Obj(get_file=AsyncMock(return_value=Obj(download_to_drive=download)))
        message = Obj(voice=Obj(file_id="test"), reply_text=AsyncMock())
        with patch.object(transcription, "transcribe", side_effect=RuntimeError), self.assertLogs(level="WARNING"):
            await transcription.transcribe_voice(Obj(effective_message=message), Obj(bot=bot))
        self.assertFalse(paths[0].exists())
        message.reply_text.assert_awaited_once()
