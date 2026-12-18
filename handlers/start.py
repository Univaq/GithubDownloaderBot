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
        "🐙 <b>Welcome to GitHub Downloader!</b>\n\n"
        "Explore public GitHub projects and bring their files straight into Telegram.\n\n"
        "<b>What can I do?</b>\n"
        "🔎 <b>Find repositories</b> — search by project name, repository name, "
        "owner/repository, or keywords. You can also paste a GitHub link.\n"
        "📦 <b>Download source code</b> — get a repository as a ZIP archive.\n"
        "🚀 <b>Explore releases</b> — browse published releases and choose the assets "
        "you want to download.\n"
        "📄 <b>Read or download README</b> — view available README files and receive "
        "the selected document.\n"
        "⭐ <b>Save favorites</b> — keep useful repositories for quick access.\n"
        "🕘 <b>Recent searches</b> — revisit searches you made earlier.\n"
        "⏳ <b>Download queue</b> — downloads are processed in the background, "
        "with status and completion messages.\n\n"
        "<b>Try it now</b>\n"
        "Send a GitHub URL, for example:\n"
        "<code>https://github.com/owner/repository</code>\n"
        "Or search with a name such as <code>telegram bot</code> or "
        "<code>owner/repository</code>.\n\n"
        "Choose <b>Search GitHub</b> below to get started. Send /help anytime "
        "to see the guide and available commands.",
        reply_markup=main_keyboard(),
        parse_mode="HTML",
        disable_web_page_preview=True,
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
    """Explain the bot's features, search inputs, and commands."""
    await state.clear()
    await message.answer(
        "🐙 <b>GitHub Downloader — User Guide</b>\n\n"
        "<b>Discover GitHub projects</b>\n"
        "Search public repositories by project name, repository name, owner/repository, "
        "or keywords. You do not need the exact repository URL. You can also paste "
        "a GitHub repository link directly.\n\n"
        "<b>What you can do with a repository</b>\n"
        "📦 <b>Download source code:</b> receive the repository source as a ZIP archive.\n"
        "🚀 <b>Browse releases:</b> see published releases and select individual "
        "release assets to download.\n"
        "📄 <b>README:</b> browse available README files, view the available format "
        "options, and receive the selected README as a document.\n"
        "⭐ <b>Favorites:</b> save repositories and open them again later.\n"
        "🕘 <b>Recent searches:</b> find and repeat your previous searches.\n"
        "⏳ <b>Background downloads:</b> selected downloads enter a queue and are "
        "processed by the bot. You will receive progress, success, or error feedback.\n\n"
        "<b>How to search</b>\n"
        "Send any of these in the chat or use <b>Search GitHub</b> in the menu:\n"
        "• A project name: <code>telegram bot</code>\n"
        "• Keywords: <code>python downloader</code>\n"
        "• Owner and repository: <code>octocat/Hello-World</code>\n"
        "• A repository URL: <code>https://github.com/owner/repository</code>\n\n"
        "Choose a result to open its available actions. Use the buttons to go back, "
        "open the main menu, or choose another action.\n\n"
        "<b>Commands</b>\n"
        "/start — Welcome message and feature overview\n"
        "/help — Show this guide\n"
        "/repo — Start a repository search\n"
        "/menu — Open the main menu\n\n"
        "<b>Good to know</b>\n"
        "• The bot works with public GitHub repositories.\n"
        "• Search and downloads depend on GitHub API availability and rate limits.\n"
        "• A GitHub token is optional on the server; authenticated API requests can "
        "provide a higher API rate limit.\n"
        "• The maximum downloadable size and Telegram upload limits depend on the "
        "server configuration and the Telegram Bot API endpoint.\n\n"
        "Ready? Tap <b>Search GitHub</b> below or send a project name.",
        reply_markup=main_keyboard(),
        parse_mode="HTML",
        disable_web_page_preview=True,
    )
