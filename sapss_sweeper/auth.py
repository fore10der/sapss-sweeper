"""Interactive authentication against the Telegram user API.

The user API is the only way in: no bot tokens. Credentials are asked for on
every run and nothing is persisted (``in_memory=True``), so a run leaves no
session file and no credential in the transcript.
"""

from __future__ import annotations

from pyrogram import Client, errors, types

from . import errors_map, ui

CLIENT_NAME = "sapss-sweeper"


def _build_client(api_id: int, api_hash: str, session_string: str) -> Client:
    return Client(
        CLIENT_NAME,
        api_id=api_id,
        api_hash=api_hash,
        session_string=session_string or None,
        in_memory=True,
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


async def _login_with_session(api_id: int, api_hash: str, session_string: str) -> Client | None:
    """Authenticate with a Pyrogram-compatible session string."""
    client = _build_client(api_id, api_hash, session_string)
    try:
        await client.start()
        await client.get_me()
    except errors.Unauthorized:
        await _shutdown(client)
        ui.error(
            "That session string is no longer authorized for this account.",
            "Paste a fresh session string, or press Enter at the session "
            "prompt to log in interactively.",
        )
        return None
    except (errors.BadRequest, ValueError) as exc:
        await _shutdown(client)
        ui.error(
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


async def _login_interactively(api_id: int, api_hash: str) -> Client | None:
    """Run Telegram's user-account login flow for this run only."""
    client = _build_client(api_id, api_hash, "")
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
                sent_code = await client.send_code(phone_number)
            except errors.PhoneNumberInvalid:
                ui.error(
                    "Telegram did not accept that phone number.",
                    "Re-enter it in international format, e.g. +15551234567.",
                )
                continue
            except errors_map.FLOOD_ERRORS as exc:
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

        ui.info("Telegram has sent a confirmation code to this account's devices or SMS.")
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
    except Exception as exc:  # noqa: BLE001
        problem, action = errors_map.describe(exc)
        ui.error(problem, action)
        await _shutdown(client)
        return None


async def authenticate() -> Client | None:
    """Prompt for credentials and return a started client, or ``None`` to quit."""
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

        session_string = ui.secret_prompt("Session string, optional - press Enter to log in interactively:")
        if session_string:
            ui.register_secret(session_string)
            client = await _login_with_session(api_id, api_hash, session_string)
        else:
            client = await _login_interactively(api_id, api_hash)

        if client is not None:
            ui.info(f"Logged in as {client.me.first_name} (account ID {client.me.id}).")
            return client
