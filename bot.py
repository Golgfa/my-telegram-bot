"""Telegram forwarding bot with a Flask health-check endpoint.

Both the Telegram bot (polling) and the Flask HTTP server run concurrently
inside a single asyncio event loop. Graceful shutdown is handled via OS
signals (SIGINT/SIGTERM) so that resources are cleaned up properly.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
from functools import partial

from flask import Flask
from telegram import Update
from telegram.ext import Application, MessageHandler, filters
from werkzeug.serving import make_server

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

TOKEN: str = os.getenv("TOKEN", "7603313779:AAE6tsonkxwULPaMWqam8HGX829naYTAs3w")
CHAT_ID: int = int(os.getenv("CHAT_ID", "-1002639758531"))
PORT: int = int(os.getenv("PORT", "10000"))

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Flask application
# ---------------------------------------------------------------------------

flask_app = Flask(__name__)


@flask_app.route("/")
def home() -> tuple[str, int]:
    return "Бот активен", 200


# ---------------------------------------------------------------------------
# Telegram handlers
# ---------------------------------------------------------------------------


async def forward(update: Update, context) -> None:  # noqa: ANN001
    """Forward every incoming message to the configured chat."""
    if update.message:
        await update.message.forward(chat_id=CHAT_ID)


# ---------------------------------------------------------------------------
# Startup helpers
# ---------------------------------------------------------------------------


class GracefulExit(SystemExit):
    """Raised to trigger a graceful shutdown."""


def _request_shutdown(signum: int, loop: asyncio.AbstractEventLoop) -> None:
    """Signal handler that cancels the main task to trigger shutdown."""
    logger.info("Received signal %s – initiating graceful shutdown…", signal.Signals(signum).name)
    # Cancel all running tasks to unblock the event loop
    for task in asyncio.all_tasks(loop):
        task.cancel()


async def run_flask_server(shutdown_event: asyncio.Event) -> None:
    """Run the Flask development server in a background thread.

    The server is stopped when *shutdown_event* is set.
    """
    server = make_server("0.0.0.0", PORT, flask_app)
    server.timeout = 1  # allow periodic checks for shutdown

    loop = asyncio.get_running_loop()

    logger.info("Flask server listening on 0.0.0.0:%d", PORT)

    def _serve_until_shutdown() -> None:
        while not shutdown_event.is_set():
            server.handle_request()  # blocks for at most `server.timeout` seconds

    try:
        await loop.run_in_executor(None, _serve_until_shutdown)
    finally:
        server.server_close()
        logger.info("Flask server shut down.")


async def run_telegram_bot(shutdown_event: asyncio.Event) -> None:
    """Initialize and run the Telegram bot polling loop.

    On cancellation or when *shutdown_event* is set the bot is stopped and
    its resources are released.
    """
    application = Application.builder().token(TOKEN).build()
    application.add_handler(MessageHandler(filters.ALL, forward))

    logger.info("Starting Telegram bot polling…")

    try:
        await application.initialize()
        await application.start()
        await application.updater.start_polling(drop_pending_updates=True)

        # Wait until we are told to shut down
        await shutdown_event.wait()
    except asyncio.CancelledError:
        logger.info("Telegram bot task cancelled.")
    except Exception:
        logger.exception("Telegram bot encountered an error.")
    finally:
        logger.info("Stopping Telegram bot…")
        if application.updater.running:
            await application.updater.stop()
        if application.running:
            await application.stop()
        await application.shutdown()
        logger.info("Telegram bot shut down.")


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


async def main() -> None:
    """Coordinate startup and shutdown of both services."""
    shutdown_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    # Register OS signal handlers to trigger graceful shutdown
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, partial(_request_shutdown, sig, loop))

    flask_task = asyncio.create_task(run_flask_server(shutdown_event), name="flask")
    bot_task = asyncio.create_task(run_telegram_bot(shutdown_event), name="telegram-bot")

    done: set[asyncio.Task] = set()
    pending: set[asyncio.Task] = {flask_task, bot_task}

    try:
        # Wait for either task to finish (due to error or cancellation)
        done, pending = await asyncio.wait(
            pending, return_when=asyncio.FIRST_EXCEPTION
        )
    except asyncio.CancelledError:
        logger.info("Main task cancelled – shutting down services…")
    finally:
        # Signal all services to stop
        shutdown_event.set()

        # Give remaining tasks a few seconds to clean up
        for task in pending:
            task.cancel()

        results = await asyncio.gather(*pending, return_exceptions=True)
        for result in results:
            if isinstance(result, Exception) and not isinstance(result, asyncio.CancelledError):
                logger.error("Error during shutdown: %s", result)

    # Log any exceptions from tasks that already completed
    for task in done:
        if task.exception() and not isinstance(task.exception(), asyncio.CancelledError):
            logger.error("Task %s failed: %s", task.get_name(), task.exception())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        logger.info("Process exiting.")
