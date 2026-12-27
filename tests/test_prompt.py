import os
import unittest
from unittest.mock import patch

from src.utils.prompt import CHARACTER_DESCRIPTION, build_messages


def user(text):
    return {"role": "user", "content": text, "sender": {"name": "Minju"}}


class PromptTest(unittest.TestCase):
    def test_only_current_topic(self):
        history = [user("Кино?"), {"role": "assistant", "content": "Мгла"}, user("@dance_bot привет")]
        messages = build_messages(history)
        self.assertEqual(messages[0], {"role": "system", "content": CHARACTER_DESCRIPTION})
        self.assertEqual(messages[2], history[1])
        self.assertEqual(messages[3]["content"], "User Minju says: @dance_bot привет")

    def test_matching_topics(self):
        with patch("src.utils.prompt.search", return_value=[]):
            prompt = build_messages([user("МИНДЖУ и Yunah любят танцевать?")])[0]["content"]
        for detail in ("будильников", "кухней", "кисти"):
            self.assertIn(detail, prompt)
        self.assertNotIn("Мглы", prompt)

    def test_sources(self):
        from src.utils.knowledge import FACTS, SOURCES
        for source, question, fact in FACTS.values():
            self.assertTrue(SOURCES[source].startswith("https://"))
            self.assertTrue(question and fact)

    @unittest.skipUnless(os.getenv("MOKA_TEST_MINILM") == "1", "set MOKA_TEST_MINILM=1 for cached MiniLM checks")
    def test_semantic_search(self):
        from src.utils import search
        with patch.dict(os.environ, HF_HUB_OFFLINE="1"):
            search.index()  # Fail explicitly if the requested local model is missing.
            self.assertIn("home", search.search("В каком месте прошло твоё детство?"))
            self.assertIn("home", search.search("What is your hometown?"))
            self.assertEqual([], search.search("Напиши код на Python"))
            self.check_context()

    def test_missing_model(self):
        from unittest.mock import patch
        with patch("src.utils.search.index", return_value=None), patch("src.utils.search.retry_at", 0):
            prompt = build_messages([user("Откуда ты?")])[0]["content"]
            self.assertIn("Фукуоки", prompt)

    def test_recovery(self):
        from unittest.mock import patch
        with patch("src.utils.prompt.search",side_effect=RuntimeError):
            self.assertIn("Фукуоки",build_messages([user("Откуда ты?")])[0]["content"])

    def check_context(self):
        from src.utils.knowledge import FACTS
        for text in ("Я потерял работу", "Как восстановить потерянный файл?", "У меня ужасный день"):
            prompt = build_messages([user(text)])[0]["content"]
            for key in ("wallet", "movie"):
                self.assertNotIn(FACTS[key][2], prompt, text)
        for text, keys in (("Ты теряла кошелёк?", ("wallet",)),
                           ("Какие фильмы ужасов любишь?", ("movie",)),
                           ("Ты теряла кошелёк и какие фильмы любишь?", ("wallet", "movie"))):
            prompt = build_messages([user(text)])[0]["content"]
            for key in keys:
                self.assertEqual(prompt.count(FACTS[key][2]), 1, text)

    def test_context_without_search(self):
        with patch("src.utils.prompt.search", side_effect=lambda _: []):
            self.check_context()

    def test_context_with_search(self):
        from src.utils.knowledge import FACTS
        def lookup(text):
            if "кошел" in text or "кошёл" in text:
                return ["wallet", "movie"] if "фильм" in text else ["wallet"]
            return ["movie"] if "фильм" in text else []
        with patch("src.utils.prompt.search", side_effect=lookup) as search:
            self.check_context()
            search.reset_mock()
            prompt = build_messages([user("привет!")])[0]["content"]
            search.assert_not_called()
            self.assertNotIn(FACTS["wallet"][2], prompt)

    def test_greetings(self):
        from src.handlers.moka import trivial
        for text in ("привет", "Спасибо!", "ПРИВЕТ."):
            self.assertTrue(trivial(text))
        for text in ("спасибо, мне так нравится больше", "привет, зови меня Дэн","спасибо?"):
            self.assertFalse(trivial(text))

    def test_retry(self):
        from unittest.mock import patch
        from src.utils import search
        with patch.object(search,"index",return_value=None) as mock, patch.object(search,"retry_at",0):
            search.search("test")
            search.search("test")
            self.assertEqual(mock.call_count,1)

    @unittest.skipUnless(os.getenv("MOKA_TEST_MINILM") == "1", "set MOKA_TEST_MINILM=1 for cached MiniLM checks")
    def test_retrieval_dataset(self):
        from src.utils import search as search_module
        search = search_module.search
        questions = ["Когда ты родилась?","Когда дебют ILLIT?","Кто входит в группу?","Что значит ILLIT?","Where are you from?","Где ты выросла?","Какие игры ты любишь?","Что ты теряла?","Ты стеснительная?","Что умеешь готовить?", "Что думаешь о Минджу?","Как тебе Юна?","Что такое Magnetic?","Какие фильмы ты любишь?","Какое аниме ты любишь?","Как ты учила корейский?","Что ты ешь?","Как ты просыпаешься?","Как справляешься со стрессом?","Что для тебя значат фанаты?"]
        keys = "birthday debut members title home home pokemon wallet shy cooking friendship energy magnetic movie anime korean food morning stress fans".split()
        unrelated = ["Write python code","Сколько будет два плюс два","Погода в Москве","Переведи слово","Почему небо синее?","Цена бензина","Рецепт бетона","Sort an array","How to reboot Linux?","Формула площади круга"]
        with patch.dict(os.environ, HF_HUB_OFFLINE="1"):
            search_module.index()  # Do not silently accept keyword fallback.
            self.assertGreaterEqual(sum(k in search(q) for k,q in zip(keys,questions,strict=True)),13)
            self.assertFalse(any(search(q) for q in unrelated))

    def test_duplicate_facts(self):
        from unittest.mock import patch
        from src.utils.knowledge import FACTS
        with patch("src.utils.prompt.search",return_value=["home","home","wallet","movie"]):
            prompt = build_messages([user("интересно")])[0]["content"]
            for name in ("home","wallet","movie"):
                self.assertEqual(prompt.count(FACTS[name][2]),1)
