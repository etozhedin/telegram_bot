import logging
from contextlib import contextmanager
from time import perf_counter


@contextmanager
def timing(stage):
    start = perf_counter()
    try:
        yield
    finally:
        logging.info("stage=%s ms=%.1f", stage, (perf_counter() - start) * 1000)


def usage(provider, data):
    def count(name, source=data):
        value = source.get(name) if isinstance(source, dict) else None
        return value if type(value) is int and value >= 0 else None

    details = data.get("prompt_tokens_details") if isinstance(data, dict) else None
    cached = count("prompt_cache_hit_tokens") if provider == "deepseek" else count("cached_tokens", details)
    logging.info("provider=%s input=%s output=%s cached=%s", provider,
                 count("prompt_tokens"), count("completion_tokens"), cached)
