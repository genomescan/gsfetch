import os
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from gsfetch.helpers.constants import HOST_URL, TOKEN_ENDPOINT
from gsfetch.helpers.credentials import ENV_CLIENT_ID, ENV_CLIENT_SECRET, ENV_CONFIG
from gsfetch.options import UserInput
from gsfetch.session import Session

HOST = HOST_URL.rstrip("/")
TOKEN_URL = f"{HOST}/{TOKEN_ENDPOINT}"
PROJECT = "100000"
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def strip_ansi(text: str) -> str:
    return ANSI_ESCAPE.sub("", text)


def query_of(request: Any) -> dict[str, list[str]]:
    return parse_qs(urlsplit(request.url).query, keep_blank_values=True)


def file_entry(
    path: str, byte_size: int = 1000, size: str = "1.0 KB", md5: str = "abc123"
) -> dict[str, Any]:
    return {
        "path": path,
        "md5": md5,
        "size": size,
        "file_status": "normal",
        "byte_size": byte_size,
        "fast_hash": "fh",
    }


class InlineProcess:
    created: list["InlineProcess"] = []

    def __init__(self, target: Callable[..., None], kwargs: dict[str, Any]) -> None:
        self.target = target
        self.kwargs = kwargs
        self.exitcode: int | None = None
        self.closed = False
        InlineProcess.created.append(self)

    def start(self) -> None:
        try:
            self.target(**self.kwargs)
            self.exitcode = 0
        except BaseException:
            self.exitcode = 1

    def is_alive(self) -> bool:
        return False

    def close(self) -> None:
        self.closed = True


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(ENV_CLIENT_ID, raising=False)
    monkeypatch.delenv(ENV_CLIENT_SECRET, raising=False)
    monkeypatch.delenv(ENV_CONFIG, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def read_output(capsys: pytest.CaptureFixture[str]) -> Callable[[], str]:
    return lambda: strip_ansi(capsys.readouterr().out)


@pytest.fixture
def config_path(tmp_path: Path) -> Path:
    return tmp_path / "config" / "config.ini"


@pytest.fixture
def write_config(config_path: Path) -> Callable[..., Path]:
    def _write(content: str, mode: int = 0o600) -> Path:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(content, encoding="utf-8")
        if os.name == "posix":
            config_path.chmod(mode)
        return config_path

    return _write


@pytest.fixture
def env_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_CLIENT_ID, "env-id")
    monkeypatch.setenv(ENV_CLIENT_SECRET, "env-secret")


@pytest.fixture
def token_endpoint(requests_mock: Any) -> Any:
    return requests_mock.post(
        TOKEN_URL, json={"access_token": "tok", "expires_in": 3600}
    )


@pytest.fixture
def user_input(tmp_path: Path, config_path: Path) -> UserInput:
    user_input = UserInput()
    user_input.host = HOST_URL
    user_input.config_path = config_path
    user_input.project = PROJECT
    user_input.recursive = True
    user_input.download_paths = []
    user_input.threads = 1
    user_input.output_folder = tmp_path / "out"
    return user_input


@pytest.fixture
def session(
    env_credentials: None, token_endpoint: Any, user_input: UserInput
) -> Session:
    return Session(user_input)


@pytest.fixture
def set_argv(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    def _set(*args: str) -> None:
        monkeypatch.setattr(sys, "argv", ["gsfetch", *args])

    return _set


@pytest.fixture
def parse_args(set_argv: Callable[..., None]) -> Callable[..., UserInput]:
    def _parse(*args: str) -> UserInput:
        set_argv(*args)
        user_input = UserInput()
        user_input.parse()
        return user_input

    return _parse
