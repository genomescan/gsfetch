import datetime
import sys
import time
from typing import Any

import requests

from gsfetch.helpers.constants import CA_BUNDLE, CLIENT_VERSION
from gsfetch.helpers.credentials import (
    ENV_CLIENT_ID,
    ENV_CLIENT_SECRET,
    CredentialError,
    Credentials,
    CredentialStore,
    configure_interactively,
    request_token,
)
from gsfetch.helpers.print_functions import print_error, print_info, print_warning
from gsfetch.options import UserInput

TOKEN_EXPIRY_MARGIN_SECONDS = 60


class Session:
    def __init__(self, user_input: UserInput) -> None:
        self._user_input = user_input
        self._host: str = user_input.host.rstrip("/")
        self.token: str | None = None
        self.expire_time: datetime.datetime | None = None
        self._credentials: Credentials = self._load_credentials()
        self._create_token()

    def _load_credentials(self) -> Credentials:
        store = CredentialStore(self._user_input.config_path, self._host)
        try:
            credentials = store.load()
            if credentials is not None:
                return credentials
            if not sys.stdin.isatty():
                raise CredentialError(
                    f"No credentials configured for {self._host}. Run 'gsfetch configure' "
                    f"or set {ENV_CLIENT_ID} and {ENV_CLIENT_SECRET}."
                )
            print_info(f"No credentials found for {self._host}, let's set them up.")
            return configure_interactively(store)
        except CredentialError as e:
            print_error(str(e))
            sys.exit(1)

    def _create_token(self) -> None:
        try:
            token_data = request_token(self._host, self._credentials)
        except CredentialError as e:
            print_error(str(e))
            sys.exit(1)
        self.token = token_data["access_token"]
        lifetime = max(int(token_data["expires_in"]) - TOKEN_EXPIRY_MARGIN_SECONDS, 0)
        self.expire_time = datetime.datetime.now() + datetime.timedelta(
            seconds=lifetime
        )

    def _ensure_token(self) -> None:
        if (
            self.token is None
            or self.expire_time is None
            or datetime.datetime.now() >= self.expire_time
        ):
            self._create_token()

    def _bearer_header(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    def get(
        self,
        endpoint: str,
        timeout: int = 30,
        headers: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        **kwargs,
    ) -> requests.Response:
        self._ensure_token()
        headers = {**(headers or {}), **self._bearer_header()}
        params = {**(params or {}), **{"version": CLIENT_VERSION}}
        response = requests.get(
            f"{self._host.rstrip('/')}/{endpoint.lstrip('/')}",
            headers=headers,
            verify=CA_BUNDLE,
            timeout=timeout,
            params=params,
            **kwargs,
        )
        if not response.ok:
            if response.status_code == 429:
                # deal with the rejection and wait a bit
                seconds_till_oke_s = response.headers.get("retry-after", None)
                if seconds_till_oke_s is None:
                    print_error(
                        f"Failed to make request to {endpoint} with message: {response.text}"
                    )
                    sys.exit(1)
                seconds_till_oke = int(seconds_till_oke_s)
                print_warning(response.json()["detail"])
                while seconds_till_oke + 1 > 0:
                    sys.stdout.write(
                        f"Waiting {seconds_till_oke} seconds before retrying the request...\r"
                    )
                    sys.stdout.flush()
                    time.sleep(1)
                    seconds_till_oke -= 1
                    sys.stdout.write("\r\033[K")
                    sys.stdout.flush()
                return self.get(
                    endpoint, timeout=timeout, headers=headers, params=params
                )
            print_error(
                f"Failed to make request to {endpoint} with message: {response.text}"
            )
            sys.exit(1)
        return response
