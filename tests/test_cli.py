import importlib.metadata
import queue
import runpy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import gsfetch
from gsfetch import cli, downloading
from gsfetch.helpers import credentials
from gsfetch.helpers.constants import (
    ALL_PROJECTS_API,
    CLIENT_VERSION,
    DOWNLOAD_URL,
    LIST_FILES_URL,
)
from gsfetch.options import UserInput

from .conftest import HOST, PROJECT, TOKEN_URL, InlineProcess, file_entry, query_of

SetArgv = Callable[..., None]


class StubSession:
    instances: list["StubSession"] = []

    def __init__(self, user_input: UserInput) -> None:
        self.user_input = user_input
        StubSession.instances.append(self)


class ForbiddenSession:
    def __init__(self, user_input: UserInput) -> None:
        raise AssertionError("no session should be created")


class StubDownloader:
    instances: list["StubDownloader"] = []

    def __init__(self, user_input: UserInput, session: Any) -> None:
        self.user_input = user_input
        self.session = session
        self.ran = False
        StubDownloader.instances.append(self)

    def run(self) -> None:
        self.ran = True


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[tuple[Any, ...]]]:
    recorded: dict[str, list[tuple[Any, ...]]] = {
        "list_all_projects": [],
        "get_listing": [],
    }
    StubSession.instances = []
    StubDownloader.instances = []
    monkeypatch.setattr(cli, "Session", StubSession)
    monkeypatch.setattr(cli, "Downloader", StubDownloader)
    monkeypatch.setattr(
        cli,
        "list_all_projects",
        lambda *args: recorded["list_all_projects"].append(args),
    )
    monkeypatch.setattr(
        cli, "get_listing", lambda *args: recorded["get_listing"].append(args)
    )
    return recorded


@pytest.fixture
def no_session(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "Session", ForbiddenSession)


def test_version_matches_package_metadata() -> None:
    assert importlib.metadata.version("gsfetch") == gsfetch.__version__


@pytest.mark.parametrize("flag", ["-v", "--version"])
def test_version(
    set_argv: SetArgv,
    no_session: None,
    requests_mock: Any,
    read_output: Callable[[], str],
    flag: str,
) -> None:
    set_argv(flag)
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 0
    assert f"GSFetch version: {gsfetch.__version__}" in read_output()
    assert requests_mock.call_count == 0


def test_no_arguments_shows_help(
    set_argv: SetArgv, no_session: None, read_output: Callable[[], str]
) -> None:
    set_argv()
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 0
    assert "usage: gsfetch" in read_output()


def test_configure_show(
    set_argv: SetArgv,
    no_session: None,
    config_path: Path,
    read_output: Callable[[], str],
) -> None:
    set_argv("-c", str(config_path), "configure", "--show")
    cli.main()
    output = read_output()
    assert f"Config file: {config_path}" in output
    assert "No credentials configured for this host" in output


def test_configure_clear(
    set_argv: SetArgv,
    no_session: None,
    config_path: Path,
    read_output: Callable[[], str],
) -> None:
    set_argv("-c", str(config_path), "configure", "--clear")
    cli.main()
    assert "No credentials were configured for" in read_output()


def test_configure_interactive(
    set_argv: SetArgv,
    no_session: None,
    monkeypatch: pytest.MonkeyPatch,
    config_path: Path,
    token_endpoint: Any,
) -> None:
    monkeypatch.setattr("builtins.input", lambda _prompt="": "my-id")
    monkeypatch.setattr(credentials.getpass, "getpass", lambda _prompt="": "my-secret")
    set_argv("-c", str(config_path), "configure")
    cli.main()
    assert token_endpoint.call_count == 1
    assert "my-secret" in config_path.read_text(encoding="utf-8")


def test_configure_error_exits(
    set_argv: SetArgv,
    no_session: None,
    monkeypatch: pytest.MonkeyPatch,
    config_path: Path,
    read_output: Callable[[], str],
) -> None:
    monkeypatch.setattr("builtins.input", lambda _prompt="": "")
    monkeypatch.setattr(credentials.getpass, "getpass", lambda _prompt="": "")
    set_argv("-c", str(config_path), "configure")
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
    assert "Both a client ID and a client secret are required." in read_output()
    assert not config_path.exists()


def test_list_projects_dispatch(
    set_argv: SetArgv, calls: dict[str, list[tuple[Any, ...]]]
) -> None:
    set_argv("list")
    cli.main()
    assert len(StubSession.instances) == 1
    assert calls["list_all_projects"] == [(StubSession.instances[0],)]
    assert calls["get_listing"] == []
    assert StubDownloader.instances == []


def test_list_project_dispatch(
    set_argv: SetArgv, calls: dict[str, list[tuple[Any, ...]]]
) -> None:
    set_argv("list", PROJECT, "dir")
    cli.main()
    session = StubSession.instances[0]
    assert len(calls["get_listing"]) == 1
    user_input, used_session = calls["get_listing"][0]
    assert used_session is session
    assert user_input is session.user_input
    assert user_input.list_dir == "dir"
    assert calls["list_all_projects"] == []


def test_download_dispatch(
    set_argv: SetArgv, calls: dict[str, list[tuple[Any, ...]]]
) -> None:
    set_argv("download", PROJECT, "dir", "-t", "3")
    cli.main()
    assert len(StubDownloader.instances) == 1
    downloader = StubDownloader.instances[0]
    assert downloader.ran
    assert downloader.session is StubSession.instances[0]
    assert downloader.user_input.threads == 3
    assert calls["list_all_projects"] == []
    assert calls["get_listing"] == []


def test_run_handles_keyboard_interrupt(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def interrupted() -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "main", interrupted)
    with pytest.raises(SystemExit) as exc:
        cli.run()
    assert exc.value.code == 1
    assert capsys.readouterr().out == "\n"


def test_run_calls_main(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[bool] = []
    monkeypatch.setattr(cli, "main", lambda: called.append(True))
    cli.run()
    assert called == [True]


def test_python_dash_m(set_argv: SetArgv, read_output: Callable[[], str]) -> None:
    set_argv("-v")
    with pytest.raises(SystemExit) as exc:
        runpy.run_module("gsfetch", run_name="__main__")
    assert exc.value.code == 0
    assert "GSFetch version" in read_output()


def test_end_to_end_list_projects(
    set_argv: SetArgv,
    env_credentials: None,
    requests_mock: Any,
    read_output: Callable[[], str],
) -> None:
    requests_mock.post(TOKEN_URL, json={"access_token": "tok", "expires_in": 3600})
    requests_mock.get(f"{HOST}/{ALL_PROJECTS_API}", json={"response": [PROJECT]})
    set_argv("list")
    cli.main()
    assert read_output() == f"[requesting projects]\n{PROJECT}\n"


def test_end_to_end_list_project(
    set_argv: SetArgv,
    env_credentials: None,
    token_endpoint: Any,
    requests_mock: Any,
    read_output: Callable[[], str],
) -> None:
    endpoint = requests_mock.get(
        f"{HOST}/{LIST_FILES_URL}",
        json={
            "data": [file_entry(f"{PROJECT}/a.txt"), file_entry(f"{PROJECT}/dir/b.txt")]
        },
    )
    set_argv("list", PROJECT)
    cli.main()
    assert query_of(endpoint.last_request) == {
        "paths": [PROJECT],
        "recursive": ["true"],
        "projectcode": [PROJECT],
        "version": [CLIENT_VERSION],
    }
    assert read_output() == (
        f"{PROJECT}\n"
        "├── dir\n"
        "│   └── b.txt Size: 1.0 KB Status: normal\n"
        "└── a.txt Size: 1.0 KB Status: normal\n"
    )


def test_end_to_end_download(
    set_argv: SetArgv,
    env_credentials: None,
    token_endpoint: Any,
    requests_mock: Any,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    read_output: Callable[[], str],
) -> None:
    monkeypatch.setattr(downloading, "Process", InlineProcess)
    monkeypatch.setattr(downloading, "Queue", queue.Queue)
    list_endpoint = requests_mock.get(
        f"{HOST}/{LIST_FILES_URL}",
        json={"data": [file_entry(f"{PROJECT}/dir/b.txt", byte_size=12)]},
    )
    download_endpoint = requests_mock.get(
        f"{HOST}/{DOWNLOAD_URL}", content=b"hello world!"
    )
    set_argv("download", PROJECT, "dir", "-o", "out", "-t", "1")
    cli.main()
    assert (tmp_path / "out" / "dir" / "b.txt").read_bytes() == b"hello world!"
    assert "1/1 succeeded. 0 have failed" in read_output()
    assert query_of(list_endpoint.last_request) == {
        "paths": [f"{PROJECT}/dir"],
        "recursive": ["true"],
        "projectcode": [PROJECT],
        "version": [CLIENT_VERSION],
    }
    assert query_of(download_endpoint.last_request) == {
        "project": [PROJECT],
        "file": [f"{PROJECT}/dir/b.txt"],
        "projectcode": [PROJECT],
        "version": [CLIENT_VERSION],
    }
