import pickle
import queue
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from gsfetch import downloading
from gsfetch.downloading import Downloader, DownloadFile, _finished_message
from gsfetch.helpers.constants import CLIENT_VERSION, DOWNLOAD_URL, LIST_FILES_URL
from gsfetch.options import UserInput
from gsfetch.session import Session

from .conftest import HOST, PROJECT, InlineProcess, file_entry, query_of

LIST_ENDPOINT = f"{HOST}/{LIST_FILES_URL}"
DOWNLOAD_ENDPOINT = f"{HOST}/{DOWNLOAD_URL}"
FAILED_HEADER = "The following files failed to download:"

CONTENTS: dict[str, bytes] = {
    f"{PROJECT}/a.txt": b"a" * 25,
    f"{PROJECT}/dir/c.txt": b"c" * 7,
    f"{PROJECT}/dir/sub/d.txt": b"d" * 13,
}


class FastQueue(queue.Queue):
    def get(self, block: bool = True, timeout: float | None = None) -> Any:
        return super().get(block, 0.05 if timeout is not None else None)


class ScriptedQueue:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def put(self, item: Any) -> None:
        self._items.append(item)

    def get(self, block: bool = True, timeout: float | None = None) -> Any:
        item = self._items.pop(0)
        if isinstance(item, type) and issubclass(item, Exception):
            raise item()
        return item


class SilentProcess(InlineProcess):
    def start(self) -> None:
        pass

    def is_alive(self) -> bool:
        return True


def serve_contents(request: Any, context: Any) -> bytes:
    file_path = query_of(request)["file"][0]
    if file_path not in CONTENTS:
        context.status_code = 500
        return b"server exploded"
    return CONTENTS[file_path]


def entries_for(*paths: str) -> list[dict[str, Any]]:
    return [
        file_entry(path, byte_size=len(CONTENTS.get(path, b"x" * 10))) for path in paths
    ]


def mock_listing(requests_mock: Any, *paths: str) -> Any:
    return requests_mock.get(LIST_ENDPOINT, json={"data": entries_for(*paths)})


def drain(q: Any) -> list[list[Any]]:
    messages = []
    while True:
        try:
            messages.append(q.get(timeout=1))
        except queue.Empty:
            return messages


@pytest.fixture(autouse=True)
def inline_processes(monkeypatch: pytest.MonkeyPatch) -> None:
    InlineProcess.created = []
    monkeypatch.setattr(downloading, "Process", InlineProcess)


@pytest.fixture
def downloader(user_input: UserInput, session: Session) -> Downloader:
    instance = Downloader(user_input, session)
    instance.queue = FastQueue()
    return instance


@pytest.fixture
def download_endpoint(requests_mock: Any) -> Any:
    return requests_mock.get(DOWNLOAD_ENDPOINT, content=serve_contents)


def definition(downloader: Downloader, path: str) -> DownloadFile:
    return downloader._generate_download_definitions(entries_for(path))[0]


def test_finished_message_without_failures(
    read_output: Callable[[], str],
) -> None:
    assert _finished_message(2, []) is None
    output = read_output()
    assert "2/2 succeeded. 0 have failed" in output
    assert FAILED_HEADER not in output


def test_finished_message_lists_failed_files(
    downloader: Downloader, read_output: Callable[[], str]
) -> None:
    failed = [
        definition(downloader, f"{PROJECT}/a.txt"),
        definition(downloader, f"{PROJECT}/dir/c.txt"),
    ]
    _finished_message(3, failed)
    assert read_output().splitlines() == [
        "1/3 succeeded. 2 have failed",
        FAILED_HEADER,
        f"  {PROJECT}/a.txt",
        f"  {PROJECT}/dir/c.txt",
    ]


def test_prepare_download(
    downloader: Downloader,
    user_input: UserInput,
    requests_mock: Any,
    read_output: Callable[[], str],
) -> None:
    files = entries_for(f"{PROJECT}/a.txt", f"{PROJECT}/dir/c.txt")
    endpoint = requests_mock.get(LIST_ENDPOINT, json={"data": files})
    user_input.download_paths = [f"{PROJECT}/a.txt", f"{PROJECT}/dir"]
    assert downloader._prepare_download() == files
    assert query_of(endpoint.last_request) == {
        "paths": [f"{PROJECT}/a.txt;{PROJECT}/dir"],
        "recursive": ["true"],
        "projectcode": [PROJECT],
        "version": [CLIENT_VERSION],
    }
    assert "Found 2 files to download" in read_output()


def test_prepare_download_non_recursive(
    downloader: Downloader, user_input: UserInput, requests_mock: Any
) -> None:
    endpoint = mock_listing(requests_mock, f"{PROJECT}/a.txt")
    user_input.recursive = False
    downloader._prepare_download()
    assert endpoint.call_count == 1
    assert query_of(endpoint.last_request)["recursive"] == ["false"]


def test_prepare_download_everything(
    downloader: Downloader, requests_mock: Any
) -> None:
    endpoint = mock_listing(requests_mock, f"{PROJECT}/a.txt")
    downloader._prepare_download()
    assert query_of(endpoint.last_request)["paths"] == [""]


def test_prepare_download_nothing_found(
    downloader: Downloader, requests_mock: Any, read_output: Callable[[], str]
) -> None:
    requests_mock.get(LIST_ENDPOINT, json={"data": []})
    with pytest.raises(SystemExit) as exc:
        downloader._prepare_download()
    assert exc.value.code == 1
    assert "Found no files matching the current filters" in read_output()


def test_generate_download_definitions(
    downloader: Downloader, user_input: UserInput
) -> None:
    files = [
        file_entry(f"{PROJECT}/a.txt", byte_size=25),
        file_entry(f"{PROJECT}/dir/sub/d.txt", byte_size=13),
    ]
    assert downloader._generate_download_definitions(files) == [
        DownloadFile(
            url=DOWNLOAD_URL,
            parameters={
                "project": PROJECT,
                "file": f"{PROJECT}/a.txt",
                "projectcode": PROJECT,
            },
            byte_size=25,
            destination=user_input.output_folder / "a.txt",
        ),
        DownloadFile(
            url=DOWNLOAD_URL,
            parameters={
                "project": PROJECT,
                "file": f"{PROJECT}/dir/sub/d.txt",
                "projectcode": PROJECT,
            },
            byte_size=13,
            destination=user_input.output_folder / "dir" / "sub" / "d.txt",
        ),
    ]


def test_download_file_is_picklable(downloader: Downloader) -> None:
    download_def = definition(downloader, f"{PROJECT}/a.txt")
    assert pickle.loads(pickle.dumps(download_def)) == download_def


def test_create_missing_dirs(downloader: Downloader, tmp_path: Path) -> None:
    output = tmp_path / "new" / "out"
    downloader._create_missing_dirs(
        entries_for(f"{PROJECT}/a.txt", f"{PROJECT}/dir/sub/d.txt"),
        output_folder=output,
    )
    assert output.is_dir()
    assert (output / "dir" / "sub").is_dir()


def test_create_missing_dirs_existing(downloader: Downloader, tmp_path: Path) -> None:
    (tmp_path / "out" / "dir").mkdir(parents=True)
    downloader._create_missing_dirs(
        entries_for(f"{PROJECT}/dir/c.txt"), output_folder=tmp_path / "out"
    )
    assert (tmp_path / "out" / "dir").is_dir()


def test_download_single_process(
    downloader: Downloader, user_input: UserInput, download_endpoint: Any
) -> None:
    user_input.output_folder.mkdir()
    download_def = definition(downloader, f"{PROJECT}/a.txt")
    downloader._download_single_process(index=3, download_def=download_def)
    assert download_def.destination.read_bytes() == CONTENTS[f"{PROJECT}/a.txt"]
    messages = drain(downloader.queue)
    assert messages[-1] == [3, 0, True]
    assert all(index == 3 and not done for index, _, done in messages[:-1])
    assert sum(nr_bytes for _, nr_bytes, _ in messages[:-1]) == 25


def test_download_single_process_request(
    downloader: Downloader, user_input: UserInput, download_endpoint: Any
) -> None:
    user_input.output_folder.mkdir()
    downloader._download_single_process(
        index=0, download_def=definition(downloader, f"{PROJECT}/a.txt")
    )
    request = download_endpoint.last_request
    assert request.headers["Authorization"] == "Bearer tok"
    assert query_of(request) == {
        "project": [PROJECT],
        "file": [f"{PROJECT}/a.txt"],
        "projectcode": [PROJECT],
        "version": [CLIENT_VERSION],
    }


def test_download_single_process_overwrites(
    downloader: Downloader, user_input: UserInput, download_endpoint: Any
) -> None:
    user_input.output_folder.mkdir()
    download_def = definition(downloader, f"{PROJECT}/a.txt")
    download_def.destination.write_bytes(
        b"old content that is much longer than the new content"
    )
    downloader._download_single_process(index=0, download_def=download_def)
    assert download_def.destination.read_bytes() == CONTENTS[f"{PROJECT}/a.txt"]


def test_download_single_process_empty_file(
    downloader: Downloader, user_input: UserInput, requests_mock: Any
) -> None:
    requests_mock.get(DOWNLOAD_ENDPOINT, content=b"")
    user_input.output_folder.mkdir()
    download_def = definition(downloader, f"{PROJECT}/a.txt")
    downloader._download_single_process(index=0, download_def=download_def)
    assert download_def.destination.read_bytes() == b""
    assert drain(downloader.queue) == [[0, 0, True]]


def test_download_single_process_server_error(
    downloader: Downloader,
    user_input: UserInput,
    download_endpoint: Any,
    read_output: Callable[[], str],
) -> None:
    user_input.output_folder.mkdir()
    download_def = definition(downloader, f"{PROJECT}/missing.txt")
    with pytest.raises(SystemExit) as exc:
        downloader._download_single_process(index=0, download_def=download_def)
    assert exc.value.code == 1
    assert not download_def.destination.exists()
    assert drain(downloader.queue) == []
    assert "server exploded" in read_output()


def test_print_progress(
    downloader: Downloader, capsys: pytest.CaptureFixture[str]
) -> None:
    download_def = definition(downloader, f"{PROJECT}/a.txt")._replace(byte_size=1000)
    downloader._print_progress(500, 1000, 100.0, {0: 500}, [download_def])
    assert capsys.readouterr().out == (
        "50% Downloading 500.0 B of 1.0 KB 100.0 B/sec ETA: 5s\n"
        "  1.  50% 500.0 B of 1.0 KB a.txt\n"
    )
    assert downloader.printed_lines == 2


def test_print_progress_clears_previous(
    downloader: Downloader, capsys: pytest.CaptureFixture[str]
) -> None:
    download_def = definition(downloader, f"{PROJECT}/a.txt")
    downloader._print_progress(0, 25, 1.0, {0: 0}, [download_def])
    capsys.readouterr()
    downloader._print_progress(10, 25, 1.0, {}, [download_def])
    output = capsys.readouterr().out
    assert output.startswith("\033[2F\033[J")
    assert downloader.printed_lines == 1


def test_print_progress_without_rate(
    downloader: Downloader, capsys: pytest.CaptureFixture[str]
) -> None:
    download_def = definition(downloader, f"{PROJECT}/a.txt")
    downloader._print_progress(0, 25, 0, {}, [download_def])
    assert "ETA: Never" in capsys.readouterr().out


def test_print_progress_zero_byte_file(
    downloader: Downloader, capsys: pytest.CaptureFixture[str]
) -> None:
    download_def = definition(downloader, f"{PROJECT}/a.txt")._replace(byte_size=0)
    downloader._print_progress(0, 25, 1.0, {0: 0}, [download_def])
    assert "  1. 100% 0.0 B of 0.0 B a.txt" in capsys.readouterr().out


def test_print_progress_only_empty_files(downloader: Downloader) -> None:
    download_def = definition(downloader, f"{PROJECT}/a.txt")._replace(byte_size=0)
    downloader._print_progress(0, 0, 0, {}, [download_def])


def test_clear_progress(
    downloader: Downloader, capsys: pytest.CaptureFixture[str]
) -> None:
    downloader._clear_progress()
    assert capsys.readouterr().out == ""
    downloader.printed_lines = 3
    downloader._clear_progress()
    assert capsys.readouterr().out == "\033[3F\033[J"
    assert downloader.printed_lines == 0


@pytest.mark.parametrize("threads", [1, 2, 5])
def test_run_downloads_all_files(
    downloader: Downloader,
    user_input: UserInput,
    requests_mock: Any,
    download_endpoint: Any,
    read_output: Callable[[], str],
    threads: int,
) -> None:
    mock_listing(requests_mock, *CONTENTS)
    user_input.threads = threads
    downloader.run()
    for path, content in CONTENTS.items():
        assert (
            user_input.output_folder / path.split("/", 1)[1]
        ).read_bytes() == content
    assert download_endpoint.call_count == 3
    output = read_output()
    assert "Found 3 files to download" in output
    assert "3/3 succeeded. 0 have failed" in output
    assert FAILED_HEADER not in output


def test_run_starts_one_process_per_file(
    downloader: Downloader,
    user_input: UserInput,
    requests_mock: Any,
    download_endpoint: Any,
) -> None:
    paths = list(CONTENTS)
    mock_listing(requests_mock, *paths)
    downloader.run()
    assert [p.kwargs["index"] for p in InlineProcess.created] == [0, 1, 2]
    assert [
        p.kwargs["download_def"].parameters["file"] for p in InlineProcess.created
    ] == paths
    assert all(p.exitcode == 0 for p in InlineProcess.created)


@pytest.mark.parametrize("order", [("bad", "good"), ("good", "bad")])
def test_run_reports_failed_downloads(
    downloader: Downloader,
    user_input: UserInput,
    requests_mock: Any,
    download_endpoint: Any,
    read_output: Callable[[], str],
    order: tuple[str, str],
) -> None:
    named = {"good": f"{PROJECT}/a.txt", "bad": f"{PROJECT}/missing.txt"}
    mock_listing(requests_mock, *(named[o] for o in order))
    downloader.run()
    assert (user_input.output_folder / "a.txt").read_bytes() == CONTENTS[
        f"{PROJECT}/a.txt"
    ]
    output = read_output()
    assert "1/2 succeeded. 1 have failed" in output
    assert output.splitlines()[-2:] == [FAILED_HEADER, f"  {PROJECT}/missing.txt"]
    assert f"  {PROJECT}/a.txt" not in output


def test_run_closes_failed_processes(
    downloader: Downloader,
    requests_mock: Any,
    download_endpoint: Any,
) -> None:
    mock_listing(requests_mock, f"{PROJECT}/missing.txt", f"{PROJECT}/a.txt")
    downloader.run()
    assert [(p.exitcode, p.closed) for p in InlineProcess.created] == [
        (1, True),
        (0, False),
    ]


def test_download_parallel_survives_silence(
    downloader: Downloader,
    monkeypatch: pytest.MonkeyPatch,
    read_output: Callable[[], str],
) -> None:
    monkeypatch.setattr(downloading, "Process", SilentProcess)
    downloader.queue = ScriptedQueue([queue.Empty, [0, 25, False], [0, 0, True]])
    downloader._download_parallel([definition(downloader, f"{PROJECT}/a.txt")])
    output = read_output()
    assert "No reply for a long time" in output
    assert "1/1 succeeded. 0 have failed" in output


def test_download_parallel_zero_elapsed_time(
    downloader: Downloader, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(downloading, "time", SimpleNamespace(time=lambda: 1000.0))
    monkeypatch.setattr(downloading, "Process", SilentProcess)
    downloader.queue = ScriptedQueue([[0, 25, False], [0, 0, True]])
    downloader._download_parallel([definition(downloader, f"{PROJECT}/a.txt")])
