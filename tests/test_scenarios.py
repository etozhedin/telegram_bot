import json
from src.services.metrics import usage
import os
import unittest
import tempfile
from time import perf_counter
from types import SimpleNamespace as Obj
from telegram.error import TimedOut
from src import database
from src.handlers import memory, moka
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

from src.handlers.moka import trivial
from src.services.ai import PROVIDERS, generate_reply


class Scenarios(unittest.IsolatedAsyncioTestCase):
    def test_redaction(self):
        with self.assertLogs(level="INFO") as captured:
            for provider in PROVIDERS:
                usage(provider,{"prompt_tokens":42,"secret":"mock-key","user_id":123456,"text":"marker"})
                usage(provider,None)
        logs = str(captured.output)
        for value in ("mock-key", "123456", "marker"):
            self.assertNotIn(value,logs)
        self.assertIn("input=None",logs)

    def test_provider_cache_metrics(self):
        data = {"prompt_cache_hit_tokens": 21, "prompt_tokens_details": {"cached_tokens": 33}}
        for provider, hits in (("deepseek", 21), ("openai", 33)):
            with self.assertLogs(level="INFO") as captured:
                usage(provider, data)
                usage(provider, None)
            self.assertIn(f"provider={provider} input=None output=None cached={hits}", captured.output[0])
            self.assertIn("cached=None", captured.output[1])

    async def test_offline_dialogues(self):
        cases = json.loads((Path(__file__).parent / "fixtures/dialogues.json").read_text())
        self.assertEqual(len(set(row["id"] for row in cases)), 30)

        def respond(request):
            body = json.loads(request.content)
            messages = body["messages"]
            self.assertEqual(messages[0]["role"], "system")
            self.assertNotIn("expected", body)
            if case["expected"] not in case["text"]:
                self.assertNotIn(case["expected"], messages[-1]["content"].split("Сообщение\n")[-1])
            for forbidden in case["forbidden"]:
                self.assertNotIn(forbidden, messages[-1]["content"])
            self.assertEqual(messages[-1]["content"].split("\nСообщение\n")[-1],
                             f"User {case['author']} says: {case['text']}")
            self.assertIn(case["text"], messages[-1]["content"])
            self.assertEqual(len(messages), 2 + len(case["history"]) * 2)
            self.assertEqual("response_format" in body, learn)
            content = json.dumps({"reply":"ok","memories":[]}) if learn else "ok"
            return httpx.Response(200, json={"choices":[{"message":{"content":content}}]})

        with patch.dict(os.environ, OPENAI_API_KEY="mock", DEEPSEEK_API_KEY="mock"):
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                for case in cases:
                    history = []
                    for name, question, answer in case["history"]:
                        history.extend([{"role":"user","sender":{"name":name},"content":question},
                                        {"role":"assistant","content":answer}])
                    for learn in (True, False):
                        request = dict(role="user",sender={"name":case["author"]},content=case["text"],
                                       learn=learn,profile=json.dumps(case["profile"]) if case["profile"] else None)
                        for provider in PROVIDERS:
                            self.assertEqual(await generate_reply(client,provider,history+[request]),("ok",[]))

    @patch.dict(os.environ, OPENAI_API_KEY="mock", DEEPSEEK_API_KEY="mock", MOKA_SKIP_GREETING="1")
    async def test_handler_matrix(self):
        cases = json.loads((Path(__file__).parent / "fixtures/dialogues.json").read_text())
        fixtures = {case["id"]: case for case in cases}
        for provider in PROVIDERS:
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as folder:
                db = database.open_database(Path(folder), "new")
                try:
                    await self.run_matrix(db, provider, fixtures)
                finally:
                    db.close()

    async def run_matrix(self, db, provider, fixtures):
        chat = -23
        database.set_provider(db, chat, provider)
        bot = Obj(username="bot", send_chat_action=AsyncMock())
        ctx = Obj(bot_data={"db": db}, chat_data={}, bot=bot)
        first = db, chat, 1
        second = db, chat, 2
        requests = []

        def respond(request):
            requests.append(json.loads(request.content))
            self.assertEqual(request.url.host, f"api.{provider}.com")
            content = json.dumps({"reply": "ok", "memories": changes}) if learn else "ok"
            return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

        async def send(key, text, extract, candidates=(), fail=False):
            nonlocal changes, learn
            changes, learn = candidates, extract
            message = Obj(text=text, sender_chat=None, reply_to_message=None,
                          reply_text=AsyncMock(side_effect=TimedOut() if fail else None))
            update = Obj(effective_message=message, effective_chat=Obj(id=chat),
                         effective_user=Obj(id=key[-1], first_name="A", is_bot=False))
            before = len(requests)
            await moka.handle_message(update, ctx)
            message.reply_text.assert_awaited_once_with("ok")
            self.assertEqual(len(requests), before + 1)
            body = requests[-1]
            self.assertEqual(body["model"], PROVIDERS[provider]["model"])
            self.assertEqual("response_format" in body, extract)
            messages = body["messages"]
            self.assertTrue(messages[-1]["content"].endswith("User A says: " + text))
            return messages

        changes, learn = (), False
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            ctx.bot_data["http"] = client
            await send(first, "@bot зови меня Гость", False)
            self.assertEqual(memory.profile(*first)[2], 0)
            memory.activate(*first)
            await send(first, fixtures["greeting-2"]["text"], False)
            self.assertEqual(memory.profile(*first)[2], 1)
            await send(first, "@bot Я люблю кофе", True, [dict(kind="interest", quote="люблю кофе")])
            other = memory.profile(*first)
            self.assertIn("люблю кофе", other[-1])
            memory.activate(*second)
            case = fixtures["preferences-0"]
            messages = await send(second, "@bot " + case["text"], True,
                                  [dict(kind="interest", quote="люблю кофе")])
            self.assertIn("Я люблю кофе", messages[-3]["content"])
            self.assertNotIn("Память об авторе", messages[-1]["content"])
            self.assertEqual(database.list_notes(*second, "auto"), [])
            name = fixtures["preferences-1"]
            await send(second, "@bot " + name["text"], True)
            self.assertIn(name["allowed_notes"][0], memory.profile(*second)[-1])
            before = memory.profile(*second)
            history = ctx.chat_data["history"].copy()
            await send(second, "@bot зови меня Саша", True, fail=True)
            self.assertEqual(memory.profile(*second), before)
            self.assertEqual(ctx.chat_data["history"], history)
            messages = await send(second, "@bot зови меня Саша", True)
            self.assertIn("зови меня Дэн", messages[-1]["content"])
            self.assertNotIn("люблю кофе", messages[-1]["content"])
            self.assertEqual(json.loads(memory.profile(*second)[-1]), ["Предпочтение — зови меня Саша"])
            self.assertEqual(memory.profile(*first), other)
            db.execute("UPDATE memory SET enabled=0 WHERE user_id=1")
            original = provider
            provider = next(p for p in PROVIDERS if p != original)
            database.set_provider(db, chat, provider)
            before = memory.profile(*second)
            messages = await send(second, "@bot зови меня Оля", False)
            self.assertNotIn("Память об авторе", messages[-1]["content"])
            self.assertEqual(memory.profile(*second), before)
            provider = original
            database.set_provider(db, chat, provider)
            before = memory.profile(*first)
            messages = await send(first, "@bot зови меня Оля", False)
            self.assertNotIn("Память об авторе", messages[-1]["content"])
            self.assertEqual(memory.profile(*first), before)

    @patch.dict(os.environ, OPENAI_API_KEY="mock", DEEPSEEK_API_KEY="mock")
    async def test_synthetic_report(self):
        cases = json.loads((Path(__file__).parent / "fixtures/dialogues.json").read_text())
        case = next(row for row in cases if row["id"] == "preferences-1")
        for provider in PROVIDERS:
            for failure in (None, "http", "generation", "delivery", "memory"):
                with self.subTest(provider=provider, failure=failure), tempfile.TemporaryDirectory() as folder:
                    db = database.open_database(Path(folder), "new")
                    try:
                        await self.report_runs(db, provider, case, failure)
                    finally:
                        db.close()

    async def report_runs(self, db, provider, case, failure):
        key = db, -10, 1
        database.set_provider(db, -10, provider)
        memory.activate(*key)
        bot = Obj(username="bot", send_chat_action=AsyncMock())
        ctx = Obj(bot_data={"db": db}, chat_data={}, bot=bot)
        msg = Obj(text="@bot " + case["text"], sender_chat=None, reply_to_message=None)
        update = Obj(effective_message=msg, effective_chat=Obj(id=-10),
                     effective_user=Obj(id=1, first_name="A", is_bot=False))
        if failure == "memory":
            db.execute("CREATE TRIGGER fail BEFORE UPDATE OF turns ON memory BEGIN SELECT RAISE(ABORT,'test'); END")

        def respond(request):
            nonlocal body, response
            body = json.loads(request.content)
            reply = "{}" if failure == "generation" else json.dumps({"reply": "ok", "memories": []})
            response = httpx.Response(503 if failure == "http" else 200,
                                      json={"choices": [{"message": {"content": reply}}]})
            return response

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            ctx.bot_data["http"] = client
            for repeat in (1, 2):
                body = response = None
                msg.reply_text = AsyncMock(side_effect=TimedOut() if failure == "delivery" else None)
                turns = memory.profile(*key)[2]
                start = perf_counter()
                await moka.handle_message(update, ctx)
                elapsed = (perf_counter() - start) * 1000
                self.assertIsNotNone(response)
                generated = response.is_success and msg.reply_text.await_args.args[0] == "ok"
                delivered = generated and msg.reply_text.side_effect is None
                written = memory.profile(*key)[2] == turns + 1
                error = "http" if not response.is_success else "generation" if not generated else (
                    "delivery" if not delivered else "memory" if not written else None)
                self.assertEqual(error, failure)
                self.assertEqual(written, failure is None)
                self.assertEqual(delivered, failure in (None, "memory"))
                self.assertIn("response_format", body)
                self.assertNotIn("usage", response.json())
                if os.getenv("MOKA_OFFLINE_REPORT") == "1":
                    print(json.dumps(dict(
                        scenario=case["id"], variant=failure or "success", provider=provider,
                        model=body["model"], memory_mode="extract", repeat=repeat,
                        start="cold" if repeat == 1 else "warm", latency_ms=round(elapsed, 3),
                        input=None, output=None, cached=None, error=error, score=int(error is None),
                        http=response.status_code, generated=generated, delivered=delivered,
                        written=written, synthetic=True,
                    )))

    def test_greeting_matrix(self):
        for exact, extra in [("привет", "зови меня Дэн"), ("спасибо", "мне так нравится больше")]:
            self.assertTrue(trivial(exact))
            self.assertFalse(trivial(f"{exact}, {extra}"))
