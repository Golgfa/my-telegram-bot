import asyncio
import logging
import os
import sys
from threading import Thread

from flask import Flask
from telegram import Update
from telegram.ext import Application, MessageHandler, filters

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

app = Flask(__name__)

TOKEN = os.getenv("TOKEN")
if not TOKEN:
    sys.exit("ERROR: TOKEN environment variable is required")

CHAT_ID_RAW = os.getenv("CHAT_ID")
if not CHAT_ID_RAW:
    sys.exit("ERROR: CHAT_ID environment variable is required")
CHAT_ID = int(CHAT_ID_RAW)

PORT = int(os.getenv("PORT", "10000"))

ALLOWED_USER_IDS_RAW = os.getenv("ALLOWED_USER_IDS", "")
ALLOWED_USER_IDS: set[int] = set()
if ALLOWED_USER_IDS_RAW:
    ALLOWED_USER_IDS = {int(uid.strip()) for uid in ALLOWED_USER_IDS_RAW.split(",") if uid.strip()}


@app.route("/")
def home():
    return "OK", 200


async def forward(update: Update, context):
    if update.message is None:
        return

    user = update.effective_user
    if ALLOWED_USER_IDS and (user is None or user.id not in ALLOWED_USER_IDS):
        logger.warning("Blocked message from unauthorized user: %s", user)
        return

    try:
        await update.message.forward(chat_id=CHAT_ID)
    except Exception:
        logger.exception("Failed to forward message")


def run_flask():
    app.run(host="0.0.0.0", port=PORT)


def run_bot():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    application = Application.builder().token(TOKEN).build()
    application.add_handler(MessageHandler(filters.ALL, forward))

    loop.run_until_complete(application.run_polling())


if __name__ == "__main__":
    flask_thread = Thread(target=run_flask, daemon=True)
    flask_thread.start()

    run_bot()
