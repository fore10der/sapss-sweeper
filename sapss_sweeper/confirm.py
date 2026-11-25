"""The pre-deletion count display and the explicit confirmation gate."""

from __future__ import annotations

from . import ui

AFFIRMATIVE = {"yes", "y"}


def report_counts(eligible: int, total: int, skipped: int) -> None:
    """Show the match total and the deletable count as separate numbers."""
    ui.info(f"Found {total} matching message(s).")
    if eligible == total:
        ui.info(f"All {eligible} can be deleted by this account.")
    else:
        ui.info(f"Deletable by this account: {eligible} of {total} ({skipped} are not).")


def confirm_deletion(eligible: int, chat_title: str) -> bool:
    """Ask for an explicit yes naming the count. Only 'yes'/'y' accepts.

    Called only when ``eligible > 0``: a zero-eligible search is explained by
    the caller and must never produce a destructive prompt.
    """
    assert eligible > 0, "never prompt destructively for an empty deletion set"
    try:
        answer = ui.prompt(
            f"Delete {eligible} message(s) from '{chat_title}'? This cannot be undone. "
            "Type 'yes' to delete, anything else to cancel:"
        )
    except (ui.SessionEnded, KeyboardInterrupt):
        # No answer is not consent.
        return False
    return answer.lower() in AFFIRMATIVE
