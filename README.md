# RT Anime Hub — Render Webhook Build

This version keeps the existing bot handlers and replaces long polling with a Flask webhook.

## Render settings
- Runtime: Python 3
- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn bot:app --bind 0.0.0.0:$PORT`
- Instance: Free
- Root directory: blank

## Environment variables
- `BOT_TOKEN`: Telegram bot token from @BotFather
- `WEBHOOK_SECRET`: random secret of 32+ characters; use letters, numbers, `_` or `-`
- `CHANNEL`: optional; defaults to `@RT_Anime_Hub`

Render supplies `RENDER_EXTERNAL_URL`. The app registers `/webhook` with Telegram at startup.
Never commit `.env` or the bot token to GitHub.

## Important limitations
The existing SQLite database is stored on Render's ephemeral filesystem on the Free plan.
Anime records, cached searches, and unfinished states can be lost after restart/redeploy.
A persistent external database must be configured separately before relying on saved data.
Free services can sleep after inactivity; uninterrupted 24/7 availability is not guaranteed.

The existing Tenrai API endpoint/response assumptions are retained and are not independently
verified in this package. Manual poster upload remains available as a fallback.
