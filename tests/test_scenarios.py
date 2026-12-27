import json
from src.services.metrics import usage
import os
import unittest
from pathlib import Path
from unittest.mock import patch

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

    async def test_offline_dialogues(self):
        cases = json.loads((Path(__file__).parent / "fixtures/dialogues.json").read_text())
        self.assertEqual(len(set(row["id"] for row in cases)), 30)

        def respond(request):
            body = json.loads(request.content)
            messages = body["messages"]
            self.assertEqual(messages[0]["role"], "system")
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
                    for learn in {True, not trivial(case["text"])}:
                        request = dict(role="user",sender={"name":case["author"]},content=case["text"],
                                       learn=learn,profile=json.dumps(case["profile"]) if case["profile"] else None)
                        for provider in PROVIDERS:
                            self.assertEqual(await generate_reply(client,provider,history+[request]),("ok",[]))

    def test_greeting_matrix(self):
        for exact, extra in [("привет", "зови меня Дэн"), ("спасибо", "мне так нравится больше")]:
            self.assertTrue(trivial(exact))
            self.assertFalse(trivial(f"{exact}, {extra}"))
