import asyncio
import inspect
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, patch

import httpx
from telegram.ext import BaseUpdateProcessor

import main
from src import database
from src.handlers import moka, pidor, transcription
from src.services.ai import generate_reply


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    def test_voice_handlers_disabled(self):
        app = main.build_application("123:test")
        callbacks = {handler.callback for group in app.handlers.values() for handler in group}
        self.assertIn(moka.handle_message, callbacks)
        self.assertNotIn(transcription.transcribe_voice, callbacks)
        self.assertNotIn(transcription.transcribe_command, callbacks)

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

    async def test_chat_http_capacity(self):
        for chats, capacity in (([1] * 8 + [2], 2), (range(9), 8)):
            with self.subTest(chats=chats):
                processor = main.ChatProcessor()
                release = asyncio.Event()
                ready = asyncio.Event()
                started = []

                async def slow_http(request):
                    started.append(request.url.path)
                    if len(started) == capacity:
                        ready.set()
                    await release.wait()
                    return httpx.Response(200)

                async with httpx.AsyncClient(transport=httpx.MockTransport(slow_http)) as client:
                    tasks = [asyncio.create_task(processor.process_update(
                        Obj(effective_chat=Obj(id=chat)), client.get(f"https://test/{i}")))
                        for i, chat in enumerate(chats)]
                    try:
                        await asyncio.wait_for(ready.wait(), 2)
                        self.assertEqual(len(started), capacity)
                        if capacity == 2:
                            self.assertEqual(started, ["/0", "/8"])
                    finally:
                        release.set()
                        await asyncio.gather(*tasks)
                self.assertEqual(len(started), 9)

    async def test_chat_cancellation(self):
        processor = main.ChatProcessor()
        update = Obj(effective_chat=Obj(id=1))
        entered = asyncio.Event()

        async def wait():
            entered.set()
            await asyncio.Event().wait()

        async with processor:
            active = asyncio.create_task(processor.process_update(update, wait()))
            queued = wait()
            pending = asyncio.create_task(processor.process_update(update, queued))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                pending.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await pending
                self.assertEqual(inspect.getcoroutinestate(queued), inspect.CORO_CLOSED)
            finally:
                active.cancel()
                await asyncio.gather(active, return_exceptions=True)
            await asyncio.wait_for(processor.process_update(update, asyncio.sleep(0)), 2)
        self.assertIs(main.ChatProcessor.process_update, BaseUpdateProcessor.process_update)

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

    async def test_voice_limit(self):
        bot = Obj(get_file=AsyncMock())
        msg = Obj(voice=Obj(duration=9999,file_id="x"),reply_text=AsyncMock())
        await transcription.transcribe_voice(Obj(effective_message=msg),Obj(bot=bot))
        bot.get_file.assert_not_awaited()

    async def test_address(self):
        bot = Obj(username="bot",id=3)
        for chat,text,expected in [(1,"привет",True),(-1,"@bot_test",False),(-1,"@BoT!",True),(-1,"текст",False)]:
            self.assertEqual(moka.addressed_to_bot(Obj(text=text,reply_to_message=None),bot,chat),expected)

    async def test_failure_contracts(self):
        for provider in ("openai", "deepseek"):
            history = [{"role":"user","sender":{"name":"A"},"content":"synthetic_marker","learn":True}]
            with patch.dict(os.environ, {provider.upper()+"_API_KEY":"test"}), self.assertLogs(level="WARNING") as logs:
                for code in (401,429,503):
                    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(code))) as client:
                        self.assertIsNone(await generate_reply(client,provider,history))
                for raw,expected in [('{"reply":"ok","memories":42}',("ok",None)),("{}",None),("[]",None),("bad",None)]:
                    body={"choices":[{"message":{"content":raw}}]}
                    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(200,json=body))) as client:
                        self.assertEqual(await generate_reply(client,provider,history),expected)
                self.assertNotIn("synthetic_marker",str(logs.output))

    async def test_voice_capacity(self):
        started = asyncio.Event()
        release = asyncio.Event()
        async def download(_):
            started.set()
            await release.wait()
            return "clip"
        bot = Obj(get_file=AsyncMock(return_value=Obj(download_to_drive=download)))
        ctx = Obj(bot=bot,bot_data={})
        def voice():
            return Obj(effective_message=Obj(voice=Obj(file_id="x"),reply_text=AsyncMock()))
        with patch.object(transcription,"transcribe",return_value="ok"):
            jobs = [asyncio.create_task(transcription.transcribe_voice(voice(),ctx)) for _ in range(8)]
            await asyncio.wait_for(started.wait(),1)
            await asyncio.sleep(0)
            self.assertEqual(bot.get_file.await_count,2)
            message = Obj(sender_chat=None,text="привет",reply_to_message=None,reply_text=AsyncMock())
            update = Obj(effective_message=message,effective_user=Obj(first_name="A",id=9,is_bot=False),
                         effective_chat=Obj(id=9))
            with tempfile.TemporaryDirectory() as folder:
                db = database.open_database(Path(folder))
                ctx.bot_data.update(db=db,http=None)
                ctx.chat_data = {}
                bot.username = "bot"
                bot.send_chat_action = AsyncMock()
                try:
                    with patch.object(moka,"generate_reply",return_value=("ok",None)):
                        await asyncio.wait_for(moka.handle_message(update,ctx),1)
                        message.reply_text.assert_awaited_once_with("ok")
                finally:
                    db.close()
            release.set()
            await asyncio.gather(*jobs)
        self.assertEqual(ctx.bot_data["voices"],0)

    async def test_timeouts(self):
        def timeout(request):
            raise httpx.ReadTimeout("marker")
        with patch.dict(os.environ, OPENAI_API_KEY="mock", DEEPSEEK_API_KEY="mock"):
            for provider in ("openai","deepseek"):
                for transport in (timeout, lambda req: httpx.Response(200,json={"choices":[]})):
                    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
                        with self.assertLogs(level="WARNING"):
                            self.assertIsNone(await generate_reply(client,provider,[]))

    async def test_reply_and_missing_sender(self):
        bot = Obj(username="bot",id=3)
        msg = Obj(text="да",reply_to_message=Obj(from_user=Obj(id=3)))
        self.assertTrue(moka.addressed_to_bot(msg,bot,-1))
        await moka.handle_message(Obj(effective_user=None,effective_message=msg), Obj())

    async def test_no_extraction_on_bare_greeting_only(self):
        for text in ("привет","спасибо"):
            self.assertTrue(moka.trivial(text))
        for text in ("привет, зови меня Дэн","спасибо, мне так нравится больше"):
            self.assertFalse(moka.trivial(text))

    async def test_draw_delivery_boundaries(self):
        from contextlib import closing
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            msg = Obj(chat_id=-1,reply_text=AsyncMock())
            update = Obj(message=msg,effective_chat=Obj(id=-1))
            bot = Obj(send_message=AsyncMock(),get_chat_member=AsyncMock(return_value=Obj(user=Obj(first_name="A"))))
            with patch.object(pidor.asyncio,"sleep",AsyncMock()):
                for stage in ("before","after","retry"):
                    with closing(database.open_database(root)) as db:
                        ctx = Obj(bot=bot,bot_data={"db":db})
                        for user in (1,2):
                            database.register_player(db,-1,user)
                        if stage=="before":
                            bot.get_chat_member.side_effect=TimeoutError
                            with self.assertRaises(TimeoutError):
                                await pidor.pidor_day(update,ctx)
                            bot.get_chat_member.side_effect=None
                            winner=bot.get_chat_member.await_args.args[1]
                        elif stage=="after":
                            with patch.object(database,"record_game",side_effect=RuntimeError), self.assertRaises(RuntimeError):
                                await pidor.pidor_day(update,ctx)
                        else:
                            await pidor.pidor_day(update,ctx)
                            await pidor.pidor_day(update,ctx)
                            self.assertEqual(database.totals(db,-1)[0],1)
                            self.assertEqual(dict(database.scores(db,-1))[winner],1)
                        self.assertEqual(bot.get_chat_member.await_args.args[1],winner)

    async def test_usage_with_bad_cache_value(self):
        from src.services.metrics import usage
        with self.assertLogs(level="INFO") as logs:
            usage("openai",{"prompt_tokens_details":{"cached_tokens":-1}})
        self.assertIn("cached=None",logs.output[0])
