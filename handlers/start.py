
from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from keyboards.main import main_keyboard

router = Router(name="start")


@router.message(CommandStart())
async def start_handler(
    message: Message,
    state: FSMContext,
) -> None:
    await state.clear()

    await message.answer(
        "🐙 Welcome to GitHub Downloader!\n\n"
        "Send a GitHub repository link anytime to explore it, "
        "or choose an option below.",
        reply_markup=main_keyboard(),
    )


@router.message(Command("menu"))
async def menu_command_handler(
    message: Message,
    state: FSMContext,
) -> None:
    """Open the main menu from the /menu command."""
    await state.clear()

    await message.answer(
        "🏠 <b>Main Menu</b>\n\nWhat would you like to do today?",
        reply_markup=main_keyboard(),
        parse_mode="HTML",
    )


@router.message(Command("help"))
async def help_handler(message: Message, state: FSMContext) -> None:
    """Explain the bot commands and supported repository search inputs."""
    await state.clear()
    await message.answer(
        "<b>GitHub Downloader — Help</b>\\n\\n"
        "Send a public GitHub repository link or search by owner/repository, "
        "project name, or keywords.\\n\\n"
        "<b>Commands</b>\\n"
        "/start — Open the bot\\n"
        "/help — Show this help message\\n"
        "/repo — Search GitHub repositories\\n"
        "/menu — Open the main menu\\n\\n"
        "After selecting a repository, you can download its source code, "
        "browse releases, view its README, or save it to Favorites.",
        reply_markup=main_keyboard(),
        parse_mode="HTML",
        disable_web_page_preview=True,
    )
