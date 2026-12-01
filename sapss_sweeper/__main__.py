"""``python -m sapss_sweeper`` entry point."""

from __future__ import annotations

import asyncio
import sys

from . import app, storage, ui


def main() -> None:
    storage.lock_down_umask()
    try:
        sys.exit(asyncio.run(app.run()))
    except ui.SessionEnded:
        print("\nInput ended; exiting.")
        sys.exit(0)
    except KeyboardInterrupt:
        print("\nCancelled.")
        sys.exit(130)
    except Exception as exc:  # noqa: BLE001 - the CLI must never dump a traceback
        ui.error(f"Unexpected failure: {type(exc).__name__}: {exc}", "Try again; if it persists, report this message.")
        sys.exit(1)


if __name__ == "__main__":
    main()
