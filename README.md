# Telegram Bot

A Python-based Telegram bot built with `python-telegram-bot` and modular command handlers.

## Project Overview

The bot supports:
- core commands: `/start`, `/help`
- OpenAI + DeepSeek integration: `/openai`, `/deepseek`, `/check_api`
- moka suite: `/cherish`, `/magnetic`, `/moka`, `/clear`
- mini game: `/register`, `/pidorgame`, `/pidor_count`
- voice transcription: `/huh` command for text help + voice messages for transcription

Entrypoint: `main.py` with polling loop.

## Quick Start

1. Clone repository:

- `git clone <repo-url>`
- `cd telegram`

2. Create virtual environment:

```bash
python3 -m venv venv
source venv/bin/activate
```

3. Install dependencies:

```bash
pip install -r requirements.txt
```

4. Create `.env` file:

```bash
API_TOKEN=<your-telegram-bot-token>
```

5. Run bot:

```bash
python main.py
```

## Handlers

- `src/handlers/basic.py`
  - `start`, `help_command`

- `src/handlers/moka.py`
  - `cherish`, `magnetic`, `moka`, `handle_message`, `openai_command`, `deepseek_command`, `check_api`, `clear_conversation`

- `src/handlers/pidor.py`
  - `register`, `pidor_day`, `pidor_count`

- `src/handlers/transcription.py`
  - `transcribe_voice`, `transcribe_command`

## Services

- `src/services/openai_service.py`
- `src/services/deepseek_service.py`

These modules likely wrap external API calls for AI text generation and DeepSeek requests.

## Utilities

- `src/utils/constants.py`
- user data JSON files:
  - `src/utils/pidors.json`
  - `src/utils/playDate.json`
  - `src/utils/playerStats.json`
  - `src/utils/stats.json`

## Environment Variables

- `API_TOKEN` (required)
- likely additional keys for OpenAI/DeepSeek in `.env` depending on handler implementation

## Notes

- Add `.gitignore` for `venv/`, `__pycache__/` etc.
- Add tests and command documentation as needed.
