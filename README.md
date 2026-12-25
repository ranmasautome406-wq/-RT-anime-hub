# RT Anime Hub — Free-first upgrade

## Included
- Telegram menu: Search Anime, Submit Anime, Latest Anime, Anime Library
- Tenrai public API lookup for anime metadata and poster images (no API key)
- Manual Telegram poster upload
- SQLite database with cached Tenrai searches
- Persistent submission workflow (state survives process restarts)
- Publishes authorized source links to `@RT_Anime_Hub`

## Requirements
- Python 3.9+ (standard library only; no pip packages)
- A Telegram bot token from @BotFather
- The bot must be an administrator in the channel with permission to post messages

## Run locally / Termux
1. Put `bot.py` and `.env` in the same folder.
2. Copy `.env.example` to `.env`.
3. Add your token to `.env` and check `CHANNEL`.
4. Run: `python bot.py`

## Important hosting notes
- Use a host that permits a continuously running Python polling process.
- Free hosting plans can sleep, require periodic renewal, change limits, or discontinue free service.
- Keep `anime.db` on persistent storage. If the host's filesystem is temporary, the library and saved states can be lost.
- Run only ONE instance with a given bot token. Two polling instances cause Telegram `getUpdates` conflicts.
- Never upload `.env` or your bot token to GitHub.
- Tenrai is a third-party public API. It is free at the time of this build, but has rate limits and no uptime guarantee. The bot caches search results for 6 hours and falls back to manual poster upload if the API is unavailable.

## Existing database
The bot automatically adds `image_url`, `image_file_id`, and `mal_id` columns to an existing `anime` table. Existing records are preserved.

## Usage
- `/start` — open menu
- `/cancel` — cancel current operation
- `/skip` — skip manual poster upload after source URL

When submitting an anime, provide only an official or otherwise authorized public source URL.
