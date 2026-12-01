"""Persistence, permission and reauthentication behavior that must not regress."""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from pyrogram import errors
from pyrogram.storage import SQLiteStorage

from sapss_sweeper import app, auth, storage


class _Me:
    id = 42
    first_name = "Tester"


class _FakeClient:
    def __init__(self, failure: BaseException | None = None) -> None:
        self.me = _Me()
        self.failure = failure
        self.started = False
        self.stopped = False

    async def start(self):
        if self.failure is not None:
            raise self.failure
        self.started = True
        return self

    async def get_me(self):
        return self.me

    async def stop(self) -> None:
        self.stopped = True

    async def disconnect(self) -> None:
        pass


class _FakeInteractiveClient(_FakeClient):
    def __init__(self) -> None:
        super().__init__()
        self.user_id_value = None
        self.storage = SimpleNamespace(user_id=self._user_id)
        self.initialized = False

    async def connect(self):
        storage.prepare_data_dir()
        storage.session_path().write_bytes(b"placeholder")
        return False

    async def _user_id(self):
        return self.user_id_value

    async def send_code(self, phone_number: str):
        return SimpleNamespace(phone_code_hash="hash")

    async def sign_in(self, phone_number: str, phone_code_hash: str, code: str):
        self.user_id_value = 42
        return self.me

    async def initialize(self) -> None:
        self.initialized = True


class AuthPersistenceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._old_data_dir = os.environ.get(storage.DATA_DIR_ENV)
        self._temp = tempfile.TemporaryDirectory()
        os.environ[storage.DATA_DIR_ENV] = str(Path(self._temp.name) / "state")

    def tearDown(self) -> None:
        if self._old_data_dir is None:
            os.environ.pop(storage.DATA_DIR_ENV, None)
        else:
            os.environ[storage.DATA_DIR_ENV] = self._old_data_dir
        self._temp.cleanup()

    def test_private_directory_and_session_file_permissions(self) -> None:
        directory = storage.prepare_data_dir()
        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)

        session_file = storage.session_path()
        session_file.write_bytes(b"placeholder")
        os.chmod(session_file, 0o644)

        storage.harden()

        self.assertEqual(stat.S_IMODE(session_file.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)

    def test_default_data_dir_is_outside_the_repository(self) -> None:
        with patch.dict(os.environ, {storage.DATA_DIR_ENV: "", "XDG_DATA_HOME": ""}):
            default = storage.data_dir().resolve()

        repository = Path(__file__).resolve().parents[1]
        self.assertEqual(default, (Path.home() / ".local" / "share" / "sapss-sweeper").resolve())
        self.assertFalse(default.is_relative_to(repository))

    async def test_authenticated_client_enters_chat_selection(self) -> None:
        client = _FakeClient()
        chat = SimpleNamespace(id=-100, title="Test chat")

        with (
            patch.object(app.auth, "authenticate", AsyncMock(return_value=client)),
            patch.object(
                app.chat_select, "select_chat", AsyncMock(side_effect=[chat, None])
            ) as select,
            patch.object(app, "sweep_chat", AsyncMock()) as sweep,
            patch.object(app.ui, "quiet_library_logging"),
            patch.object(app.ui, "info"),
        ):
            exit_code = await app.run()

        self.assertEqual(exit_code, 0)
        self.assertEqual(select.await_count, 2)
        sweep.assert_awaited_once_with(client, chat)
        self.assertTrue(client.stopped)

    async def test_real_pyrogram_session_file_survives_storage_close(self) -> None:
        state = storage.prepare_data_dir()
        store = SQLiteStorage("sapss-sweeper", workdir=state, in_memory=False)
        await store.open()
        await store.close()

        self.assertTrue(storage.has_session())
        storage.harden()
        self.assertEqual(stat.S_IMODE(storage.session_path().stat().st_mode), 0o600)

    def test_build_client_uses_the_private_session_file(self) -> None:
        workdir = storage.prepare_data_dir()
        client = auth._build_client(12345, "a" * 32, workdir)
        try:
            self.assertFalse(client.in_memory)
            self.assertEqual(Path(client.storage.database), storage.session_path())
        finally:
            client.executor.shutdown(wait=False)

    async def test_saved_session_is_reused_without_any_prompt(self) -> None:
        storage.prepare_data_dir()
        storage.session_path().write_bytes(b"placeholder")
        client = _FakeClient()

        with (
            patch.object(auth, "_build_client", return_value=client) as build,
            patch.object(auth, "_login", AsyncMock()) as login,
            patch.object(auth.ui, "prompt", side_effect=AssertionError("must not prompt")),
            patch.object(auth.ui, "secret_prompt", side_effect=AssertionError("must not prompt")),
            patch.object(auth.ui, "info"),
        ):
            authenticated = await auth.authenticate()

        self.assertIs(authenticated, client)
        self.assertTrue(client.started)
        build.assert_called_once_with(None, None, storage.data_dir())
        login.assert_not_awaited()
        self.assertEqual(stat.S_IMODE(storage.session_path().stat().st_mode), 0o600)

    async def test_revoked_session_is_discarded_and_reauth_is_offered(self) -> None:
        storage.prepare_data_dir()
        storage.session_path().write_bytes(b"placeholder")
        client = _FakeClient(failure=errors.AuthKeyUnregistered())
        reauthenticated = _FakeClient()
        messages: list[tuple[str, str]] = []

        with (
            patch.object(auth, "_build_client", return_value=client),
            patch.object(auth, "_login", AsyncMock(return_value=reauthenticated)) as login,
            patch.object(
                auth.ui,
                "error",
                side_effect=lambda problem, action: messages.append((problem, action)),
            ),
            patch.object(auth.ui, "info"),
        ):
            authenticated = await auth.authenticate()

        self.assertIs(authenticated, reauthenticated)
        login.assert_awaited_once()
        self.assertFalse(storage.has_session())
        self.assertTrue(client.stopped)
        self.assertTrue(any("no longer valid" in problem for problem, _ in messages))
        self.assertTrue(any("Log in again" in action for _, action in messages))

    async def test_session_string_is_redacted_from_error_output(self) -> None:
        secret = "1BVtsOK" + "x" * 200
        client = _FakeClient(failure=RuntimeError(f"boom {secret}"))
        captured: list[str] = []

        def capture(*args, **kwargs) -> None:
            captured.append(" ".join(str(arg) for arg in args))

        with (
            patch.object(auth, "_build_client", return_value=client),
            patch.object(auth, "_ask_api_credentials", return_value=(12345, "a" * 32)),
            patch.object(auth.ui, "secret_prompt", side_effect=[secret, ""]),
            patch("builtins.print", side_effect=capture),
        ):
            authenticated = await auth.authenticate()

        self.assertIsNone(authenticated)
        self.assertNotIn(secret, "\n".join(captured))

    async def test_fresh_account_completes_interactive_login_and_saves_session(self) -> None:
        client = _FakeInteractiveClient()
        secret_prompts: list[str] = []

        def secret_prompt(text: str) -> str:
            secret_prompts.append(text)
            if "Session string" in text:
                return ""
            if "Confirmation code" in text:
                return "12345"
            raise AssertionError(f"unexpected secret prompt: {text}")

        with (
            patch.object(auth, "_build_client", return_value=client),
            patch.object(auth, "_ask_api_credentials", return_value=(12345, "a" * 32)),
            patch.object(auth.ui, "secret_prompt", side_effect=secret_prompt),
            patch.object(auth.ui, "prompt", return_value="+15551234567"),
            patch.object(auth.ui, "register_secret"),
            patch.object(auth.ui, "info"),
        ):
            authenticated = await auth.authenticate()

        self.assertIs(authenticated, client)
        self.assertTrue(client.initialized)
        self.assertTrue(storage.has_session())
        self.assertEqual(stat.S_IMODE(storage.session_path().stat().st_mode), 0o600)
        self.assertTrue(any("Confirmation code" in text for text in secret_prompts))

    async def test_missing_session_starts_a_fresh_login(self) -> None:
        reauthenticated = _FakeClient()

        with (
            patch.object(auth, "_login", AsyncMock(return_value=reauthenticated)) as login,
            patch.object(auth.ui, "info"),
        ):
            authenticated = await auth.authenticate()

        self.assertIs(authenticated, reauthenticated)
        login.assert_awaited_once_with(storage.prepare_data_dir())
