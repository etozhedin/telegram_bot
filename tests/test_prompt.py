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
        with patch("src.utils.search.index", return_value=None):
            prompt = build_messages([user("Откуда ты?")])[0]["content"]
            self.assertIn("Фукуоки", prompt)
