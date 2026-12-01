"""Private on-disk state for the Telegram session.

The session is a Pyrogram SQLite database. It contains the account's auth key,
so it is kept outside the repository in a per-user data directory. The
directory is mode 700 and the session files are mode 600.

The location can be overridden with ``SAPSS_SWEEPER_DATA_DIR`` (useful for
tests and for a server-specific home directory). ``XDG_DATA_HOME`` is honoured
when set; otherwise the default is ``~/.local/share/sapss-sweeper``.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

APP_DIR_NAME = "sapss-sweeper"
SESSION_STEM = "sapss-sweeper"
SESSION_SUFFIX = ".session"
DATA_DIR_ENV = "SAPSS_SWEEPER_DATA_DIR"

#: SQLite side files that may accompany the session while the CLI is running.
_SESSION_SIDECARS = ("-wal", "-shm", "-journal")


def data_dir() -> Path:
    """Directory that holds the session, outside the repository."""
    override = os.environ.get(DATA_DIR_ENV)
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
    return base / APP_DIR_NAME


def session_path() -> Path:
    """Path of the Pyrogram SQLite session file."""
    return data_dir() / (SESSION_STEM + SESSION_SUFFIX)


def session_files() -> list[Path]:
    """The session file and every SQLite side file that may exist beside it."""
    base = session_path()
    return [base, *(Path(str(base) + suffix) for suffix in _SESSION_SIDECARS)]


def has_session() -> bool:
    return session_path().is_file()


def prepare_data_dir() -> Path:
    """Create the private data directory and enforce owner-only access."""
    path = data_dir()
    if path.is_symlink():
        raise OSError(f"{path} is a symbolic link; refusing to use it for session storage")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode):
        raise OSError(f"{path} is not a directory")
    if info.st_uid != os.getuid():
        raise OSError(f"{path} is not owned by the current user")
    os.chmod(path, 0o700)
    return path


def harden() -> None:
    """Set the directory to 700 and every existing session file to 600."""
    os.chmod(data_dir(), 0o700)
    for path in session_files():
        if path.is_symlink():
            continue
        try:
            os.chmod(path, 0o600)
        except FileNotFoundError:
            continue


def discard_session() -> None:
    """Remove the session and its side files after Telegram rejects them."""
    for path in session_files():
        try:
            path.unlink()
        except FileNotFoundError:
            continue


def lock_down_umask() -> None:
    """Make anything this process creates owner-only by default."""
    os.umask(0o077)
