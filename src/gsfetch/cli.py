import sys

from gsfetch.downloading import Downloader
from gsfetch.helpers.constants import GSFETCH_VERSION
from gsfetch.helpers.credentials import CredentialError, run_configure
from gsfetch.helpers.print_functions import print_error, print_info
from gsfetch.listing import get_listing, list_all_projects
from gsfetch.options import UserInput
from gsfetch.session import Session


def main() -> None:
    user_input = UserInput()
    user_input.parse()

    if user_input.show_version:
        print_info(f"GSFetch version: {GSFETCH_VERSION}")
        sys.exit(0)
    if user_input.configure:
        try:
            run_configure(
                user_input.config_path,
                user_input.host,
                show=user_input.configure_show,
                clear=user_input.configure_clear,
            )
        except CredentialError as e:
            print_error(str(e))
            sys.exit(1)
        return
    session = Session(user_input)
    if user_input.list_projects:
        list_all_projects(session)
    elif user_input.list_data:
        get_listing(user_input, session)
    elif user_input.download_data:
        downloader = Downloader(user_input, session)
        downloader.run()


def run() -> None:
    try:
        main()
    except KeyboardInterrupt:
        print()
        sys.exit(1)
