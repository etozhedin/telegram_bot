import unittest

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
        prompt = build_messages([user("МИНДЖУ и Yunah любят танцевать?")])[0]["content"]
        for detail in ("будильников", "кухней", "кисти"):
            self.assertIn(detail, prompt)
        self.assertNotIn("Мглы", prompt)

    def test_sources(self):
        from src.utils.knowledge import FACTS, SOURCES
        for source, question, fact in FACTS.values():
            self.assertTrue(SOURCES[source].startswith("https://"))
            self.assertTrue(question and fact)

    def test_semantic_search(self):
        from src.utils.search import search
        self.assertIn("home", search("В каком месте прошло твоё детство?"))
        self.assertIn("home", search("What is your hometown?"))
        self.assertEqual([], search("Напиши код на Python"))

    def test_missing_model(self):
        from unittest.mock import patch
        with patch("src.utils.search.index", return_value=None), patch("src.utils.search.retry_at", 0):
            prompt = build_messages([user("Откуда ты?")])[0]["content"]
            self.assertIn("Фукуоки", prompt)

    def test_recovery(self):
        from unittest.mock import patch
        with patch("src.utils.prompt.search",side_effect=RuntimeError):
            self.assertIn("Фукуоки",build_messages([user("Откуда ты?")])[0]["content"])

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

    def test_retrieval_dataset(self):
        from src.utils.search import search
        questions = ["Когда ты родилась?","Когда дебют ILLIT?","Кто входит в группу?","Что значит ILLIT?","Where are you from?","Где ты выросла?","Какие игры ты любишь?","Что ты теряла?","Ты стеснительная?","Что умеешь готовить?", "Что думаешь о Минджу?","Как тебе Юна?","Что такое Magnetic?","Какие фильмы ты любишь?","Какое аниме ты любишь?","Как ты учила корейский?","Что ты ешь?","Как ты просыпаешься?","Как справляешься со стрессом?","Что для тебя значат фанаты?"]
        keys = "birthday debut members title home home pokemon wallet shy cooking friendship energy magnetic movie anime korean food morning stress fans".split()
        unrelated = ["Write python code","Сколько будет два плюс два","Погода в Москве","Переведи слово","Почему небо синее?","Цена бензина","Рецепт бетона","Sort an array","How to reboot Linux?","Формула площади круга"]
        self.assertGreaterEqual(sum(k in search(q) for k,q in zip(keys,questions,strict=True)),13)
        self.assertFalse(any(search(q) for q in unrelated))

    def test_duplicate_facts(self):
        from unittest.mock import patch
        from src.utils.knowledge import FACTS
        with patch("src.utils.prompt.search",return_value=["home","home","wallet","movie"]):
            prompt = build_messages([user("интересно")])[0]["content"]
            for name in ("home","wallet","movie"):
                self.assertEqual(prompt.count(FACTS[name][2]),1)
