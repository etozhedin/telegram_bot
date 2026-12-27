import json
import os
import unittest
from unittest.mock import patch

import httpx

from src.services.ai import generate_reply


class AIFormatTests(unittest.IsolatedAsyncioTestCase):
    async def test_deepseek_learning_response(self):
        memories = [{"kind": "preference", "quote": "Зови меня Дэн"}]
        payload = json.dumps({"reply": "Привет!", "memories": memories})
        history = [{"role": "user", "sender": {"name": "A"}, "content": "Зови меня Дэн", "learn": True}]
        for content, expected in [
            (payload, ("Привет!", memories)),
            (f"```json\n{payload}\n```", ("Привет!", memories)),
            ("Привет, Дэн!", ("Привет, Дэн!", None)),
            ("Ответ: " + payload[:-1], None),
            ('reply: "ok", memories: ...', None),
            ("Привет!", ("Привет!", None)),
            ("\ufeff" + payload, ("Привет!", memories)),
            ("😊 Привет, Дэн!", ("😊 Привет, Дэн!", None)),
            ("— Как ты?", ("— Как ты?", None)),
            ("❤️", ("❤️", None)),
            ("«Привет!»", ("«Привет!»", None)),
            ("<think>private-marker</think>\n" + payload, ("Привет!", memories)),
            ("<think>private-marker", None),
            ("Вот ответ:\n" + payload, ("Привет!", None)),
            ("\u200b" + payload, ("Привет!", memories)),
            ('"Привет!"', ("Привет!", None)),
            (payload + payload, None),
            ('{"reply":"ok","memories":[', None),
            ("", None),
            (payload[:-1], None),
        ]:
            with self.subTest(content=content), patch.dict(os.environ, DEEPSEEK_API_KEY="test"):
                requests = []

                def respond(request):
                    requests.append(request)
                    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

                async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    self.assertEqual(await generate_reply(client, "deepseek", history), expected)
                self.assertEqual(len(requests), 1)
