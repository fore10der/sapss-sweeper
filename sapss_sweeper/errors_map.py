"""One mapping from Telegram/OS exceptions to actionable user-facing text.

Used by the chat-resolution, search and deletion paths so the same failure
always produces the same wording, and so the deletion path can report why it
stopped while keeping its exact already-deleted count.
"""

from __future__ import annotations

import asyncio

from pyrogram import errors

from . import ui

#: Flood family; every one of them carries ``.value`` = seconds to wait.
FLOOD_ERRORS = (
    errors.FloodWait,
    errors.FloodPremiumWait,
    errors.FloodTestPhoneWait,
    errors.SlowmodeWait,
)

#: A wait longer than this is reported to the user instead of blocking the CLI.
MAX_AUTO_WAIT_SECONDS = 600

#: Telegram said this account may not do it here.
PERMISSION_ERRORS = (
    errors.ChatAdminRequired,
    errors.ChatForbidden,
    errors.UserBannedInChannel,
    errors.Forbidden,
)

#: The credential itself stopped working.
SESSION_ERRORS = (
    errors.AuthKeyUnregistered,
    errors.AuthKeyDuplicated,
    errors.SessionRevoked,
    errors.SessionExpired,
    errors.Unauthorized,
)

_CHAT_ERRORS = {
    errors.PeerIdInvalid: (
        "Telegram has no such chat for this account; the account may never "
        "have joined it.",
        "Use a chat ID the account is a member of, or a public @username.",
    ),
    errors.ChatIdInvalid: (
        "Telegram rejected that chat ID.",
        "Re-check the numeric chat ID (channel IDs look like -100xxxxxxxxxx).",
    ),
    errors.UserIdInvalid: (
        "Telegram rejected that identifier: it is not a known chat.",
        "Enter a group, supergroup or channel ID or @username.",
    ),
    errors.UsernameNotOccupied: (
        "No public chat or user exists with that username.",
        "Check the spelling, or use the numeric chat ID.",
    ),
    errors.UsernameInvalid: (
        "That username is malformed.",
        "Enter it as @word, or use the numeric chat ID.",
    ),
}


def flood_seconds(exc: BaseException) -> int:
    """Seconds Telegram asks us to wait, or 0 when this is not a flood error."""
    return getattr(exc, "value", 0) or 0


async def wait_for_flood(exc: BaseException, waited_once: bool) -> bool:
    """Sleep the required flood delay; report a clear outcome when we will not.

    Returns ``True`` when the caller should retry the same request, ``False``
    when the caller must stop and report.
    """
    seconds = flood_seconds(exc)
    if waited_once:
        ui.error(
            f"Telegram repeated its rate limit ({seconds} s) after we already "
            "waited once.",
            "Stop here and try again later; partial results are reported below.",
        )
        return False
    if seconds > MAX_AUTO_WAIT_SECONDS:
        ui.error(
            f"Telegram asks for a {seconds} s wait before the next request.",
            "Come back in about "
            f"{seconds // 60 + 1} minute(s) and search or delete again.",
        )
        return False
    ui.warn(f"Telegram rate limit: waiting {seconds} s before retrying.")
    await asyncio.sleep(seconds)
    return True


def describe(exc: BaseException) -> tuple[str, str]:
    """(problem, action) for an exception the caller is about to report."""
    for error_type, messages in _CHAT_ERRORS.items():
        if isinstance(exc, error_type):
            return messages
    if isinstance(exc, FLOOD_ERRORS):
        return (
            f"Telegram rate limited this request ({flood_seconds(exc)} s wait).",
            "Try again once the wait has passed.",
        )
    if isinstance(exc, SESSION_ERRORS):
        return (
            "The Telegram session is no longer valid for this account.",
            "Run the program again and log in when prompted; Telegram can revoke "
            "or expire a saved session at any time.",
        )
    if isinstance(exc, PERMISSION_ERRORS):
        return (
            "Telegram refused: this account does not have the required "
            "permission in that chat.",
            "Pick a chat where the account may delete messages, or ask an "
            "administrator to grant the permission.",
        )
    if isinstance(exc, (ConnectionError, OSError, asyncio.TimeoutError)):
        return (
            "The request to Telegram failed, most likely a network problem.",
            "Check your connection and try again.",
        )
    if isinstance(exc, errors.RPCError):
        return (f"Telegram rejected the request: {exc.MESSAGE}", "Follow the message above and try again.")
    return (f"Unexpected error: {type(exc).__name__}: {exc}", "Try again; if it persists, report this message.")
