import datetime
import io
import pickle
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest

from gsfetch import session as session_module
from gsfetch.helpers.constants import CLIENT_VERSION
from gsfetch.helpers.credentials import ENV_CLIENT_ID, Credentials
from gsfetch.options import UserInput
from gsfetch.session import TOKEN_EXPIRY_MARGIN_SECONDS, Session

from .conftest import HOST, TOKEN_URL, query_of


class TtyStdin(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_init_fetches_token(session: Session, token_endpoint: Any) -> None:
    assert session.token == "tok"
    assert token_endpoint.call_count == 1


def test_expire_time_includes_margin(
    env_credentials: None, token_endpoint: Any, user_input: UserInput
) -> None:
    before = datetime.datetime.now()
    session = Session(user_input)
    after = datetime.datetime.now()
    assert session.expire_time is not None
    lifetime = datetime.timedelta(seconds=3600 - TOKEN_EXPIRY_MARGIN_SECONDS)
    assert before + lifetime <= session.expire_time <= after + lifetime


def test_short_lifetime_is_clamped_to_zero(
    env_credentials: None, requests_mock: Any, user_input: UserInput
) -> None:
    requests_mock.post(TOKEN_URL, json={"access_token": "tok", "expires_in": 10})
    session = Session(user_input)
    assert session.expire_time is not None
    assert session.expire_time <= datetime.datetime.now()


def test_uses_config_file_credentials(
    requests_mock: Any, user_input: UserInput, write_config: Callable[..., Path]
) -> None:
    write_config(f"[{HOST}]\nclient_id = file-id\nclient_secret = file-secret\n")
    token = requests_mock.post(
        TOKEN_URL, json={"access_token": "tok", "expires_in": 3600}
    )
    Session(user_input)
    assert token.call_count == 1


def test_host_trailing_slash_is_stripped(
    env_credentials: None, token_endpoint: Any, user_input: UserInput
) -> None:
    user_input.host = f"{HOST}/"
    Session(user_input)
    assert token_endpoint.last_request.url == TOKEN_URL


def test_missing_credentials_without_tty_exits(
    monkeypatch: pytest.MonkeyPatch,
    user_input: UserInput,
    read_output: Callable[[], str],
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO())
    with pytest.raises(SystemExit) as exc:
        Session(user_input)
    assert exc.value.code == 1
    output = read_output()
    assert f"No credentials configured for {HOST}" in output
    assert "gsfetch configure" in output


def test_missing_credentials_with_tty_configures(
    monkeypatch: pytest.MonkeyPatch,
    user_input: UserInput,
    token_endpoint: Any,
    read_output: Callable[[], str],
) -> None:
    monkeypatch.setattr("sys.stdin", TtyStdin())
    calls: list[Any] = []

    def fake_configure(store: Any) -> Credentials:
        calls.append(store)
        return Credentials("new-id", "new-secret", "prompt")

    monkeypatch.setattr(session_module, "configure_interactively", fake_configure)
    session = Session(user_input)
    assert len(calls) == 1
    assert calls[0].host == HOST
    assert calls[0].config_path == user_input.config_path
    assert session.token == "tok"
    assert "let's set them up" in read_output()


def test_invalid_credential_config_exits(
    monkeypatch: pytest.MonkeyPatch,
    user_input: UserInput,
    read_output: Callable[[], str],
) -> None:
    monkeypatch.setenv(ENV_CLIENT_ID, "only-id")
    with pytest.raises(SystemExit) as exc:
        Session(user_input)
    assert exc.value.code == 1
    assert "or neither" in read_output()


def test_rejected_credentials_exit(
    env_credentials: None,
    requests_mock: Any,
    user_input: UserInput,
    read_output: Callable[[], str],
) -> None:
    requests_mock.post(TOKEN_URL, status_code=401, json={"error": "invalid_client"})
    with pytest.raises(SystemExit) as exc:
        Session(user_input)
    assert exc.value.code == 1
    assert "was rejected" in read_output()


def test_get_sends_bearer_token(session: Session, requests_mock: Any) -> None:
    endpoint = requests_mock.get(f"{HOST}/public_api/projects", json={"response": []})
    response = session.get("public_api/projects")
    assert response.json() == {"response": []}
    assert endpoint.last_request.headers["Authorization"] == "Bearer tok"


def test_get_strips_leading_slash(session: Session, requests_mock: Any) -> None:
    endpoint = requests_mock.get(f"{HOST}/public_api/projects", json={})
    session.get("/public_api/projects")
    assert endpoint.call_count == 1


def test_get_merges_headers_and_token_wins(
    session: Session, requests_mock: Any
) -> None:
    endpoint = requests_mock.get(f"{HOST}/x", json={})
    session.get("x", headers={"X-Extra": "1", "Authorization": "Bearer spoofed"})
    headers = endpoint.last_request.headers
    assert headers["X-Extra"] == "1"
    assert headers["Authorization"] == "Bearer tok"


def test_get_passes_params_and_timeout(session: Session, requests_mock: Any) -> None:
    endpoint = requests_mock.get(f"{HOST}/x", json={})
    session.get("x", timeout=5, params={"paths": "a;b"})
    assert endpoint.last_request.timeout == 5
    assert (
        endpoint.last_request.url
        == f"{HOST}/x?{urlencode({'paths': 'a;b', 'version': CLIENT_VERSION})}"
    )


def test_get_version_param_wins(session: Session, requests_mock: Any) -> None:
    endpoint = requests_mock.get(f"{HOST}/x", json={})
    session.get("x", params={"version": "spoofed"})
    assert query_of(endpoint.last_request) == {"version": [CLIENT_VERSION]}


def test_get_default_timeout(session: Session, requests_mock: Any) -> None:
    endpoint = requests_mock.get(f"{HOST}/x", json={})
    session.get("x")
    assert endpoint.last_request.timeout == 30


@pytest.mark.parametrize("status", [400, 403, 404, 500])
def test_get_error_exits(
    session: Session, requests_mock: Any, read_output: Callable[[], str], status: int
) -> None:
    requests_mock.get(f"{HOST}/x", status_code=status, text="something broke")
    with pytest.raises(SystemExit) as exc:
        session.get("x")
    assert exc.value.code == 1
    assert "Failed to make request to x with message: something broke" in read_output()


def test_get_reuses_valid_token(
    session: Session, requests_mock: Any, token_endpoint: Any
) -> None:
    requests_mock.get(f"{HOST}/x", json={})
    session.get("x")
    session.get("x")
    assert token_endpoint.call_count == 1


def test_get_refreshes_expired_token(session: Session, requests_mock: Any) -> None:
    endpoint = requests_mock.get(f"{HOST}/x", json={})
    session.expire_time = datetime.datetime.now() - datetime.timedelta(seconds=1)
    requests_mock.post(TOKEN_URL, json={"access_token": "fresh", "expires_in": 3600})
    session.get("x")
    assert session.token == "fresh"
    assert endpoint.last_request.headers["Authorization"] == "Bearer fresh"


@pytest.mark.parametrize("attribute", ["token", "expire_time"])
def test_get_fetches_token_when_missing(
    session: Session, requests_mock: Any, attribute: str
) -> None:
    requests_mock.get(f"{HOST}/x", json={})
    token = requests_mock.post(
        TOKEN_URL, json={"access_token": "again", "expires_in": 3600}
    )
    setattr(session, attribute, None)
    session.get("x")
    assert token.call_count == 1
    assert session.token == "again"


def test_refresh_failure_exits(
    session: Session, requests_mock: Any, read_output: Callable[[], str]
) -> None:
    session.expire_time = datetime.datetime.now() - datetime.timedelta(seconds=1)
    requests_mock.post(TOKEN_URL, status_code=500, text="down")
    with pytest.raises(SystemExit) as exc:
        session.get("x")
    assert exc.value.code == 1
    assert "Could not obtain an access token (500): down" in read_output()


def test_session_is_picklable(session: Session) -> None:
    restored = pickle.loads(pickle.dumps(session))
    assert restored.token == session.token
    assert restored.expire_time == session.expire_time
