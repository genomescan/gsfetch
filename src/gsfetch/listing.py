import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict

from gsfetch.helpers.constants import ALL_PROJECTS_API, LIST_FILES_URL
from gsfetch.helpers.print_functions import print_error, print_info, print_warning
from gsfetch.options import UserInput
from gsfetch.session import Session


def list_all_projects(session: Session) -> None:
    """
    Prints all the projects a user has access to.
    """
    print_info("[requesting projects]")
    response = session.get(ALL_PROJECTS_API)
    try:
        projects = response.json()
        for i in projects["response"]:
            print(i)

    except (json.decoder.JSONDecodeError, KeyError):
        print_error(f"[get_listing] Error reading response: {response.text}")
        sys.exit(1)


def get_listing(user_input: UserInput, session: Session) -> None:
    """
        Gets the json in the form {data: [{name:str, size: str, children: list[dict]}]}
        and prints the values in a certain way depending on it being default, -m or -r.
    :param session: Session object.
    :return: None
    """
    recursive_str = "true" if user_input.recursive else "false"
    response = session.get(
        LIST_FILES_URL,
        params={
            "paths": Path(f"{user_input.project}/{user_input.list_dir}").as_posix(),
            "recursive": recursive_str,
            "projectcode": user_input.project,
        },
    )
    try:
        datafiles = json.loads(response.text)
    except json.decoder.JSONDecodeError:
        print_error(f"[get_listing] Error reading response: {response.text}")
        sys.exit(1)
    files: list[FileEntry] = datafiles["data"]
    max_depth: int | None = None if user_input.recursive else 1
    print_listing(files, user_input.show_md5, max_depth=max_depth)


class FileEntry(TypedDict):
    path: str
    md5: str
    size: str
    file_status: str
    byte_size: int
    fast_hash: str


@dataclass
class DirNode:
    dirs: dict[str, "DirNode"] = field(default_factory=dict)
    files: list[FileEntry] = field(default_factory=list)


def print_listing(
    files: list[FileEntry], show_md5: bool, max_depth: int | None = None
) -> None:
    if show_md5:
        for file in files:
            print(f"{file['md5']}  {file['path']}")
        return
    root = build_tree(files)
    for name, child in sorted(root.dirs.items()):
        print_info(name)
        print_tree(child, max_depth=max_depth)


def print_tree(
    node: DirNode, prefix: str = "", depth: int = 0, max_depth: int | None = None
) -> None:
    if max_depth is not None and depth > max_depth:
        return
    entries: list[tuple[str, DirNode | FileEntry]] = [
        *sorted(node.dirs.items()),
        *sorted(
            ((f["path"].rsplit("/", 1)[-1], f) for f in node.files), key=lambda e: e[0]
        ),
    ]
    for i, (name, child) in enumerate(entries):
        last = i == len(entries) - 1
        print(prefix + ("└── " if last else "├── "), end="")
        if isinstance(child, DirNode):
            print_info(name)
            print_tree(
                child, prefix + ("    " if last else "│   "), depth + 1, max_depth
            )
        else:
            print_warning(name, end="")
            print(" Size: ", end="")
            print_error(child["size"], end="")
            print(" Status: ", end="")
            print_error(child["file_status"])


def build_tree(files: list[FileEntry]) -> DirNode:
    root = DirNode()
    for file in files:
        node = root
        for part in file["path"].split("/")[:-1]:
            node = node.dirs.setdefault(part, DirNode())
        node.files.append(file)
    return root
