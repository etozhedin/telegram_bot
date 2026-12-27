import re


def trivial(text):
    return bool(re.fullmatch(r"(?:привет|спасибо|здравствуй|hello|hi|thanks)[!.]*", text.casefold()))
