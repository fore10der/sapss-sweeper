"""Which native-search matches this account may actually delete.

Pure functions: no I/O, so the rule set can be read and reviewed on its own.
The permission question is always answered by Telegram (chat member status and
admin privileges), never guessed.
"""

from __future__ import annotations

from pyrogram.enums import ChatMemberStatus

from . import ui
from .search import Match

GRANTING_STATUSES = {ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR}


async def can_delete_others(client, chat) -> bool:
    """True when Telegram grants this account deletion of others' messages."""
    try:
        member = await client.get_chat_member(chat.id, client.me.id)
    except Exception as exc:  # noqa: BLE001 - degrade to own-messages-only, never crash
        ui.warn(
            f"Could not read your permissions in this chat ({exc.__class__.__name__}); "
            "assuming no permission to delete other users' messages."
        )
        return False

    privileges = getattr(member, "privileges", None)
    if member.status not in GRANTING_STATUSES or privileges is None:
        return False
    return bool(privileges.can_delete_messages)


def split_eligible(
    matches: list[Match],
    me_id: int,
    delete_all: bool,
) -> tuple[list[int], int, int]:
    """Return ``(eligible_ids, total, skipped)`` for the confirmed deletion set.

    - ``delete_all``: Telegram granted deletion of other users' messages, so
      every match is eligible, including other authors' messages and
      channel-attributed posts.
    - otherwise: only matches authored by this account, and channel-attributed
      posts are excluded outright - Telegram attributes them to the channel, so
      they need the delete-all permission above to be removable.
    """
    total = len(matches)
    if delete_all:
        eligible = [match.message_id for match in matches]
    else:
        eligible = [
            match.message_id
            for match in matches
            if not match.is_channel_post and match.from_user_id == me_id
        ]
    return sorted(eligible), total, total - len(eligible)
