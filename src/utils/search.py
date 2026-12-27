import logging
from time import monotonic
from threading import Lock
from functools import lru_cache

from .knowledge import FACTS

_lock = Lock()
retry_at = 0
MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


@lru_cache(maxsize=1)
def index():
    import numpy as np
    from fastembed import TextEmbedding
    model = TextEmbedding(MODEL, threads=2)
    texts = [text for _, question, fact in FACTS.values() for text in (question, fact)]
    vectors = np.stack(list(model.embed(texts)))
    return model, vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def search(text):
    if not text.strip():
        return []
    global retry_at
    with _lock:
        if monotonic() < retry_at:
            return []
        try:
            data = index()
        except Exception as error:
            logging.warning("Knowledge unavailable (%s)", type(error).__name__)
            data = None
        if data is None:
            retry_at = monotonic() + 60
    if not data:
        return []
    model, vectors = data
    query = next(model.embed([text]))
    scores = (vectors @ query / (query @ query) ** 0.5).reshape(-1, 2).max(axis=1)
    keys = list(FACTS)
    return [keys[i] for i in scores.argsort()[::-1][:3]
            if scores[i] >= max(0.63, scores.max() - 0.10)]
