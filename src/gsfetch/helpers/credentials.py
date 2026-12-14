import configparser
import getpass
import os
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from gsfetch.helpers.constants import CA_BUNDLE, TOKEN_ENDPOINT
from gsfetch.helpers.print_functions import print_info

ENV_CONFIG = "GSFETCH_CONFIG"
ENV_CLIENT_ID = "GSFETCH_CLIENT_ID"
ENV_CLIENT_SECRET = "GSFETCH_CLIENT_SECRET"
STORAGE_AUTO = "auto"
API_CREDENTIALS_PAGE = "users/api-credentials"


class CredentialError(Exception):
    pass


@dataclass(frozen=True)
class Credentials:
    client_id: str
    client_secret: str
    source: str


def default_config_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "gsfetch" / "config.ini"


def resolve_config_path(cli_path: str | None) -> Path:
    chosen = cli_path or os.environ.get(ENV_CONFIG)
    if chosen:
        return Path(chosen).expanduser().resolve()
    return default_config_path()


class CredentialStore:
    def __init__(self, config_path: Path, host: str) -> None:
        self.config_path = config_path
        self.host = host.rstrip("/")

    def load(self) -> Credentials | None:
        env_id = os.environ.get(ENV_CLIENT_ID)
        env_secret = os.environ.get(ENV_CLIENT_SECRET)
        if env_id and env_secret:
            return Credentials(env_id, env_secret, "environment variables")
        if env_id or env_secret:
            raise CredentialError(
                f"Set both {ENV_CLIENT_ID} and {ENV_CLIENT_SECRET}, or neither."
            )
        parser = self._read()
        if not parser.has_section(self.host):
            return None
        section = parser[self.host]
        client_id = section.get("client_id")
        if not client_id:
            raise CredentialError(
                f"No client_id for {self.host} in {self.config_path}, run 'gsfetch configure'."
            )
        else:
            secret = section.get("client_secret")
            source = str(self.config_path)
        if not secret:
            raise CredentialError(
                f"No client secret found for {self.host} ({source}), run 'gsfetch configure'."
            )
        return Credentials(client_id, secret, source)

    def save(self, credentials: Credentials):
        parser = self._read()
        section: dict[str, str] = {"client_id": credentials.client_id}
        section["client_secret"] = credentials.client_secret
        parser[self.host] = section
        self._write(parser)

    def clear(self) -> bool:
        parser = self._read()
        if not parser.has_section(self.host):
            return False
        parser.remove_section(self.host)
        self._write(parser)
        return True

    def describe(self) -> list[str]:
        lines = [f"Config file: {self.config_path}", f"Host: {self.host}"]
        if os.environ.get(ENV_CLIENT_ID) or os.environ.get(ENV_CLIENT_SECRET):
            lines.append(
                f"{ENV_CLIENT_ID}/{ENV_CLIENT_SECRET} are set and override the config file"
            )
        parser = self._read()
        if not parser.has_section(self.host):
            lines.append("No credentials configured for this host")
            return lines
        section = parser[self.host]
        lines.append(f"Client ID: {section.get('client_id', '<missing>')}")
        return lines

    def _read(self) -> configparser.ConfigParser:
        parser = configparser.ConfigParser(interpolation=None)
        if self.config_path.exists():
            self._check_permissions()
            parser.read(self.config_path, encoding="utf-8")
        return parser

    def _write(self, parser: configparser.ConfigParser) -> None:
        self.config_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp_path = self.config_path.with_name(f"{self.config_path.name}.tmp")
        fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        if os.name == "posix":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            parser.write(handle)
        os.replace(tmp_path, self.config_path)

    def _check_permissions(self) -> None:
        if os.name != "posix":
            return
        if self.config_path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise CredentialError(
                f"{self.config_path} is accessible by other users. Fix it with: chmod 600 {self.config_path}"
            )


def request_token(host: str, credentials: Credentials) -> dict[str, Any]:
    try:
        response = requests.post(
            f"{host.rstrip('/')}/{TOKEN_ENDPOINT}",
            auth=(credentials.client_id, credentials.client_secret),
            data={"grant_type": "client_credentials"},
            verify=CA_BUNDLE,
            timeout=30,
        )
    except requests.RequestException as e:
        raise CredentialError(f"Could not reach {host}: {e}") from e
    if (
        response.status_code in (400, 401)
        and _oauth_error(response) == "invalid_client"
    ):
        raise CredentialError(
            f"The client ID or secret from {credentials.source} was rejected. It may have been revoked; "
            f"create a new one at {host.rstrip('/')}/{API_CREDENTIALS_PAGE} and run 'gsfetch configure'."
        )
    if not response.ok:
        raise CredentialError(
            f"Could not obtain an access token ({response.status_code}): {response.text}"
        )
    return response.json()


def _oauth_error(response: requests.Response) -> str | None:
    try:
        return response.json().get("error")
    except ValueError:
        return None


def prompt_credentials() -> Credentials:
    client_id = input("Client ID: ").strip()
    client_secret = getpass.getpass("Client secret (input hidden): ").strip()
    if not client_id or not client_secret:
        raise CredentialError("Both a client ID and a client secret are required.")
    return Credentials(client_id, client_secret, "prompt")


def configure_interactively(store: CredentialStore) -> Credentials:
    print_info(
        f"Create an API secret at {store.host}/{API_CREDENTIALS_PAGE} and enter it below."
    )
    credentials = prompt_credentials()
    request_token(store.host, credentials)
    store.save(credentials)
    location = str(store.config_path)
    print_info(f"Credentials verified and saved in {location}.")
    return credentials


def run_configure(config_path: Path, host: str, show: bool, clear: bool) -> None:
    store = CredentialStore(config_path, host)
    if show:
        for line in store.describe():
            print_info(line)
        return
    if clear:
        if store.clear():
            print_info(f"Removed the credentials for {store.host}.")
        else:
            print_info(f"No credentials were configured for {store.host}.")
        return
    configure_interactively(store)
