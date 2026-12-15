from collections.abc import Callable
from typing import Any

import pytest

from gsfetch.helpers.constants import ALL_PROJECTS_API, CLIENT_VERSION, LIST_FILES_URL
from gsfetch.listing import (
    DirNode,
    build_tree,
    get_listing,
    list_all_projects,
    print_listing,
)
from gsfetch.options import UserInput
from gsfetch.session import Session

from .conftest import HOST, PROJECT, file_entry, query_of

PROJECTS_URL = f"{HOST}/{ALL_PROJECTS_API}"
LIST_URL = f"{HOST}/{LIST_FILES_URL}"


def listing_query(paths: str, recursive: str = "true") -> dict[str, list[str]]:
    return {
        "paths": [paths],
        "recursive": [recursive],
        "projectcode": [PROJECT],
        "version": [CLIENT_VERSION],
    }


FILES = [
    file_entry(f"{PROJECT}/b.txt", md5="md5b"),
    file_entry(f"{PROJECT}/dir/sub/d.txt", md5="md5d"),
    file_entry(f"{PROJECT}/a.txt", md5="md5a"),
    file_entry(f"{PROJECT}/dir/c.txt", md5="md5c"),
]

FULL_TREE = (
    f"{PROJECT}\n"
    "├── dir\n"
    "│   ├── sub\n"
    "│   │   └── d.txt Size: 1.0 KB Status: normal\n"
    "│   └── c.txt Size: 1.0 KB Status: normal\n"
    "├── a.txt Size: 1.0 KB Status: normal\n"
    "└── b.txt Size: 1.0 KB Status: normal\n"
)

DEPTH_ONE_TREE = (
    f"{PROJECT}\n"
    "├── dir\n"
    "│   ├── sub\n"
    "│   └── c.txt Size: 1.0 KB Status: normal\n"
    "├── a.txt Size: 1.0 KB Status: normal\n"
    "└── b.txt Size: 1.0 KB Status: normal\n"
)

DEPTH_ZERO_TREE = (
    f"{PROJECT}\n"
    "├── dir\n"
    "├── a.txt Size: 1.0 KB Status: normal\n"
    "└── b.txt Size: 1.0 KB Status: normal\n"
)


def test_list_all_projects(
    session: Session, requests_mock: Any, read_output: Callable[[], str]
) -> None:
    requests_mock.get(PROJECTS_URL, json={"response": ["100000", "100001"]})
    list_all_projects(session)
    assert read_output() == "[requesting projects]\n100000\n100001\n"


def test_list_all_projects_empty(
    session: Session, requests_mock: Any, read_output: Callable[[], str]
) -> None:
    requests_mock.get(PROJECTS_URL, json={"response": []})
    list_all_projects(session)
    assert read_output() == "[requesting projects]\n"


@pytest.mark.parametrize("kwargs", [{"text": "not json"}, {"json": {"unexpected": []}}])
def test_list_all_projects_bad_response(
    session: Session,
    requests_mock: Any,
    read_output: Callable[[], str],
    kwargs: dict[str, Any],
) -> None:
    requests_mock.get(PROJECTS_URL, **kwargs)
    with pytest.raises(SystemExit) as exc:
        list_all_projects(session)
    assert exc.value.code == 1
    assert "Error reading response" in read_output()


def test_get_listing_recursive(
    session: Session,
    user_input: UserInput,
    requests_mock: Any,
    read_output: Callable[[], str],
) -> None:
    endpoint = requests_mock.get(LIST_URL, json={"data": FILES})
    user_input.list_dir = "."
    get_listing(user_input, session)
    assert query_of(endpoint.last_request) == listing_query(PROJECT)
    assert read_output() == FULL_TREE


def test_get_listing_non_recursive(
    session: Session,
    user_input: UserInput,
    requests_mock: Any,
    read_output: Callable[[], str],
) -> None:
    endpoint = requests_mock.get(LIST_URL, json={"data": FILES})
    user_input.recursive = False
    user_input.list_dir = "."
    get_listing(user_input, session)
    assert query_of(endpoint.last_request) == listing_query(PROJECT, "false")
    assert read_output() == DEPTH_ONE_TREE


def test_get_listing_subdirectory(
    session: Session, user_input: UserInput, requests_mock: Any
) -> None:
    endpoint = requests_mock.get(LIST_URL, json={"data": []})
    user_input.list_dir = "dir/sub"
    get_listing(user_input, session)
    assert query_of(endpoint.last_request) == listing_query(f"{PROJECT}/dir/sub")


def test_get_listing_md5(
    session: Session,
    user_input: UserInput,
    requests_mock: Any,
    read_output: Callable[[], str],
) -> None:
    requests_mock.get(LIST_URL, json={"data": FILES})
    user_input.list_dir = "."
    user_input.show_md5 = True
    get_listing(user_input, session)
    assert read_output() == (
        f"md5b  {PROJECT}/b.txt\n"
        f"md5d  {PROJECT}/dir/sub/d.txt\n"
        f"md5a  {PROJECT}/a.txt\n"
        f"md5c  {PROJECT}/dir/c.txt\n"
    )


def test_get_listing_empty(
    session: Session,
    user_input: UserInput,
    requests_mock: Any,
    read_output: Callable[[], str],
) -> None:
    requests_mock.get(LIST_URL, json={"data": []})
    user_input.list_dir = "."
    get_listing(user_input, session)
    assert read_output() == ""


def test_get_listing_invalid_json(
    session: Session,
    user_input: UserInput,
    requests_mock: Any,
    read_output: Callable[[], str],
) -> None:
    requests_mock.get(LIST_URL, text="<html>oops</html>")
    user_input.list_dir = "."
    with pytest.raises(SystemExit) as exc:
        get_listing(user_input, session)
    assert exc.value.code == 1
    assert "Error reading response: <html>oops</html>" in read_output()


def test_build_tree() -> None:
    root = build_tree(FILES)
    assert list(root.dirs) == [PROJECT]
    project = root.dirs[PROJECT]
    assert sorted(f["path"] for f in project.files) == [
        f"{PROJECT}/a.txt",
        f"{PROJECT}/b.txt",
    ]
    assert list(project.dirs) == ["dir"]
    assert [f["path"] for f in project.dirs["dir"].files] == [f"{PROJECT}/dir/c.txt"]
    assert [f["path"] for f in project.dirs["dir"].dirs["sub"].files] == [
        f"{PROJECT}/dir/sub/d.txt"
    ]


def test_build_tree_empty() -> None:
    assert build_tree([]) == DirNode()


@pytest.mark.parametrize(
    ("max_depth", "expected"),
    [(None, FULL_TREE), (1, DEPTH_ONE_TREE), (0, DEPTH_ZERO_TREE)],
)
def test_print_listing_depth(
    read_output: Callable[[], str], max_depth: int | None, expected: str
) -> None:
    print_listing(FILES, show_md5=False, max_depth=max_depth)
    assert read_output() == expected


def test_print_listing_multiple_roots_sorted(read_output: Callable[[], str]) -> None:
    files = [file_entry("200000/z.txt"), file_entry("100000/y.txt")]
    print_listing(files, show_md5=False)
    assert read_output() == (
        "100000\n"
        "└── y.txt Size: 1.0 KB Status: normal\n"
        "200000\n"
        "└── z.txt Size: 1.0 KB Status: normal\n"
    )


def test_print_listing_shows_size_and_status(read_output: Callable[[], str]) -> None:
    entry = file_entry(f"{PROJECT}/big.bam", size="10.0 GB")
    entry["file_status"] = "archived"
    print_listing([entry], show_md5=False)
    assert read_output() == f"{PROJECT}\n└── big.bam Size: 10.0 GB Status: archived\n"


def test_print_listing_file_names_with_spaces(read_output: Callable[[], str]) -> None:
    print_listing([file_entry(f"{PROJECT}/my dir/my file (1).pdf")], show_md5=False)
    assert (
        read_output()
        == f"{PROJECT}\n└── my dir\n    └── my file (1).pdf Size: 1.0 KB Status: normal\n"
    )
