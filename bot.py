#!/usr/bin/env python3
"""RT Anime Hub bot — free-first upgrade.

Uses only Python standard library + Telegram Bot API + Tenrai public API.
Set BOT_TOKEN and optionally CHANNEL in environment or .env.
"""
import json
import os
import re
import sqlite3
import time
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path
from flask import Flask, request, jsonify, abort

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = os.getenv("DB_PATH", str(BASE_DIR / "anime.db"))
CHANNEL = os.getenv("CHANNEL", "@RT_Anime_Hub")
TENRAI_BASE = "https://api.tenrai.org/v1"
API_TIMEOUT = 35
MAX_RESULTS = 5

def load_env_file():
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

load_env_file()
TOKEN = os.getenv("BOT_TOKEN", "").strip()
if not TOKEN:
    raise RuntimeError("BOT_TOKEN missing. Set it in .env or hosting environment variables.")

API = f"https://api.telegram.org/bot{TOKEN}/"

db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
db.execute("""
CREATE TABLE IF NOT EXISTS anime (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    language TEXT NOT NULL,
    url TEXT UNIQUE NOT NULL,
    user_id INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
)
""")
existing = {row["name"] for row in db.execute("PRAGMA table_info(anime)")}
for name, declaration in (
    ("image_url", "TEXT"),
    ("image_file_id", "TEXT"),
    ("mal_id", "INTEGER"),
):
    if name not in existing:
        db.execute(f"ALTER TABLE anime ADD COLUMN {name} {declaration}")

db.execute("""CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY)""")
db.execute("""
CREATE TABLE IF NOT EXISTS bot_states (
    user_id INTEGER PRIMARY KEY,
    state_json TEXT NOT NULL,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS anime_cache (
    query TEXT PRIMARY KEY,
    results_json TEXT NOT NULL,
    cached_at INTEGER NOT NULL
)
""")
db.commit()

def api(method, data=None):
    payload = json.dumps(data or {}).encode("utf-8")
    req = urllib.request.Request(
        API + method, data=payload,
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=API_TIMEOUT) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError(str(result))
    return result["result"]

def send(chat_id, text, keyboard=True):
    markup = None
    if keyboard:
        markup = {
            "keyboard": [
                [{"text": "🔎 Search Anime"}, {"text": "➕ Submit Anime"}],
                [{"text": "🆕 Latest Anime"}, {"text": "📚 Anime Library"}],
            ],
            "resize_keyboard": True
        }
    return api("sendMessage", {
        "chat_id": chat_id, "text": text,
        "reply_markup": markup,
        "disable_web_page_preview": True
    })

def send_photo(chat_id, photo, caption, keyboard=False):
    data = {"chat_id": chat_id, "photo": photo, "caption": caption}
    if keyboard:
        data["reply_markup"] = {
            "keyboard": [
                [{"text": "🔎 Search Anime"}, {"text": "➕ Submit Anime"}],
                [{"text": "🆕 Latest Anime"}, {"text": "📚 Anime Library"}],
            ],
            "resize_keyboard": True
        }
    return api("sendPhoto", data)

def set_state(user_id, state):
    db.execute(
        """INSERT INTO bot_states(user_id,state_json,updated_at)
           VALUES(?,?,CURRENT_TIMESTAMP)
           ON CONFLICT(user_id) DO UPDATE SET
           state_json=excluded.state_json, updated_at=CURRENT_TIMESTAMP""",
        (user_id, json.dumps(state, ensure_ascii=False))
    )
    db.commit()

def get_state(user_id):
    row = db.execute(
        "SELECT state_json FROM bot_states WHERE user_id=?", (user_id,)
    ).fetchone()
    if not row:
        return None
    try:
        return json.loads(row["state_json"])
    except (TypeError, json.JSONDecodeError):
        clear_state(user_id)
        return None

def clear_state(user_id):
    db.execute("DELETE FROM bot_states WHERE user_id=?", (user_id,))
    db.commit()

def tenrai_search(query):
    """Search Tenrai with a small SQLite cache; no key or paid service required."""
    normalized = query.casefold().strip()
    cached = db.execute(
        "SELECT results_json,cached_at FROM anime_cache WHERE query=?",
        (normalized,)
    ).fetchone()
    now = int(time.time())
    if cached and now - cached["cached_at"] < 6 * 60 * 60:
        return json.loads(cached["results_json"])

    params = urllib.parse.urlencode({"q": query[:200], "limit": MAX_RESULTS, "sfw": ""})
    url = f"{TENRAI_BASE}/anime?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "RTAnimeHubBot/2.0"})
    with urllib.request.urlopen(req, timeout=20) as response:
        payload = json.loads(response.read().decode("utf-8"))
    results = payload.get("data", [])
    cleaned = []
    for item in results[:MAX_RESULTS]:
        images = item.get("images") or {}
        jpg = images.get("jpg") or {}
        webp = images.get("webp") or {}
        image_url = jpg.get("large_image_url") or jpg.get("image_url") or webp.get("large_image_url") or webp.get("image_url")
        cleaned.append({
            "mal_id": item.get("mal_id"),
            "title": item.get("title_english") or item.get("title") or item.get("title_japanese") or "Unknown",
            "title_original": item.get("title") or "",
            "image_url": image_url,
            "type": item.get("type") or "Unknown",
            "year": (item.get("year") or ""),
            "score": item.get("score"),
            "url": item.get("url") or ""
        })
    db.execute(
        """INSERT INTO anime_cache(query,results_json,cached_at) VALUES(?,?,?)
           ON CONFLICT(query) DO UPDATE SET
           results_json=excluded.results_json,cached_at=excluded.cached_at""",
        (normalized, json.dumps(cleaned, ensure_ascii=False), now)
    )
    db.commit()
    return cleaned

def format_anime(item):
    score = f"⭐ Score: {item['score']}\n" if item.get("score") else ""
    year = f"📅 Year: {item['year']}\n" if item.get("year") else ""
    return (
        f"🎬 {item['title']}\n"
        f"🎞 Type: {item.get('type', 'Unknown')}\n"
        f"{year}{score}"
        f"🔗 MAL: {item.get('url') or 'Not available'}"
    )

def publish_anime(title, language, url, user_id, image_url=None, image_file_id=None):
    caption = (
        "🌸 RT ANIME HUB — NEW UPDATE\n\n"
        f"🎬 Anime: {title}\n"
        f"🌐 Language: {language}\n\n"
        f"🔗 Authorized Source:\n{url}\n\n"
        "📌 Shared by community\n"
        "🤖 @RT_ani_bot"
    )
    photo = image_file_id or image_url
    if photo:
        send_photo(CHANNEL, photo, caption)
    else:
        api("sendMessage", {
            "chat_id": CHANNEL, "text": caption,
            "disable_web_page_preview": False
        })

def save_anime(state, user_id):
    title, language, url = state["title"], state["language"], state["url"]
    try:
        db.execute(
            """INSERT INTO anime(title,language,url,user_id,image_url,image_file_id,mal_id)
               VALUES(?,?,?,?,?,?,?)""",
            (title, language, url, user_id, state.get("image_url"),
             state.get("image_file_id"), state.get("mal_id"))
        )
        db.commit()
    except sqlite3.IntegrityError:
        clear_state(user_id)
        return "⚠️ यह Source Link पहले से Library में मौजूद है."

    try:
        publish_anime(title, language, url, user_id,
                      state.get("image_url"), state.get("image_file_id"))
    except Exception as error:
        # Keep the submitted record; admin can retry publishing without losing it.
        print("Channel publishing error:", error)
        clear_state(user_id)
        return (
            "⚠️ Anime Library में सेव हो गया, लेकिन Channel पर पोस्ट नहीं हो पाया.\n"
            "Bot को Channel Admin बनाओ और Post Messages permission दो."
        )
    clear_state(user_id)
    return f"✅ Anime सेव और प्रकाशित हुआ!\n\n🎬 {title}\n🌐 {language}\n📢 {CHANNEL}"

def handle(message):
    chat_id = message["chat"]["id"]
    user_id = message.get("from", {}).get("id")
    if not user_id:
        return
    text = (message.get("text") or message.get("caption") or "").strip()
    db.execute("INSERT OR IGNORE INTO users(user_id) VALUES(?)", (user_id,))
    db.commit()
    state = get_state(user_id)

    if text in ("/start", "/menu"):
        clear_state(user_id)
        send(
            chat_id,
            "🌸 Welcome to RT Anime Hub!\n\n"
            "🔎 Search Anime — Tenrai metadata + poster lookup\n"
            "➕ Submit Anime — submit authorized source + poster\n"
            "🆕 Latest Anime — latest community submissions\n"
            "📚 Anime Library — total saved titles\n\n"
            "Commands: /cancel, /skip"
        )
        return

    if text == "/cancel":
        clear_state(user_id)
        send(chat_id, "❌ Process cancelled.")
        return

    if text == "➕ Submit Anime":
        set_state(user_id, {"step": "title"})
        send(chat_id, "🎬 Anime का नाम लिखो:")
        return

    if text == "🔎 Search Anime":
        set_state(user_id, {"step": "search"})
        send(chat_id, "🔎 Anime का नाम लिखो:")
        return

    if text == "📚 Anime Library":
        count = db.execute("SELECT COUNT(*) FROM anime").fetchone()[0]
        send(chat_id, f"📚 Total Anime in RT Anime Hub: {count}")
        return

    if text == "🆕 Latest Anime":
        rows = db.execute(
            """SELECT title,language,url,image_url,image_file_id FROM anime
               ORDER BY id DESC LIMIT 5"""
        ).fetchall()
        if not rows:
            send(chat_id, "अभी Library खाली है.")
            return
        for row in rows:
            caption = f"🎬 {row['title']}\n🌐 {row['language']}\n🔗 {row['url']}"
            photo = row["image_file_id"] or row["image_url"]
            if photo:
                try:
                    send_photo(chat_id, photo, caption)
                except Exception:
                    send(chat_id, caption)
            else:
                send(chat_id, caption)
        return

    if not state:
        send(chat_id, "Menu से विकल्प चुनो या /start भेजो.")
        return

    step = state.get("step")

    if step == "search":
        try:
            results = tenrai_search(text)
        except Exception as error:
            print("Tenrai search error:", error)
            clear_state(user_id)
            send(chat_id, "⚠️ Anime metadata service अभी उपलब्ध नहीं है. थोड़ी देर बाद कोशिश करो.")
            return
        clear_state(user_id)
        if not results:
            send(chat_id, "😕 Anime नहीं मिला. नाम की spelling जाँचकर फिर कोशिश करो.")
            return
        for item in results:
            caption = format_anime(item)
            if item.get("image_url"):
                try:
                    send_photo(chat_id, item["image_url"], caption)
                except Exception:
                    send(chat_id, caption)
            else:
                send(chat_id, caption)
        return

    if step == "title":
        if not 2 <= len(text) <= 100:
            send(chat_id, "कृपया 2 से 100 अक्षरों के बीच सही Anime नाम लिखो.")
            return
        state["title"] = text
        state["step"] = "language"
        set_state(user_id, state)
        send(chat_id, "🌐 Language लिखो: Hindi / English / Japanese")
        return

    if step == "language":
        if not 2 <= len(text) <= 30:
            send(chat_id, "सही Language लिखो.")
            return
        state["language"] = text
        # Try automatic metadata/poster lookup; manual image upload remains available.
        try:
            matches = tenrai_search(state["title"])
            if matches:
                state["image_url"] = matches[0].get("image_url")
                state["mal_id"] = matches[0].get("mal_id")
        except Exception as error:
            print("Poster lookup unavailable:", error)
        state["step"] = "link"
        set_state(user_id, state)
        send(chat_id, "🔗 Official/Authorized source URL भेजो:")
        return

    if step == "link":
        parsed = urllib.parse.urlparse(text)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or len(text) > 2000:
            send(chat_id, "❌ सही HTTP/HTTPS URL भेजो.")
            return
        state["url"] = text
        state["step"] = "image"
        set_state(user_id, state)
        send(
            chat_id,
            "🖼 अब Anime Poster भेजो (photo के रूप में).\n"
            "अगर Automatic Poster मिल गया है तो /skip लिखो.\n"
            "Poster नहीं चाहिए तो भी /skip लिखो."
        )
        return

    if step == "image":
        photos = message.get("photo") or []
        if photos:
            state["image_file_id"] = photos[-1]["file_id"]
            state["step"] = "confirm"
            set_state(user_id, state)
            send(
                chat_id,
                "⚠️ अंतिम पुष्टि:\n\n"
                "क्या यह लिंक वैध और अधिकृत Anime source है और इसे सार्वजनिक रूप से साझा करने की अनुमति है?\n\n"
                "YES लिखकर पुष्टि करो या /cancel भेजो."
            )
            return
        if text == "/skip":
            state["step"] = "confirm"
            set_state(user_id, state)
            send(
                chat_id,
                "⚠️ अंतिम पुष्टि:\n\n"
                "क्या यह लिंक वैध और अधिकृत Anime source है और इसे सार्वजनिक रूप से साझा करने की अनुमति है?\n\n"
                "YES लिखकर पुष्टि करो या /cancel भेजो."
            )
            return
        send(chat_id, "कृपया Poster photo भेजो या /skip लिखो.")
        return

    if step == "confirm":
        if text.upper() != "YES":
            send(chat_id, "YES लिखकर पुष्टि करो या /cancel भेजो.")
            return
        send(chat_id, save_anime(state, user_id))
        return
app = Flask(__name__)
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()
PUBLIC_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")

@app.get("/")
def health():
    return jsonify({"status": "ok", "service": "RT Anime Hub webhook"})

@app.post("/webhook")
def telegram_webhook():
    if not WEBHOOK_SECRET:
        abort(503)
    if request.headers.get("X-Telegram-Bot-Api-Secret-Token", "") != WEBHOOK_SECRET:
        abort(403)
    update = request.get_json(silent=True) or {}
    message = update.get("message")
    if message:
        try:
            handle(message)
        except Exception as error:
            print("Message handler error:", error, flush=True)
            try:
                send(message["chat"]["id"], "⚠️ Temporary error. कृपया फिर कोशिश करो.")
            except Exception as send_error:
                print("Telegram reply failed:", send_error, flush=True)
    return jsonify({"ok": True})

def configure_webhook():
    if not TOKEN or not WEBHOOK_SECRET or not PUBLIC_URL:
        print("Webhook setup skipped: check BOT_TOKEN, WEBHOOK_SECRET and Render URL.", flush=True)
        return
    try:
        print("Webhook configured:", api("setWebhook", {
            "url": PUBLIC_URL + "/webhook",
            "secret_token": WEBHOOK_SECRET,
            "allowed_updates": ["message"]
        }), flush=True)
    except Exception as error:
        print("Webhook setup failed:", error, flush=True)

configure_webhook()
