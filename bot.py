from telegram.ext import Application, MessageHandler, filters
from telegram import Update
from telegram.error import TelegramError
from flask import Flask
import os
import asyncio
import logging
from threading import Thread

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

app = Flask(__name__)

TOKEN = os.getenv('TOKEN', '7603313779:AAE6tsonkxwULPaMWqam8HGX829naYTAs3w')
PORT = int(os.getenv('PORT', 10000))

try:
    CHAT_ID = int(os.getenv('CHAT_ID', '-1002639758531'))
except ValueError:
    logger.error("CHAT_ID must be an integer, got: %s", os.getenv('CHAT_ID'))
    CHAT_ID = None

@app.route('/')
def home():
    return "Бот активен", 200

async def forward(update: Update, context):
    if update.message is None:
        return
    if CHAT_ID is None:
        logger.error("Cannot forward: CHAT_ID is not set or invalid")
        return
    try:
        await update.message.forward(chat_id=CHAT_ID)
        logger.info(
            "Forwarded message from %s (chat %s) to %s",
            update.effective_user.id if update.effective_user else "unknown",
            update.effective_chat.id if update.effective_chat else "unknown",
            CHAT_ID,
        )
    except TelegramError as e:
        logger.error("Failed to forward message to %s: %s", CHAT_ID, e)

def run_flask():
    app.run(host='0.0.0.0', port=PORT)

def run_bot():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    
    application = Application.builder().token(TOKEN).build()
    application.add_handler(MessageHandler(filters.ALL, forward))
    
    logger.info("Bot started polling (CHAT_ID=%s)", CHAT_ID)
    loop.run_until_complete(application.run_polling())

if __name__ == '__main__':
    # Запускаем Flask в отдельном потоке
    flask_thread = Thread(target=run_flask)
    flask_thread.daemon = True
    flask_thread.start()
    
    # Запускаем бота в главном потоке
    run_bot()
