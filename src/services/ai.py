import asyncio
import json
import logging
import os
import re

import httpx

from .metrics import timing, usage
from src.utils.prompt import build_messages

DEFAULT_PROVIDER = "deepseek"
PROVIDERS = {
    "deepseek": {"model": "deepseek-flash", "thinking": {"type": "disabled"}},
    "openai": {"model": "gpt-6-luna", "reasoning_effort": "none"},
}


async def generate_reply(client: httpx.AsyncClient, provider: str, history: list) -> tuple[str, list | None] | None:
    if provider not in PROVIDERS:
        return None
    options = PROVIDERS[provider]
    key = os.getenv(f"{provider.upper()}_API_KEY")
    if not key:
        logging.warning("Missing API key for %s", provider)
        return None

    with timing("prompt"):
        messages = await asyncio.to_thread(build_messages, history)
    learn = bool(history and history[-1].get("learn"))
    if learn:
        options = {**options, "response_format": {"type": "json_object"}}
    try:
        with timing("api"):
            response = await client.post(
                f"https://api.{provider}.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={**options, "messages": messages},
            )
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict):
            return None
        usage(provider, body.get("usage"))
        choice = body["choices"][0]
        if not isinstance(choice, dict) or choice.get("finish_reason") not in (None, "stop"):
            logging.warning("Incomplete response from %s", provider)
            return None
        content = choice["message"]["content"]
        changes = []
        if learn:
            if not isinstance(content, str):
                return None
            raw = content.strip().lstrip("\ufeff").strip()
            if provider == "deepseek":
                block = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", raw, re.I | re.S)
                if block:
                    raw = block[1]
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError as error:
                # A plain reply is safe to deliver only without extracting notes.
                plain = (
                    provider == "deepseek" and raw[:1].isalpha()
                    and not re.search(r"[{}\[\]`]|\b(?:memories|reply)\b", raw, re.I)
                    and (len(raw.split()) > 1 or raw.endswith((".", "!", "?")))
                )
                logging.warning("%s invalid memory JSON at %d, plain_reply=%s", provider, error.pos, bool(plain))
                return (raw, None) if plain else None
            if not isinstance(payload, dict):
                return None
            content = payload["reply"]
            changes = payload.get("memories")
        if isinstance(content, str) and content.strip():
            valid = None
            if isinstance(changes, list):
                items = [item for item in changes if isinstance(item, dict)
                         and isinstance(item.get("kind"), str) and isinstance(item.get("quote"), str)]
                if not changes or items:
                    valid = items
            return content.strip(), valid
        logging.warning("Empty reply from %s", provider)
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
        logging.warning("%s request failed (%s)", provider, error.response.status_code if isinstance(error, httpx.HTTPStatusError) else type(error).__name__)
    return None
