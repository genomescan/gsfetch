import base64
import configparser
import os
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import requests

from gsfetch.helpers import credentials
from gsfetch.helpers.constants import API_CREDENTIALS_PAGE
from gsfetch.helpers.credentials import (
    ENV_CLIENT_ID,
    ENV_CLIENT_SECRET,
    ENV_CONFIG,
    CredentialError,
    Credentials,
    CredentialStore,
    configure_interactively,
    default_config_path,
    prompt_credentials,
    request_token,
    resolve_config_path,
    run_configure,
)

from .conftest import HOST, TOKEN_URL

posix_only = pytest.mark.skipif(
    os.name != "posix", reason="file permissions are only checked on posix"
)
CREDS = Credentials("my-id", "my-secret", "unit-source")


def valid_config() -> str:
    return f"[{HOST}]\nclient_id = file-id\nclient_secret = file-secret\n"


@pytest.fixture
def store(config_path: Path) -> CredentialStore:
    return CredentialStore(config_path, HOST)


@pytest.fixture
def fake_prompt(monkeypatch: pytest.MonkeyPatch) -> Callable[[str, str], None]:
    def _set(client_id: str, secret: str) -> None:
        monkeypatch.setattr("builtins.input", lambda _prompt="": client_id)
        monkeypatch.setattr(credentials.getpass, "getpass", lambda _prompt="": secret)

    return _set


def test_default_config_path_linux_xdg(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(credentials.sys, "platform", "linux")
    assert default_config_path() == tmp_path / "xdg" / "gsfetch" / "config.ini"


def test_default_config_path_linux_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(credentials.sys, "platform", "linux")
    monkeypatch.delenv("XDG_CONFIG_HOME")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    assert (
        default_config_path()
        == tmp_path / "home" / ".config" / "gsfetch" / "config.ini"
    )


def test_default_config_path_windows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(credentials.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    assert default_config_path() == tmp_path / "appdata" / "gsfetch" / "config.ini"


def test_default_config_path_windows_without_appdata(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(credentials.sys, "platform", "win32")
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    assert (
        default_config_path()
        == tmp_path / "home" / "AppData" / "Roaming" / "gsfetch" / "config.ini"
    )


def test_default_config_path_macos(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(credentials.sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    assert (
        default_config_path()
        == tmp_path
        / "home"
        / "Library"
        / "Application Support"
        / "gsfetch"
        / "config.ini"
    )


def test_resolve_config_path_cli(tmp_path: Path) -> None:
    assert resolve_config_path("cli.ini") == (tmp_path / "cli.ini").resolve()


def test_resolve_config_path_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(ENV_CONFIG, str(tmp_path / "env.ini"))
    assert resolve_config_path(None) == (tmp_path / "env.ini").resolve()


def test_resolve_config_path_cli_beats_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(ENV_CONFIG, str(tmp_path / "env.ini"))
    assert resolve_config_path("cli.ini") == (tmp_path / "cli.ini").resolve()


def test_resolve_config_path_expands_user(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    assert (
        resolve_config_path("~/gsfetch.ini")
        == (tmp_path / "home" / "gsfetch.ini").resolve()
    )


def test_resolve_config_path_default(monkeypatch: pytest.MonkeyPatch) -> None:
    assert resolve_config_path(None) == default_config_path()


def test_store_strips_trailing_slash(config_path: Path) -> None:
    assert CredentialStore(config_path, f"{HOST}/").host == HOST


def test_load_from_env(store: CredentialStore, env_credentials: None) -> None:
    assert store.load() == Credentials("env-id", "env-secret", "environment variables")


def test_load_env_beats_file(
    store: CredentialStore, env_credentials: None, write_config: Callable[..., Path]
) -> None:
    write_config(valid_config())
    loaded = store.load()
    assert loaded is not None
    assert loaded.client_id == "env-id"


@pytest.mark.parametrize("env_name", [ENV_CLIENT_ID, ENV_CLIENT_SECRET])
def test_load_only_one_env_var(
    store: CredentialStore, monkeypatch: pytest.MonkeyPatch, env_name: str
) -> None:
    monkeypatch.setenv(env_name, "value")
    with pytest.raises(CredentialError, match="or neither"):
        store.load()


def test_load_without_file(store: CredentialStore) -> None:
    assert store.load() is None


def test_load_without_section(
    store: CredentialStore, write_config: Callable[..., Path]
) -> None:
    write_config("[https://other.host]\nclient_id = a\nclient_secret = b\n")
    assert store.load() is None


def test_load_from_file(
    store: CredentialStore, write_config: Callable[..., Path], config_path: Path
) -> None:
    write_config(valid_config())
    assert store.load() == Credentials("file-id", "file-secret", str(config_path))


def test_load_missing_client_id(
    store: CredentialStore, write_config: Callable[..., Path]
) -> None:
    write_config(f"[{HOST}]\nclient_secret = file-secret\n")
    with pytest.raises(CredentialError, match="No client_id"):
        store.load()


def test_load_missing_secret(
    store: CredentialStore, write_config: Callable[..., Path]
) -> None:
    write_config(f"[{HOST}]\nclient_id = file-id\n")
    with pytest.raises(CredentialError, match="No client secret"):
        store.load()


@posix_only
@pytest.mark.parametrize("mode", [0o640, 0o604, 0o660, 0o700 | 0o007])
def test_load_rejects_open_permissions(
    store: CredentialStore, write_config: Callable[..., Path], mode: int
) -> None:
    write_config(valid_config(), mode=mode)
    with pytest.raises(CredentialError, match="chmod 600"):
        store.load()


@posix_only
def test_save_creates_private_file(store: CredentialStore, config_path: Path) -> None:
    store.save(CREDS)
    assert stat.S_IMODE(config_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(config_path.parent.stat().st_mode) == 0o700


def test_save_round_trip(store: CredentialStore, config_path: Path) -> None:
    store.save(CREDS)
    assert store.load() == Credentials("my-id", "my-secret", str(config_path))
    assert not config_path.with_name(f"{config_path.name}.tmp").exists()


def test_save_keeps_other_hosts(
    store: CredentialStore, write_config: Callable[..., Path], config_path: Path
) -> None:
    write_config("[https://other.host]\nclient_id = a\nclient_secret = b\n")
    store.save(CREDS)
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(config_path, encoding="utf-8")
    assert parser["https://other.host"]["client_id"] == "a"
    assert parser[HOST]["client_id"] == "my-id"


def test_save_overwrites_existing(
    store: CredentialStore, write_config: Callable[..., Path]
) -> None:
    write_config(valid_config())
    store.save(CREDS)
    loaded = store.load()
    assert loaded is not None
    assert loaded.client_id == "my-id"


def test_save_secret_with_percent(store: CredentialStore) -> None:
    store.save(Credentials("id", "se%cr%et", "unit-source"))
    loaded = store.load()
    assert loaded is not None
    assert loaded.client_secret == "se%cr%et"


def test_clear_existing(store: CredentialStore) -> None:
    store.save(CREDS)
    assert store.clear() is True
    assert store.load() is None


def test_clear_missing(store: CredentialStore) -> None:
    assert store.clear() is False


def test_describe_without_credentials(
    store: CredentialStore, config_path: Path
) -> None:
    lines = store.describe()
    assert lines[0] == f"Config file: {config_path}"
    assert lines[1] == f"Host: {HOST}"
    assert "No credentials configured for this host" in lines


def test_describe_never_shows_secret(store: CredentialStore) -> None:
    store.save(CREDS)
    lines = store.describe()
    assert "Client ID: my-id" in lines
    assert not any("my-secret" in line for line in lines)


def test_describe_mentions_env_override(
    store: CredentialStore, env_credentials: None
) -> None:
    lines = store.describe()
    assert any("override the config file" in line for line in lines)
    assert not any("env-secret" in line for line in lines)


def test_request_token_success(requests_mock: Any) -> None:
    requests_mock.post(TOKEN_URL, json={"access_token": "tok", "expires_in": 3600})
    assert request_token(HOST, CREDS) == {"access_token": "tok", "expires_in": 3600}
    request = requests_mock.last_request
    expected_auth = base64.b64encode(b"my-id:my-secret").decode()
    assert request.headers["Authorization"] == f"Basic {expected_auth}"
    assert request.text == "grant_type=client_credentials"


def test_request_token_trailing_slash_host(requests_mock: Any) -> None:
    requests_mock.post(TOKEN_URL, json={"access_token": "tok", "expires_in": 3600})
    request_token(f"{HOST}/", CREDS)
    assert requests_mock.last_request.url == TOKEN_URL


@pytest.mark.parametrize("status", [400, 401])
def test_request_token_invalid_client(requests_mock: Any, status: int) -> None:
    requests_mock.post(TOKEN_URL, status_code=status, json={"error": "invalid_client"})
    with pytest.raises(CredentialError, match="was rejected") as exc:
        request_token(HOST, CREDS)
    assert f"{HOST}/{API_CREDENTIALS_PAGE}" in str(exc.value)
    assert "unit-source" in str(exc.value)


def test_request_token_other_oauth_error(requests_mock: Any) -> None:
    requests_mock.post(TOKEN_URL, status_code=400, json={"error": "invalid_grant"})
    with pytest.raises(
        CredentialError, match=r"Could not obtain an access token \(400\)"
    ):
        request_token(HOST, CREDS)


def test_request_token_non_json_error(requests_mock: Any) -> None:
    requests_mock.post(TOKEN_URL, status_code=401, text="<html>nope</html>")
    with pytest.raises(CredentialError, match=r"\(401\): <html>nope</html>"):
        request_token(HOST, CREDS)


def test_request_token_server_error(requests_mock: Any) -> None:
    requests_mock.post(TOKEN_URL, status_code=500, text="boom")
    with pytest.raises(CredentialError, match=r"\(500\): boom"):
        request_token(HOST, CREDS)


@pytest.mark.parametrize(
    "exc",
    [
        requests.exceptions.ConnectionError,
        requests.exceptions.Timeout,
        requests.exceptions.SSLError,
    ],
)
def test_request_token_unreachable(requests_mock: Any, exc: type[Exception]) -> None:
    requests_mock.post(TOKEN_URL, exc=exc)
    with pytest.raises(CredentialError, match=f"Could not reach {HOST}"):
        request_token(HOST, CREDS)


def test_prompt_credentials(fake_prompt: Callable[[str, str], None]) -> None:
    fake_prompt("  an-id ", " a-secret  ")
    assert prompt_credentials() == Credentials("an-id", "a-secret", "prompt")


@pytest.mark.parametrize(
    ("client_id", "secret"),
    [("", "secret"), ("id", ""), ("   ", "secret"), ("id", "   ")],
)
def test_prompt_credentials_requires_both(
    fake_prompt: Callable[[str, str], None], client_id: str, secret: str
) -> None:
    fake_prompt(client_id, secret)
    with pytest.raises(CredentialError, match="Both a client ID and a client secret"):
        prompt_credentials()


def test_configure_interactively_saves_after_verifying(
    store: CredentialStore,
    fake_prompt: Callable[[str, str], None],
    token_endpoint: Any,
    read_output: Callable[[], str],
) -> None:
    fake_prompt("my-id", "my-secret")
    result = configure_interactively(store)
    assert result == Credentials("my-id", "my-secret", "prompt")
    assert token_endpoint.call_count == 1
    loaded = store.load()
    assert loaded is not None
    assert loaded.client_secret == "my-secret"
    output = read_output()
    assert f"{HOST}/{API_CREDENTIALS_PAGE}" in output
    assert "Credentials verified and saved" in output


def test_configure_interactively_does_not_save_rejected(
    store: CredentialStore,
    fake_prompt: Callable[[str, str], None],
    requests_mock: Any,
    config_path: Path,
) -> None:
    fake_prompt("my-id", "bad-secret")
    requests_mock.post(TOKEN_URL, status_code=401, json={"error": "invalid_client"})
    with pytest.raises(CredentialError):
        configure_interactively(store)
    assert not config_path.exists()


def test_run_configure_show(
    store: CredentialStore, config_path: Path, read_output: Callable[[], str]
) -> None:
    store.save(CREDS)
    run_configure(config_path, HOST, show=True, clear=False)
    output = read_output()
    assert f"Config file: {config_path}" in output
    assert "Client ID: my-id" in output
    assert "my-secret" not in output


def test_run_configure_clear(
    store: CredentialStore, config_path: Path, read_output: Callable[[], str]
) -> None:
    store.save(CREDS)
    run_configure(config_path, HOST, show=False, clear=True)
    assert f"Removed the credentials for {HOST}." in read_output()
    assert store.load() is None


def test_run_configure_clear_nothing(
    config_path: Path, read_output: Callable[[], str]
) -> None:
    run_configure(config_path, HOST, show=False, clear=True)
    assert f"No credentials were configured for {HOST}." in read_output()


def test_run_configure_interactive(
    store: CredentialStore,
    config_path: Path,
    fake_prompt: Callable[[str, str], None],
    token_endpoint: Any,
) -> None:
    fake_prompt("my-id", "my-secret")
    run_configure(config_path, HOST, show=False, clear=False)
    loaded = store.load()
    assert loaded is not None
    assert loaded.client_id == "my-id"
