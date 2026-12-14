import argparse
import os
import sys
from argparse import Namespace
from pathlib import Path

from gsfetch.helpers import print_functions
from gsfetch.helpers.constants import (
    CONFIGURE_EXAMPLE_MESSAGE,
    DOWNLOAD_EXAMPLE_MESSAGE,
    HOST_URL,
    LIST_EXAMPLE_MESSAGE,
)
from gsfetch.helpers.credentials import (
    ENV_CONFIG,
    default_config_path,
    resolve_config_path,
)


class UserInput:
    def __init__(self) -> None:
        self.host: str = HOST_URL
        self.recursive: bool = False
        self.project: str | None = None
        self.config_path: Path = default_config_path()

        self.show_version: bool = False

        self.configure: bool = False
        self.configure_show: bool = False
        self.configure_clear: bool = False

        self.list_data: bool = False
        self.list_projects: bool = False
        self.show_md5: bool = False
        self.list_dir: str | None = None

        self.download_data: bool = False
        self.download_paths: list[str] | None = None
        self.threads: int = 1
        self.output_folder: Path = Path(os.getcwd())

    def create_argparser(self) -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(
            prog="gsfetch",
            description="GSFETCH command-line tool for downloading customer data from GenomeScan using a CLI",
        )
        subparsers = parser.add_subparsers(
            title="subcommands",
            description="valid subcommands",
            help="Use subcommand with -h for additional help",
            dest="subparser_name",
        )

        parser.add_argument(
            "-H",
            "--host",
            default=HOST_URL,
            help="The host site default is %(default)s",
        )
        parser.add_argument(
            "-c",
            "--config",
            default=None,
            help=f"Path of the config file, can also be set with {ENV_CONFIG}. Default is {default_config_path()}",
        )
        parser.add_argument(
            "-v",
            "--version",
            help="show the software version and exit",
            action="store_true",
        )

        project_parser = argparse.ArgumentParser(add_help=False)
        project_parser.add_argument(
            "PROJECT",
            help="Name of project you want in more detail",
            nargs="?",
        )

        download_and_listing_shared = argparse.ArgumentParser(add_help=False)
        download_and_listing_shared.add_argument(
            "-n",
            "--non-recursive",
            action="store_true",
            help="Do not list or download recursively",
        )

        subparser_configure = subparsers.add_parser(
            "configure",
            formatter_class=argparse.RawDescriptionHelpFormatter,
            help="Store the API client ID and secret used to log in",
            epilog=CONFIGURE_EXAMPLE_MESSAGE,
        )
        configure_actions = subparser_configure.add_mutually_exclusive_group()
        configure_actions.add_argument(
            "--show",
            action="store_true",
            help="Show the config file location and where the secret is stored, never the secret itself",
        )
        configure_actions.add_argument(
            "--clear",
            action="store_true",
            help="Remove the stored credentials for the host",
        )

        subparser_list = subparsers.add_parser(
            "list",
            formatter_class=argparse.RawDescriptionHelpFormatter,
            help="List all files for a project or all projects if no project is provided",
            epilog=LIST_EXAMPLE_MESSAGE,
            parents=[project_parser, download_and_listing_shared],
        )
        subparser_list.add_argument(
            "PATH",
            nargs="?",
            default=".",
            help="Show files from the given dir or leave empty for all data",
        )
        subparser_list.add_argument(
            "-md5",
            "--md5sums",
            action="store_true",
            default=False,
            help="Print a flat list of the paths and md5sums for all files within the list command",
        )

        subparser_download = subparsers.add_parser(
            "download",
            formatter_class=argparse.RawDescriptionHelpFormatter,
            help="Download all or a subset of files and directories for the given project",
            epilog=DOWNLOAD_EXAMPLE_MESSAGE,
            parents=[project_parser, download_and_listing_shared],
        )
        subparser_download.add_argument(
            "TARGET",
            help="Directories/Files to download separated by spaces. Leave empty to download everything",
            nargs="*",
        )
        subparser_download.add_argument(
            "-o",
            "--output",
            default=os.getcwd(),
            help="Directory that downloaded files will go in, default the directory this cli is ran from",
        )
        subparser_download.add_argument(
            "-t",
            "--threads",
            help="Number of processes used to download data simultaneously, default is the cpu count of this machine",
            type=self._check_positive_int,
            default=os.cpu_count() if os.cpu_count() is not None else 1,
        )
        return parser

    def _check_positive_int(self, value):
        value = int(value)
        if value <= 0:
            raise argparse.ArgumentTypeError(
                "Number of processes should be more then 0"
            )
        return value

    def parse(self) -> None:
        parser: argparse.ArgumentParser = self.create_argparser()
        args = parser.parse_args()
        self.show_version = args.version
        self.host = args.host
        self.config_path = resolve_config_path(args.config)
        if self.show_version:
            return

        if args.host != HOST_URL:
            print_functions.print_info(f"Using alternative host {args.host}")

        match args.subparser_name:
            case "configure":
                self._set_configure_args(args)
            case "list":
                self._set_project_args(args)
                self._set_list_args(args)
            case "download":
                self._set_project_args(args)
                self._set_download_args(args)
            case _:
                parser.print_help()
                sys.exit(0)

    def _set_project_args(self, args: Namespace) -> None:
        self.recursive = not args.non_recursive
        self.project = args.PROJECT

    def _set_configure_args(self, args: Namespace) -> None:
        self.configure = True
        self.configure_show = args.show
        self.configure_clear = args.clear

    def _set_list_args(self, args: Namespace) -> None:
        if self.project is None:
            self.list_projects = True
            return
        self.list_data = True
        self.list_dir = args.PATH
        self.show_md5 = args.md5sums

    def _set_download_args(self, args: Namespace) -> None:
        if self.project is None:
            print_functions.print_error("When downloading always provide a project")
            sys.exit(1)

        self.download_data = True

        paths: list[str] = args.TARGET
        for index, path in enumerate(paths):
            cleaned_path = path.replace("\\", "/").strip("/")
            if not cleaned_path.startswith(f"{self.project}/"):
                cleaned_path = f"{self.project}/{cleaned_path}"
            paths[index] = cleaned_path
        self.download_paths = paths
        self.threads = args.threads
        self.output_folder = Path(args.output).resolve()
