"""Resolve a chat identifier into a group/supergroup/channel we can act on."""

from __future__ import annotations

from dataclasses import dataclass

from pyrogram.enums import ChatType
from pyrogram.types import Chat

from . import errors_map, ui

#: Chats this tool can sweep. Users and bots are rejected on purpose.
SWEEPABLE_TYPES = {ChatType.GROUP, ChatType.SUPERGROUP, ChatType.CHANNEL}


@dataclass
class Resolve:
    chat: Chat | None

    @property
    def ok(self) -> bool:
        return self.chat is not None


def normalize(raw: str) -> int | str | None:
    """Turn user input into a library-usable identifier, or ``None``.

    Accepts numeric chat IDs (including ``-100xxxxxxxxxx`` channel IDs),
    ``@username`` and ``t.me/username`` links.
    """
    value = raw.strip()
    if not value:
        return None
    if value.startswith("@"):
        username = value[1:]
    elif "t.me/" in value:
        username = value.split("t.me/", 1)[1].split("/")[0]
    elif value.lstrip("-").isdigit():
        try:
            return int(value)
        except ValueError:
            return None
    else:
        return None
    if len(username) >= 5 and all(ch.isalnum() or ch == "_" for ch in username):
        return f"@{username}"
    return None


async def resolve(client, identifier: int | str) -> Resolve:
    """Resolve *identifier*, reporting why it was rejected when it fails.

    A flood wait is honoured once; every other failure prints the corrective
    action and returns an unsuccessful result so the caller re-prompts.
    """
    waited_once = False
    while True:
        try:
            chat = await client.get_chat(identifier)
        except errors_map.FLOOD_ERRORS as exc:
            if not await errors_map.wait_for_flood(exc, waited_once):
                return Resolve(None)
            waited_once = True
            continue
        except Exception as exc:  # noqa: BLE001 - every failure must return to chat selection
            problem, action = errors_map.describe(exc)
            ui.error(f"Could not open chat {identifier}: {problem}", action)
            return Resolve(None)

        if chat.type not in SWEEPABLE_TYPES:
            ui.error(
                f"'{chat.title or identifier}' is a {chat.type.value}; this tool only sweeps "
                "groups, supergroups and channels.",
                "Enter the ID or @username of a group, supergroup or channel.",
            )
            return Resolve(None)

        return Resolve(chat)
