import asyncio
import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message

from config import settings


class AccessControlMiddleware(BaseMiddleware):
    """Enforce access policy and protect handlers from per-user/global overload."""

    # A short burst is allowed, but sustained traffic is capped at ~30 updates/minute.
    _BURST_CAPACITY = 8.0
    _REFILL_PER_SECOND = 0.5
    _WARNING_COOLDOWN = 10.0
    _STATE_TTL = 600.0
    _GLOBAL_CONCURRENCY = 32

    def __init__(self) -> None:
        self._states: dict[int, tuple[float, float, float]] = {}
        self._state_lock = asyncio.Lock()
        self._global_slots = asyncio.Semaphore(self._GLOBAL_CONCURRENCY)
        self._checks = 0

    async def _consume(self, user_id: int) -> tuple[bool, bool]:
        """Return (allowed, should_notify); state is bounded by periodic expiry."""
        now = time.monotonic()
        async with self._state_lock:
            tokens, updated_at, last_warning = self._states.get(
                user_id,
                (self._BURST_CAPACITY, now, 0.0),
            )
            tokens = min(
                self._BURST_CAPACITY,
                tokens + max(0.0, now - updated_at) * self._REFILL_PER_SECOND,
            )

            allowed = tokens >= 1.0
            if allowed:
                tokens -= 1.0

            should_notify = not allowed and now - last_warning >= self._WARNING_COOLDOWN
            if should_notify:
                last_warning = now

            self._states[user_id] = (tokens, now, last_warning)
            self._checks += 1

            if self._checks % 256 == 0:
                cutoff = now - self._STATE_TTL
                self._states = {
                    uid: state
                    for uid, state in self._states.items()
                    if state[1] >= cutoff or state[0] < self._BURST_CAPACITY
                }

            return allowed, should_notify

    async def _notify_limited(self, event: Message | CallbackQuery) -> None:
        try:
            if isinstance(event, CallbackQuery):
                await event.answer("Too many requests. Please slow down.")
            elif isinstance(event, Message):
                await event.answer("⏳ You’re sending requests too quickly. Please wait a moment.")
        except Exception:
            # A rate-limit response is best-effort; never let it break polling.
            return

    async def __call__(
        self,
        handler: Callable[[Any, dict[str, Any]], Awaitable[Any]],
        event: Message | CallbackQuery,
        data: dict[str, Any],
    ) -> Any:
        user = getattr(event, "from_user", None)
        user_id = getattr(user, "id", None)

        if user_id is not None:
            allowed, should_notify = await self._consume(user_id)
            if not allowed:
                if should_notify:
                    await self._notify_limited(event)
                elif isinstance(event, CallbackQuery):
                    # Always acknowledge callback queries to stop Telegram's spinner.
                    await event.answer()
                return None

        if settings.access_mode == "private":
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

        acquired = False
        try:
            try:
                await asyncio.wait_for(self._global_slots.acquire(), timeout=0.5)
                acquired = True
            except asyncio.TimeoutError:
                if isinstance(event, CallbackQuery):
                    await event.answer("The bot is busy. Please try again shortly.")
                return None

            return await handler(event, data)
        finally:
            if acquired:
                self._global_slots.release()
