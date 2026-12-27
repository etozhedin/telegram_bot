# Telegram Bot

A Python-based Telegram bot built with `python-telegram-bot` and modular command handlers.

## Project Overview

The bot supports:
- core commands: `/start`, `/help`
- OpenAI + DeepSeek integration: `/openai`, `/deepseek`, `/check_api`
- moka suite: `/cherish`, `/magnetic`, `/moka`, `/clear`
- mini game: `/register`, `/pidorgame`, `/pidor_count`
- voice transcription: send a voice message or reply to one with `/huh`

Entrypoint: `main.py` with polling loop.

## Quick Start

1. Clone repository:

- `git clone https://github.com/etozhedin/telegram_bot.git`
- `cd telegram_bot`

2. Create virtual environment:

```bash
python3 -m venv venv
source venv/bin/activate
```

3. Install FFmpeg and the Python dependencies. The Docker image includes FFmpeg.

```bash
pip install -r requirements.txt
```

4. Copy `.env.example` to `.env`. Set the required Telegram token and the keys for the providers you use.

```bash
API_TOKEN=<your-telegram-bot-token>
DEEPSEEK_API_KEY=<your-deepseek-key>
OPENAI_API_KEY=<your-openai-key>
```

5. Initialize or restore SQLite as described under Database recovery, then run the bot.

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

## Runtime

- `main.py` processes up to eight updates at a time and preserves order within each chat.
- `src/services/ai.py` shares one HTTP client across providers. DeepSeek is the default. Set the API key for each provider you use.
- SQLite stores each chat’s provider. The last five exchanges stay in memory until restart. Only group admins can switch providers in groups. Switching clears recent history and pauses existing profiles until each owner runs `/memory on`.
- `src/utils/search.py` indexes the public facts in `knowledge.py` on first use. FastEmbed downloads MiniLM and falls back to keyword matching if initialization fails.
- `src/services/speech.py` loads Whisper large on the first voice message. Allow time and disk space for the initial model downloads.
- With explicit import mode, SQLite imports registrations, win counts, game totals and dates from `pidors.json`, `playerStats.json`, `stats.json` and `playDate.json` in `src/utils/`. It leaves the files untouched. Later starts use only `data/bot.sqlite3`. Stop the old bot before migrating. Back up the database with the bot stopped and keep it outside Git. The Compose bind mount persists it on the host. Run one instance per database.

Run `python -m unittest discover -s tests` to test locally. Semantic search tests need the MiniLM download or a populated cache.

## Personal memory

SQLite stores a separate profile for each Telegram user in each chat. After five successful exchanges, Moka uses the proportion of short messages and emoji use to adapt replies. In the same request as the reply, the model can select up to two short excerpts from the current message about interests, preferences or inside jokes. SQLite keeps the last eight automatic notes separately from manual notes. The bot learns from mentions and replies to Moka, skips forwarded messages for extraction and checks each excerpt against the sender’s text. Automatic notes can be mistaken. A profile goes to the selected AI provider when its owner addresses Moka. In groups, opt in with `/memory on`. Group answers are public. Moka sends the list of notes privately. In private chats you can write without tagging the bot.

- `/remember text` adds one of up to ten notes, each up to 200 characters.
- `/memory` lists your manual and automatic notes and counts. Use `/forget n42` to remove the note with ID n42.
- `/forget` deletes your profile and your recent exchanges from the bot’s chat history. In groups, use `/memory on` to opt in again.
- `/memory off` clears your profile and disables learning. Use `/memory on` to resume.
- `/clear` clears the shared short-term history only. These commands cannot retract Telegram messages or data already sent to providers.

## Database recovery

For a fresh installation run `python -c "from src.database import open_database; open_database(mode='new').close()"` from the project root. For legacy installations replace new with import and supply all four JSON files locally before starting Compose. Normal startup requires an existing database. Stop writes and use sqlite3.Connection.backup to a protected directory outside the repository. Restore into a temporary folder first, check PRAGMA integrity_check and compare all tables before replacing the stopped bot’s database.
