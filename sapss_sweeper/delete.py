"""Batched deletion with honest accounting.

``client.delete_messages`` returns ``pts_count``, not a per-message verdict,
so the only basis for "deleted" is an accepted (exception-free) response. A
failing batch stops the run: earlier accepted batches stay counted, the
failing batch and everything after it are counted as failed.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import errors_map, ui

#: Maximum accepted size of channels.DeleteMessages / messages.DeleteMessages.
BATCH_SIZE = 100


@dataclass
class Report:
    deleted: int = 0
    skipped: int = 0
    failed: int = 0
    stopped_reason: str | None = None

    def summary(self) -> str:
        parts = [f"Deleted {self.deleted} message(s)"]
        if self.skipped:
            parts.append(f"{self.skipped} skipped as not deletable by this account")
        if self.failed:
            parts.append(f"{self.failed} failed")
        line = ", ".join(parts)
        if self.stopped_reason:
            line += f". Stopped early: {self.stopped_reason}"
        return line


def batches(ids: list[int], size: int = BATCH_SIZE) -> list[list[int]]:
    return [ids[i:i + size] for i in range(0, len(ids), size)]


async def delete_ids(client, chat, ids: list[int], skipped: int = 0) -> Report:
    """Delete *ids* in Telegram-supported batches. Never raises."""
    report = Report(skipped=skipped)
    for batch in batches(ids):
        waited_once = False
        while True:
            try:
                await client.delete_messages(chat.id, batch)
                report.deleted += len(batch)
                break
            except errors_map.FLOOD_ERRORS as exc:
                if await errors_map.wait_for_flood(exc, waited_once):
                    waited_once = True
                    continue
                report.failed += len(batch)
                report.stopped_reason = (
                    f"Telegram rate limit (wait {errors_map.flood_seconds(exc)} s)"
                )
                return report
            except Exception as exc:  # noqa: BLE001 - partial failure keeps exact totals
                problem, _action = errors_map.describe(exc)
                report.failed += len(batch)
                report.stopped_reason = problem
                return report
    return report
