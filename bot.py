import asyncio
import logging
import time
from collections.abc import Coroutine
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer

from config import settings
from handlers.start import router as start_router
from handlers.search import router as search_router
from handlers.repository import router as repository_router
from handlers.source_code import router as source_code_router
from handlers.releases import router as releases_router
from handlers.release_assets import router as release_assets_router
from handlers.readme import router as readme_router
from handlers.menu import router as menu_router
from handlers.favorites import router as favorites_router
from middlewares.access_control import AccessControlMiddleware
from repositories.database import initialize_database
from workers.download_worker import worker_loop
from github_bot.infrastructure.database.sqlite_job_repository import SQLiteJobRepository
from github_bot.application.services.job_service import JobService
from github_bot.workers.sqlite_worker_gateway import SQLiteWorkerJobGateway


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger(__name__)

TEMP_FILE_RETENTION_SECONDS = 7 * 24 * 60 * 60
TEMP_FILE_CLEANUP_INTERVAL_SECONDS = 6 * 60 * 60
TELEGRAM_API_TIMEOUT_SECONDS = 60


def create_bot() -> Bot:
    if not settings.bot_token:
        raise RuntimeError(
            "BOT_TOKEN is not configured. Set it in the environment or .env file."
        )

    if settings.use_local_bot_api:
        local_api = TelegramAPIServer.from_base(
            settings.local_bot_api_url,
            is_local=True,
        )
        session = AiohttpSession(
            api=local_api,
            timeout=TELEGRAM_API_TIMEOUT_SECONDS,
        )

        return Bot(
            token=settings.bot_token,
            session=session,
        )

    return Bot(
        token=settings.bot_token,
        session=AiohttpSession(timeout=TELEGRAM_API_TIMEOUT_SECONDS),
    )


def _remove_temporary_files(older_than_seconds: float | None) -> int:
    """Remove owned temporary files, optionally restricting cleanup by age."""
    settings.downloads_dir.mkdir(parents=True, exist_ok=True)
    cutoff = (
        time.time() - older_than_seconds
        if older_than_seconds is not None
        else None
    )
    removed = 0

    for path in settings.downloads_dir.glob("ghbot_*.tmp"):
        try:
            if path.is_symlink() or not path.is_file():
                continue
            if cutoff is not None and path.stat().st_mtime > cutoff:
                continue
            path.unlink()
            removed += 1
        except OSError:
            logger.exception("Failed to remove temporary file: %s", path)

    return removed


async def cleanup_temporary_files(
    *,
    older_than_seconds: float | None = None,
) -> int:
    """Clean bot-owned temporary downloads without blocking the event loop.

    Startup cleanup passes no age limit because no worker is active yet.
    Runtime cleanup uses a conservative age threshold to avoid touching files
    that may still be in use by a long-running download or upload.
    """
    return await asyncio.to_thread(
        _remove_temporary_files,
        older_than_seconds,
    )


async def temporary_file_cleanup_loop(stop_event: asyncio.Event) -> None:
    """Periodically remove orphaned temporary files during long bot runs."""
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(
                stop_event.wait(),
                timeout=TEMP_FILE_CLEANUP_INTERVAL_SECONDS,
            )
        except asyncio.TimeoutError:
            try:
                removed = await cleanup_temporary_files(
                    older_than_seconds=TEMP_FILE_RETENTION_SECONDS,
                )
                if removed:
                    logger.info(
                        "Removed %s stale temporary download file(s)",
                        removed,
                    )
            except Exception:
                logger.exception("Periodic temporary-file cleanup failed")


async def _run_polling_with_worker_supervision(
    polling: Coroutine[Any, Any, Any],
    worker_task: asyncio.Task,
    stop_event: asyncio.Event,
) -> None:
    """Keep Telegram polling alive only while the download worker is healthy."""
    polling_task = asyncio.create_task(polling, name="telegram-polling")
    try:
        done, _ = await asyncio.wait(
            {polling_task, worker_task},
            return_when=asyncio.FIRST_COMPLETED,
        )

        if worker_task in done and not stop_event.is_set():
            # Propagate the worker exception, or report an unexpected clean exit.
            await worker_task
            raise RuntimeError("Download worker stopped unexpectedly.")

        await polling_task
    finally:
        if not polling_task.done():
            polling_task.cancel()
            await asyncio.gather(polling_task, return_exceptions=True)


async def main() -> None:
    await initialize_database()
    await cleanup_temporary_files()

    bot = create_bot()
    dp = Dispatcher()
    stop_event = asyncio.Event()

    access_middleware = AccessControlMiddleware()
    dp.message.outer_middleware(access_middleware)
    dp.callback_query.outer_middleware(access_middleware)

    dp.include_router(start_router)
    dp.include_router(search_router)
    dp.include_router(repository_router)
    dp.include_router(source_code_router)
    dp.include_router(releases_router)
    dp.include_router(release_assets_router)
    dp.include_router(readme_router)
    dp.include_router(menu_router)
    dp.include_router(favorites_router)

    # The SQLite repository is the single production owner of job claims
    # and terminal state transitions.
    job_repository = SQLiteJobRepository(settings.database_path)
    job_gateway = SQLiteWorkerJobGateway(job_repository)
    dp["job_service"] = JobService(
        job_repository,
        max_queue_size=settings.max_queue_size,
    )

    worker_task = asyncio.create_task(
        worker_loop(bot, stop_event, job_gateway=job_gateway),
        name="download-worker",
    )
    cleanup_task = asyncio.create_task(
        temporary_file_cleanup_loop(stop_event),
        name="temporary-file-cleanup",
    )

    try:
        await bot.set_my_commands([
            BotCommand(command="start", description="Open GitHub Downloader"),
            BotCommand(command="repo", description="Search GitHub repositories"),
            BotCommand(command="menu", description="Open the main menu"),
            BotCommand(command="help", description="Show help and commands"),
        ])

        bot_info = await bot.get_me()
        logger.info(
            "Bot is ready: @%s | access_mode=%s | allowed_users=%s",
            bot_info.username,
            settings.access_mode,
            len(settings.allowed_user_ids),
        )

        await _run_polling_with_worker_supervision(
            dp.start_polling(
                bot,
                drop_pending_updates=False,
                # Process updates sequentially so a flood cannot create an
                # unbounded number of per-update asyncio tasks.
                handle_as_tasks=False,
            ),
            worker_task,
            stop_event,
        )

    finally:
        stop_event.set()

        try:
            await worker_task
        finally:
            try:
                await cleanup_task
            finally:
                await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Bot stopped.")
