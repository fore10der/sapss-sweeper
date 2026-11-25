"""Telegram native search inside the selected chat.

Nothing here filters message text: whatever Telegram's search returns is the
match set. Authorship is recorded only so the eligibility rule can decide what
the account may actually delete.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import errors_map, ui

CHANGE_CHAT = {"c", "change", "change chat"}


@dataclass(frozen=True)
class Match:
    message_id: int
    from_user_id: int | None
    #: True when the post is attributed to the chat (channel) rather than a user.
    is_channel_post: bool


async def collect_matches(client, chat, query: str) -> tuple[list[Match] | None, bool]:
    """Run Telegram's native search once.

    Returns ``(matches, fatal)``: ``matches`` is ``None`` when the request
    could not run, and ``fatal`` marks lost session or chat access, which the
    caller turns into "return to chat selection" instead of another search.
    """
    matches: dict[int, Match] = {}
    waited_once = False
    while True:
        try:
            async for message in client.search_messages(chat.id, query):
                if message is None or message.id is None:
                    continue
                matches[message.id] = Match(
                    message_id=message.id,
                    from_user_id=message.from_user.id if message.from_user else None,
                    is_channel_post=message.sender_chat is not None,
                )
        except errors_map.FLOOD_ERRORS as exc:
            if not await errors_map.wait_for_flood(exc, waited_once):
                return None, False
            waited_once = True
            continue
        except Exception as exc:  # noqa: BLE001 - a failed search must not crash the CLI
            problem, action = errors_map.describe(exc)
            ui.error(f"Search failed: {problem}", action)
            fatal = isinstance(exc, (errors_map.SESSION_ERRORS, errors_map.PERMISSION_ERRORS))
            return None, fatal
        return list(matches.values()), False


async def search_messages(client, chat) -> list[Match] | None:
    """Prompt for a non-empty query and return the native matches.

    ``None`` means "leave this chat": the user typed the change-chat sentinel,
    or the search failed for a reason chat selection can recover from.
    """
    while True:
        query = ui.prompt(f"Search messages in '{chat.title or chat.id}' (or 'c' to change chat):")
        if query.lower() in CHANGE_CHAT:
            return None
        if not query:
            ui.error(
                "The search string cannot be empty.",
                "Type at least one character to search for, or 'c' to pick another chat.",
            )
            continue

        matches, fatal = await collect_matches(client, chat, query)
        if matches is None:
            if fatal:
                ui.error("This chat is no longer usable.", "You will be returned to chat selection.")
                return None
            continue
        if not matches:
            ui.info(f"No messages in this chat match \"{query}\".")
            continue
        ui.info(f"Telegram's native search found {len(matches)} matching message(s).")
        return matches
