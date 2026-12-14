import os
import pickle
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from gsfetch.helpers.constants import HOST_URL
from gsfetch.helpers.credentials import ENV_CONFIG
from gsfetch.options import UserInput

from .conftest import PROJECT

ParseArgs = Callable[..., UserInput]


def test_defaults_before_parse() -> None:
    user_input = UserInput()
    assert user_input.host == HOST_URL
    assert user_input.project is None
    assert not user_input.list_data
    assert not user_input.download_data
    assert not user_input.configure
    assert user_input.threads == 1


def test_version_flag(parse_args: ParseArgs) -> None:
    user_input = parse_args("-v")
    assert user_input.show_version
    assert not user_input.list_data
    assert not user_input.download_data


def test_no_subcommand_prints_help(
    parse_args: ParseArgs, read_output: Callable[[], str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        parse_args()
    assert exc.value.code == 0
    assert "usage: gsfetch" in read_output()


def test_unknown_subcommand_exits(parse_args: ParseArgs) -> None:
    with pytest.raises(SystemExit) as exc:
        parse_args("explode")
    assert exc.value.code == 2


def test_default_host_prints_nothing(
    parse_args: ParseArgs, read_output: Callable[[], str]
) -> None:
    user_input = parse_args("list")
    assert user_input.host == HOST_URL
    assert "alternative host" not in read_output()


def test_alternative_host(
    parse_args: ParseArgs, read_output: Callable[[], str]
) -> None:
    user_input = parse_args("-H", "https://test.example", "list")
    assert user_input.host == "https://test.example"
    assert "Using alternative host https://test.example" in read_output()


def test_config_flag(parse_args: ParseArgs, tmp_path: Path) -> None:
    user_input = parse_args("-c", "custom.ini", "list")
    assert user_input.config_path == (tmp_path / "custom.ini").resolve()


def test_config_from_env(
    parse_args: ParseArgs, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(ENV_CONFIG, str(tmp_path / "env.ini"))
    user_input = parse_args("list")
    assert user_input.config_path == (tmp_path / "env.ini").resolve()


def test_config_flag_beats_env(
    parse_args: ParseArgs, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(ENV_CONFIG, str(tmp_path / "env.ini"))
    user_input = parse_args("-c", "cli.ini", "list")
    assert user_input.config_path == (tmp_path / "cli.ini").resolve()


@pytest.mark.skipif(
    sys.platform in ("win32", "darwin"), reason="XDG config location is linux only"
)
def test_config_default(parse_args: ParseArgs, tmp_path: Path) -> None:
    user_input = parse_args("list")
    assert user_input.config_path == tmp_path / "xdg" / "gsfetch" / "config.ini"


@pytest.mark.parametrize(
    ("args", "show", "clear"),
    [
        ((), False, False),
        (("--show",), True, False),
        (("--clear",), False, True),
    ],
)
def test_configure(
    parse_args: ParseArgs, args: tuple[str, ...], show: bool, clear: bool
) -> None:
    user_input = parse_args("configure", *args)
    assert user_input.configure
    assert user_input.configure_show is show
    assert user_input.configure_clear is clear
    assert not user_input.list_data
    assert not user_input.download_data


def test_configure_show_and_clear_are_exclusive(parse_args: ParseArgs) -> None:
    with pytest.raises(SystemExit) as exc:
        parse_args("configure", "--show", "--clear")
    assert exc.value.code == 2


def test_list_without_project_lists_projects(parse_args: ParseArgs) -> None:
    user_input = parse_args("list")
    assert user_input.list_projects
    assert not user_input.list_data
    assert user_input.project is None


def test_list_project_defaults(parse_args: ParseArgs) -> None:
    user_input = parse_args("list", PROJECT)
    assert user_input.list_data
    assert not user_input.list_projects
    assert user_input.project == PROJECT
    assert user_input.list_dir == "."
    assert user_input.recursive
    assert not user_input.show_md5


def test_list_directory(parse_args: ParseArgs) -> None:
    user_input = parse_args("list", PROJECT, "some/dir")
    assert user_input.list_dir == "some/dir"
    assert user_input.recursive


@pytest.mark.parametrize(
    "args",
    [
        ("list", "-n", PROJECT, "dir"),
        ("list", PROJECT, "dir", "-n"),
        ("list", PROJECT, "dir", "--non-recursive"),
    ],
)
def test_list_non_recursive(parse_args: ParseArgs, args: tuple[str, ...]) -> None:
    user_input = parse_args(*args)
    assert not user_input.recursive
    assert user_input.list_dir == "dir"


@pytest.mark.parametrize("flag", ["-md5", "--md5sums"])
def test_list_md5(parse_args: ParseArgs, flag: str) -> None:
    assert parse_args("list", PROJECT, flag).show_md5


def test_download_requires_project(
    parse_args: ParseArgs, read_output: Callable[[], str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        parse_args("download")
    assert exc.value.code == 1
    assert "When downloading always provide a project" in read_output()


def test_download_defaults(parse_args: ParseArgs, tmp_path: Path) -> None:
    user_input = parse_args("download", PROJECT)
    assert user_input.download_data
    assert user_input.project == PROJECT
    assert user_input.download_paths == []
    assert user_input.recursive
    assert user_input.output_folder == tmp_path.resolve()
    assert user_input.threads == (os.cpu_count() or 1)


def test_download_non_recursive(parse_args: ParseArgs) -> None:
    assert not parse_args("download", PROJECT, "-n").recursive


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("dir", f"{PROJECT}/dir"),
        ("dir/file.txt", f"{PROJECT}/dir/file.txt"),
        (f"{PROJECT}/dir", f"{PROJECT}/dir"),
        ("/dir/", f"{PROJECT}/dir"),
        ("dir\\sub\\file.txt", f"{PROJECT}/dir/sub/file.txt"),
        (f"\\{PROJECT}\\dir\\", f"{PROJECT}/dir"),
    ],
)
def test_download_path_cleaning(
    parse_args: ParseArgs, target: str, expected: str
) -> None:
    assert parse_args("download", PROJECT, target).download_paths == [expected]


def test_download_multiple_targets(parse_args: ParseArgs) -> None:
    user_input = parse_args("download", PROJECT, "a", "b/c.txt")
    assert user_input.download_paths == [f"{PROJECT}/a", f"{PROJECT}/b/c.txt"]


def test_download_path_starting_with_project_name(parse_args: ParseArgs) -> None:
    user_input = parse_args("download", PROJECT, f"{PROJECT}_extra/file.txt")
    assert user_input.download_paths == [f"{PROJECT}/{PROJECT}_extra/file.txt"]


def test_download_output(parse_args: ParseArgs, tmp_path: Path) -> None:
    user_input = parse_args("download", PROJECT, "-o", "out")
    assert user_input.output_folder == (tmp_path / "out").resolve()


@pytest.mark.parametrize("flag", ["-t", "--threads"])
def test_download_threads(parse_args: ParseArgs, flag: str) -> None:
    assert parse_args("download", PROJECT, flag, "4").threads == 4


@pytest.mark.parametrize("value", ["0", "-1", "abc"])
def test_download_invalid_threads(parse_args: ParseArgs, value: str) -> None:
    with pytest.raises(SystemExit) as exc:
        parse_args("download", PROJECT, "-t", value)
    assert exc.value.code == 2


def test_download_threads_default_without_cpu_count(
    parse_args: ParseArgs, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "cpu_count", lambda: None)
    assert parse_args("download", PROJECT).threads == 1


def test_user_input_is_picklable(parse_args: ParseArgs) -> None:
    user_input = parse_args("download", PROJECT, "dir", "-t", "2")
    restored = pickle.loads(pickle.dumps(user_input))
    assert restored.download_paths == user_input.download_paths
    assert restored.threads == 2
