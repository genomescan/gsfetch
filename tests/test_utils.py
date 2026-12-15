import pytest

from gsfetch.helpers.utils import human_readable_eta, size_of_metric_fmt


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, ""),
        (1, "1s"),
        (59, "59s"),
        (60, "1m"),
        (65, "1m"),
        (3600, "1h"),
        (3900, "1h5m"),
        (86400, "1d"),
        (129600, "1d12h"),
        (131400, "1d12h30m"),
        (5.0, "5s"),
        (90.5, "1m"),
    ],
)
def test_human_readable_eta(seconds: float, expected: str) -> None:
    assert human_readable_eta(seconds) == expected


def test_human_readable_eta_hides_seconds_when_hours_present() -> None:
    assert human_readable_eta(3630) == "1h"


@pytest.mark.parametrize(
    ("num", "expected"),
    [
        (0, "0.0 B"),
        (999, "999.0 B"),
        (1000, "1.0 KB"),
        (1536, "1.5 KB"),
        (123456.78, "123.5 KB"),
        (1_000_000, "1.0 MB"),
        (1_000_000_000, "1.0 GB"),
        (1_000_000_000_000, "1.0 TB"),
        (1e15, "1.0 PB"),
        (1e18, "1.0 EB"),
        (1e21, "1.0 ZB"),
        (1e24, "1.0 YB"),
        (1e27, "1000.0 YB"),
        (-1500, "-1.5 KB"),
    ],
)
def test_size_of_metric_fmt(num: float, expected: str) -> None:
    assert size_of_metric_fmt(num) == expected


def test_size_of_metric_fmt_custom_suffix() -> None:
    assert size_of_metric_fmt(1000, suffix="bps") == "1.0 Kbps"
