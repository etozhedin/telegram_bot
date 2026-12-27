# Telegram Bot

A Python-based Telegram bot built with `python-telegram-bot` and modular command handlers.

## Project Overview

The bot supports:
- core commands: `/start`, `/help`
- OpenAI + DeepSeek integration: `/openai`, `/deepseek`, `/check_api`
- moka suite: `/cherish`, `/magnetic`, `/moka`, `/clear`
- mini game: `/register`, `/pidorgame`, `/pidor_count`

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

3. Install the Python dependencies.

```bash
pip install -r requirements.txt
```

4. Copy `.env.example` to `.env`. Set the required Telegram token and the keys for the providers you use.

```bash
API_TOKEN=<your-telegram-bot-token>
DEEPSEEK_API_KEY=<your-deepseek-key>
OPENAI_API_KEY=<your-openai-key>
DB_MODE=existing
MOKA_SKIP_GREETING=1
```

5. Follow [Database recovery](#database-recovery) once, then start the bot with `DB_MODE=existing`. DeepSeek is the default. Use `/openai` to switch to GPT and `/deepseek` to switch back.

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

## Runtime

- `main.py` processes up to eight updates at a time and preserves order within each chat.
- `src/services/ai.py` shares one HTTP client across providers. DeepSeek is the default. Set the API key for each provider you use.
- SQLite stores each chat’s provider. The last five exchanges stay in memory until restart. Only group admins can switch providers in groups. Switching clears recent history and pauses existing profiles until each owner runs `/memory on`.
- `src/utils/search.py` indexes the public facts in `knowledge.py` on first use. FastEmbed downloads MiniLM and falls back to keyword matching if initialization fails.
- Voice transcription is disabled to limit memory use. The bot ignores voice messages, `/huh` and `/transcribe_command`. The source is retained. To restore transcription, uncomment the handlers and import in `main.py`, Whisper in `requirements.txt` and FFmpeg in `Dockerfile`, then rebuild the image and update `/help`.
- With explicit import mode, SQLite imports registrations, win counts, game totals and dates from `pidors.json`, `playerStats.json`, `stats.json` and `playDate.json` in `src/utils/`. It leaves the files untouched. Later starts use only `data/bot.sqlite3`. Stop the old bot before migrating. Back up the database with the bot stopped and keep it outside Git. The Compose bind mount persists it on the host. Run one instance per database.

See [Local verification](#local-verification) for offline tests.

## Personal memory

SQLite stores a separate profile for each Telegram user in each chat. After five successful exchanges, Moka uses the proportion of short messages and emoji use to adapt replies. In the same request as the reply, the model can select up to two short excerpts from the current message about interests, preferences or inside jokes. SQLite keeps the last eight automatic notes separately from manual notes. The bot learns from mentions and replies to Moka, skips forwarded messages for extraction and checks each excerpt against the sender’s text. Automatic notes can be mistaken. A profile goes to the selected AI provider when its owner addresses Moka. In groups, opt in with `/memory on`. Group answers are public. Moka sends the list of notes privately. In private chats you can write without tagging the bot.

- `/remember text` adds one of up to ten notes, each up to 200 characters.
- `/memory` lists your manual and automatic notes and counts. Use `/forget n42` to remove the note with ID n42.
- `/forget` deletes your profile and your recent exchanges from the bot’s chat history. In groups, use `/memory on` to opt in again.
- `/memory off` clears your profile and disables learning. Use `/memory on` to resume.
- `/clear` clears the shared short-term history only. These commands cannot retract Telegram messages or data already sent to providers.

## Database recovery

For a fresh installation run this once from the project root.

```sh
python -c "from src.database import open_database; open_database(mode='new').close()"
```

For a legacy installation, stop the old instance, back up the four JSON files listed above and place them in `src/utils/`. Import them once with the following command.

```sh
python -c "from src.database import open_database; open_database(mode='import').close()"
```

Use `DB_MODE=existing` on every normal start. A failed import rolls back. Correct the input and repeat the import. An initialized database rejects repeated initialization. If an existing schema is damaged, stop writes and preserve the current file. Back up with `sqlite3.Connection.backup` to a protected location outside the repository. Restore a verified backup to a temporary folder first. Check `PRAGMA integrity_check` and compare all tables before replacing the stopped bot’s database.

## Greeting mode

`MOKA_SKIP_GREETING=1` skips extraction for simple greetings and thanks. Set `MOKA_SKIP_GREETING=0` to restore extraction. With memory enabled, Moka still uses the profile and counts style. Use `/forget n42` in the chat where the note originated.

## Local verification

Use Python 3.11 from the project root. The fast run uses temporary databases, simulated Telegram and HTTP responses, and a search stub. Two integration tests are skipped. The runner exits with an error if it cannot find the dialogue scenarios. Both runs work offline.

```sh
python -B -m tests.offline
MOKA_TEST_MINILM=1 python -B -m tests.offline
```

The second run requires cached MiniLM weights. It fails if the cache is missing. Set `FASTEMBED_CACHE_PATH` to the FastEmbed cache directory if it is outside the default temporary directory. To prepare a cache in a separate environment with internet access, run `python -B -c "from src.utils.search import index; index()"` there and copy the matching model directory with its refs and snapshots. Only use a dedicated model cache for tests.

### Docker

Build the image with the dependencies available. Run the fast checks with networking disabled. Mount the tests read-only so the JSON fixtures remain outside the application image.

```sh
docker build -t moka-check .
docker run --rm --network none -v "$PWD/tests:/app/tests:ro" moka-check python -B -m tests.offline
```

For the full suite, point `MINILM_CACHE` at an existing absolute path with only the cached MiniLM model. Keep its directory structure intact.

```sh
docker run --rm --network none -v "$PWD/tests:/app/tests:ro" \
  --mount "type=bind,src=${MINILM_CACHE:?Set MINILM_CACHE},dst=/models,readonly" \
  -e FASTEMBED_CACHE_PATH=/models -e MOKA_TEST_MINILM=1 -e HF_HUB_OFFLINE=1 \
  moka-check python -B -m tests.offline
```

To validate Compose independently, copy `docker-compose.yml` and `.env.example` to an empty temporary directory, name the copy of `.env.example` there `.env`, then run `docker compose config --quiet` in that directory. Keep the working database and credentials out of the test directory.

### Synthetic provider report

```sh
MOKA_OFFLINE_REPORT=1 python -B -m tests.offline > /tmp/moka-offline.jsonl
```

The report separates generation, delivery and memory writes for each provider. Cold and warm describe the first and second calls with the local client and temporary database. The score checks the synthetic result. Missing token counts are null. The report measures local processing only.
