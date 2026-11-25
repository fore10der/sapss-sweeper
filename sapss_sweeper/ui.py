"""Interactive console helpers: prompts, messages, and secret redaction.

Every piece of user-visible text in sapss-sweeper goes through this module so
that (a) errors always name the corrective action and (b) no credential can
reach the terminal or a log line by accident.
"""

from __future__ import annotations

import getpass
import logging
import sys

_REDACTED = "\u00abredacted\u00bb"
_secrets: list[str] = []


class SessionEnded(BaseException):
    """stdin is exhausted: the session is over, nothing was declined badly.

    Derives from BaseException so the many ``except Exception`` handlers that
    classify Telegram failures cannot mistake it for one of them.
    """


def register_secret(value: str | None) -> None:
    """Remember a credential so it can be scrubbed from any later output."""
    if value and len(value) >= 4:
        _secrets.append(value)


def redact(text: str) -> str:
    """Replace every registered credential found in *text*."""
    for secret in _secrets:
        if secret in text:
            text = text.replace(secret, _REDACTED)
    return text


def prompt(text: str) -> str:
    """Ask a visible question; the answer is stripped of surrounding space."""
    print(f"{text} ", end="", flush=True)
    try:
        return input().strip()
    except EOFError as exc:
        raise SessionEnded from exc


def secret_prompt(text: str) -> str:
    """Ask a question whose answer must never be echoed to the terminal."""
    try:
        return getpass.getpass(f"{text} ").strip()
    except EOFError as exc:
        raise SessionEnded from exc


def info(text: str) -> None:
    print(redact(text))


def warn(text: str) -> None:
    print(f"Note: {redact(text)}")


def error(problem: str, action: str) -> None:
    """Report a failure together with the action the user must take next."""
    print(f"Error: {redact(problem)}", file=sys.stderr, flush=True)
    print(f"Action: {redact(action)}", file=sys.stderr, flush=True)


def quiet_library_logging() -> None:
    """Keep the Telegram client from writing INFO chatter into the transcript."""
    for name in ("pyrogram", "pyrotgfork"):
        logging.getLogger(name).setLevel(logging.WARNING)
