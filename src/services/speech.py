import os
from functools import lru_cache
from threading import Lock

_recognition = Lock()


@lru_cache(maxsize=1)
def _model():
    import whisper

    return whisper.load_model(os.getenv("WHISPER_MODEL", "large"))


def transcribe(path: str) -> str:
    with _recognition:
        return _model().transcribe(path)["text"].strip()
