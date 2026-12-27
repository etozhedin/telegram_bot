import asyncio
import json
import logging
import os

import httpx

from src.utils.prompt import build_messages

DEFAULT_PROVIDER = "deepseek"
PROVIDERS = {
    "deepseek": {"model": "deepseek-flash", "thinking": {"type": "disabled"}},
    "openai": {"model": "gpt-6-luna", "reasoning_effort": "none"},
}


async def generate_reply(client: httpx.AsyncClient, provider: str, history: list) -> tuple[str, list] | None:
    options = PROVIDERS[provider]
    key = os.getenv(f"{provider.upper()}_API_KEY")
    if not key:
        logging.warning("Missing API key for %s", provider)
        return None

    messages = await asyncio.to_thread(build_messages, history)
    learn = bool(history and history[-1].get("learn"))
    if learn:
        options = {**options, "response_format": {"type": "json_object"}}
    try:
        response = await client.post(
            f"https://api.{provider}.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={**options, "messages": messages},
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        changes = []
        if learn:
            payload = json.loads(content)
            content = payload["reply"]
            changes = payload.get("memories", [])
        if isinstance(content, str) and content.strip():
            return content.strip(), changes if isinstance(changes, list) else []
        logging.warning("Empty reply from %s", provider)
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
        logging.warning("%s request failed (%s)", provider, type(error).__name__)
    return None
