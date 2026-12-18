from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message

from config import settings


class AccessControlMiddleware(BaseMiddleware):
    """Enforce the configured public/private access policy for every update."""

    async def __call__(
        self,
        handler: Callable[[Any, dict[str, Any]], Awaitable[Any]],
        event: Message | CallbackQuery,
        data: dict[str, Any],
    ) -> Any:
        if settings.access_mode == "private":
            user = getattr(event, "from_user", None)
            user_id = getattr(user, "id", None)
            if user_id not in settings.allowed_user_ids:
                if isinstance(event, CallbackQuery):
                    await event.answer(
                        "This bot is private. Ask the administrator for access.",
                        show_alert=True,
                    )
                elif isinstance(event, Message):
                    await event.answer(
                        "🔒 This bot is private. Ask the administrator to grant you access."
                    )
                return None

        return await handler(event, data)
