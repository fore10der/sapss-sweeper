"""Interactive flow: authenticate, pick a chat, search, confirm, delete, repeat."""

from __future__ import annotations

from . import auth, chat_select, confirm, delete, eligibility, search, ui


async def sweep_chat(client, chat) -> None:
    """Search/confirm/delete loop for one chat until the user changes chat."""
    while True:
        matches = await search.search_messages(client, chat)
        if matches is None:
            return

        delete_all = await eligibility.can_delete_others(client, chat)
        eligible_ids, total, skipped = eligibility.split_eligible(matches, client.me.id, delete_all)

        if not eligible_ids:
            ui.warn(
                f"None of the {total} matching message(s) can be deleted by this account: "
                "Telegram has not granted it permission to delete other users' messages, and "
                "none of the matches are authored by you. Nothing will be deleted."
            )
            continue

        confirm.report_counts(len(eligible_ids), total, skipped)
        if not confirm.confirm_deletion(len(eligible_ids), chat.title or str(chat.id)):
            ui.info("Cancelled. Nothing was deleted.")
            continue

        report = await delete.delete_ids(client, chat, eligible_ids, skipped=skipped)
        ui.info(report.summary())


async def run() -> int:
    """Full session: user-API auth, then chat selection until quit."""
    ui.quiet_library_logging()
    client = await auth.authenticate()
    if client is None:
        ui.info("Not logged in. Nothing to do.")
        return 0
    try:
        while True:
            chat = await chat_select.select_chat(client)
            if chat is None:
                break
            await sweep_chat(client, chat)
    finally:
        await client.stop()
    ui.info("Bye.")
    return 0
