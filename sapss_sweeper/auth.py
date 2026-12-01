"""Interactive authentication against the Telegram user API.

The user API is the only way in: no bot tokens.

Authorization is stored in a private Pyrogram session file on this machine
(``~/.local/share/sapss-sweeper/sapss-sweeper.session`` by default). A later
run reuses it without asking for a login code or two-factor password, and the
CLI does not need to stay running between uses. The session file is created
with owner-only permissions and is never printed or exported.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from pyrogram import Client, errors, types

from . import errors_map, storage, ui

CLIENT_NAME = "sapss-sweeper"


def _build_client(api_id: int | None, api_hash: str | None, workdir: Path) -> Client:
    return Client(
        CLIENT_NAME,
        api_id=api_id,
        api_hash=api_hash,
        workdir=str(workdir),
        in_memory=False,
    )


async def _shutdown(client: Client) -> None:
    """Best-effort teardown of a half-started client."""
    try:
        await client.stop()
    except Exception:  # noqa: BLE001 - teardown must never mask the real failure
        try:
            await client.disconnect()
        except Exception:  # noqa: BLE001
            pass


def _secure_session() -> bool:
    """Enforce 700/600 on the state directory, or report why we cannot."""
    try:
        storage.harden()
    except OSError as exc:
        ui.error(
            f"The Telegram session could not be secured ({exc.strerror or exc}).",
            f"Check ownership and permissions on {storage.data_dir()}; the tool will not "
            "use a session it cannot protect.",
        )
        return False
    return True


def _discard_invalid_session(problem: str, action: str) -> None:
    """Remove a session Telegram rejected, then explain how to log in again."""
    try:
        storage.discard_session()
    except OSError as exc:
        ui.error(
            f"{problem} The files could not be removed ({exc.strerror or exc}).",
            f"Delete the session files in {storage.data_dir()} and run again.",
        )
        return
    ui.error(problem, action)


async def _login_with_session(
    api_id: int, api_hash: str, session_string: str, workdir: Path
) -> Client | None:
    """Authenticate with a Pyrogram-compatible session string."""
    client = _build_client(api_id, api_hash, workdir)
    try:
        await client.start()
        await client.get_me()
    except errors.Unauthorized:
        await _shutdown(client)
        _discard_invalid_session(
            "That session string is no longer authorized for this account.",
            "Paste a fresh session string, or press Enter at the session "
            "prompt to log in interactively.",
        )
        return None
    except (errors.BadRequest, ValueError) as exc:
        await _shutdown(client)
        _discard_invalid_session(
            f"The session string could not be used ({exc.__class__.__name__}).",
            "Paste a complete Pyrogram-compatible session string, or press "
            "Enter at the session prompt to log in interactively.",
        )
        return None
    except Exception as exc:  # noqa: BLE001 - network/API failures keep the user in the CLI
        await _shutdown(client)
        problem, action = errors_map.describe(exc)
        ui.error(problem, action)
        return None
    return client


async def _ask_code(phone_number: str, phone_code_hash: str, client: Client) -> types.User | None:
    """Prompt for the confirmation code (hidden) and complete sign-in."""
    while True:
        code = ui.secret_prompt("Confirmation code (hidden):")
        if not code:
            ui.error(
                "The confirmation code cannot be empty.",
                "Type the code Telegram sent, or Ctrl-C to quit.",
            )
            continue
        try:
            return await client.sign_in(phone_number, phone_code_hash, code)
        except errors.SessionPasswordNeeded:
            password = ui.secret_prompt("Two-factor password (hidden):")
            try:
                return await client.check_password(password)
            except errors.PasswordHashInvalid:
                ui.error(
                    "That two-factor password is incorrect.",
                    "Re-enter the password, or reset it inside an official Telegram client.",
                )
                continue
        except errors.PhoneCodeInvalid:
            ui.error(
                "Telegram rejected that confirmation code.",
                "Enter the code exactly as Telegram sent it.",
            )
        except errors.PhoneCodeExpired:
            ui.error(
                "That confirmation code expired.",
                "Run the login again to get a fresh code from Telegram.",
            )
            return None


async def _login_interactively(api_id: int, api_hash: str, workdir: Path) -> Client | None:
    """Run Telegram's user-account login flow and save the session on disk."""
    client = _build_client(api_id, api_hash, workdir)
    try:
        await client.connect()
        if await client.storage.user_id():
            await client.initialize()
            client.me = await client.get_me()
            return client

        while True:
            phone_number = ui.prompt("Phone number (international format, e.g. +15551234567):")
            if not phone_number:
                ui.error(
                    "A phone number is required to log in.",
                    "Enter it in international format, or Ctrl-C to quit.",
                )
                continue
            ui.register_secret(phone_number)
            try:
                ui.info("Requesting a Telegram confirmation code.")
                sent_code = await client.send_code(phone_number)
            except errors.PhoneNumberInvalid:
                ui.error(
                    "Telegram did not accept that phone number.",
                    "Re-enter it in international format, e.g. +15551234567.",
                )
                continue
            except errors_map.FLOOD_ERRORS as exc:
                ui.info(
                    "Telegram rate limited the confirmation-code request: "
                    f"wait {errors_map.flood_seconds(exc)} seconds."
                )
                if not await errors_map.wait_for_flood(exc, False):
                    await _shutdown(client)
                    return None
                continue
            except Exception as exc:  # noqa: BLE001
                problem, action = errors_map.describe(exc)
                ui.error(problem, action)
                await _shutdown(client)
                return None
            break

        ui.info(
            "Telegram accepted the confirmation-code request: "
            f"type={getattr(sent_code, 'type', None)}, "
            f"next_type={getattr(sent_code, 'next_type', None)}, "
            f"timeout={getattr(sent_code, 'timeout', None)} seconds. "
            "Acceptance does not confirm delivery."
        )
        signed_in = await _ask_code(phone_number, sent_code.phone_code_hash, client)

        if isinstance(signed_in, types.TermsOfService):
            ui.error(
                "This Telegram account has not accepted the Terms of Service yet.",
                "Open an official Telegram client, accept the terms, then run this program again.",
            )
            await _shutdown(client)
            return None
        if signed_in is None:
            await _shutdown(client)
            return None

        await client.initialize()
        client.me = await client.get_me()
        return client
    except errors.ApiIdInvalid:
        await _shutdown(client)
        _discard_invalid_session(
            "Telegram rejected the API_ID/API_HASH.",
            "Re-enter the credentials from https://my.telegram.org on the next run.",
        )
        return None
    except sqlite3.Error as exc:
        await _shutdown(client)
        ui.error(
            f"The session file could not be written ({exc}).",
            f"Check that {storage.data_dir()} is writable by this account and run again.",
        )
        return None
    except Exception as exc:  # noqa: BLE001
        problem, action = errors_map.describe(exc)
        ui.error(problem, action)
        await _shutdown(client)
        return None


async def _resume_saved(workdir: Path) -> Client | None:
    """Reuse the saved session, or remove it and report that login is needed."""
    # A saved session embeds its API ID and auth key, so no credentials are
    # needed to reuse it. API credentials are only requested for a new login.
    client = _build_client(None, None, workdir)
    try:
        await client.start()
    except errors.AuthKeyDuplicated:
        await _shutdown(client)
        _discard_invalid_session(
            "Telegram invalidated the saved authorization because its key was used elsewhere.",
            "Log in again when asked; do not copy this session file to another machine.",
        )
        return None
    except errors_map.SESSION_ERRORS:
        await _shutdown(client)
        _discard_invalid_session(
            "The saved Telegram authorization is no longer valid: Telegram revoked or expired it.",
            "Log in again when asked; a saved session does not prevent Telegram from revoking it.",
        )
        return None
    except AttributeError:
        await _shutdown(client)
        _discard_invalid_session(
            "The saved session is incomplete and cannot be reused.",
            "Log in again when asked; the incomplete session file was removed.",
        )
        return None
    except (sqlite3.Error, ValueError) as exc:
        await _shutdown(client)
        _discard_invalid_session(
            f"The saved Telegram session file could not be read ({exc.__class__.__name__}).",
            "Log in again when asked; the unreadable session file was removed.",
        )
        return None
    except Exception as exc:  # noqa: BLE001 - keep the saved session for a later retry
        await _shutdown(client)
        problem, action = errors_map.describe(exc)
        ui.error(problem, action)
        return None

    if client.me is None:
        await _shutdown(client)
        _discard_invalid_session(
            "The saved Telegram authorization did not return an account.",
            "Log in again when asked.",
        )
        return None

    if not _secure_session():
        await _shutdown(client)
        return None

    ui.info(
        f"Using the saved Telegram authorization for {client.me.first_name} "
        f"(account ID {client.me.id})."
    )
    return client


def _ask_api_credentials() -> tuple[int, str] | None:
    """Ask for the API ID/hash once, when a new login or reauthentication is needed."""
    while True:
        api_id_text = ui.prompt("API_ID (from my.telegram.org):")
        if api_id_text.lower() in {"q", "quit"}:
            return None
        try:
            api_id = int(api_id_text)
            if api_id <= 0:
                raise ValueError
        except ValueError:
            ui.error(
                "API_ID must be a positive integer.",
                "Copy the Api_id number from https://my.telegram.org and try again.",
            )
            continue

        api_hash = ui.secret_prompt("API_HASH (input hidden):")
        if len(api_hash) != 32 or any(char not in "0123456789abcdefABCDEF" for char in api_hash):
            ui.error(
                "API_HASH must be exactly 32 hexadecimal characters.",
                "Re-enter the api_hash from https://my.telegram.org.",
            )
            continue
        ui.register_secret(api_hash)
        return api_id, api_hash


async def _login(workdir: Path) -> Client | None:
    """Obtain a new authorization: optional session string, then interactive login."""
    credentials = _ask_api_credentials()
    if credentials is None:
        return None
    api_id, api_hash = credentials

    session_string = ui.secret_prompt(
        "Session string, optional - press Enter to log in interactively:"
    )
    if session_string:
        ui.register_secret(session_string)
        return await _login_with_session(api_id, api_hash, session_string, workdir)
    return await _login_interactively(api_id, api_hash, workdir)


async def authenticate() -> Client | None:
    """Reuse the saved session, or log in; ``None`` means there is nothing to do."""
    try:
        workdir = storage.prepare_data_dir()
    except OSError as exc:
        ui.error(
            f"Could not create the private session directory {storage.data_dir()} "
            f"({exc.strerror or exc}).",
            "Point SAPSS_SWEEPER_DATA_DIR at a directory only this OS user can access, "
            "or fix that directory's ownership and permissions.",
        )
        return None

    if storage.has_session():
        client = await _resume_saved(workdir)
        if client is not None:
            return client
        if storage.has_session():
            # Transient failure (for example a network problem): keep the
            # saved authorization for the next run instead of deleting it.
            return None
        # Telegram rejected the saved authorization and it was removed; fall
        # through so the user can authenticate again in this same run.

    client = await _login(workdir)
    if client is None:
        return None
    if not _secure_session():
        await _shutdown(client)
        return None
    ui.info(f"Logged in as {client.me.first_name} (account ID {client.me.id}).")
    return client
