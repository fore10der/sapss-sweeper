"""Chat selection loop: prompt, classify, resolve, retry."""

from __future__ import annotations

from pyrogram.types import Chat

from . import chat_validate, ui

QUIT = {"q", "quit"}


async def select_chat(client) -> Chat | None:
    """Return a sweepable chat, or ``None`` when the user quits.

    Every rejected identifier - malformed, unknown, inaccessible, banned or
    unsupported type - prints an actionable error and asks again, so the only
    ways out of this loop are a usable chat or an explicit quit.
    """
    while True:
        raw = ui.prompt("Chat ID or @username (or 'q' to quit):")
        if raw.lower() in QUIT:
            return None
        if not raw:
            ui.error(
                "A chat identifier is required.",
                "Enter a numeric chat ID such as -1001234567890, a public @username, or 'q' to quit.",
            )
            continue

        identifier = chat_validate.normalize(raw)
        if identifier is None:
            ui.error(
                f"'{raw}' is not a chat identifier this tool understands.",
                "Enter a numeric chat ID such as -1001234567890, a public @username, or a t.me link.",
            )
            continue

        result = await chat_validate.resolve(client, identifier)
        if result.ok:
            chat = result.chat
            ui.info(f"Selected {chat.type.value}: {chat.title or chat.id} (ID {chat.id}).")
            return chat
