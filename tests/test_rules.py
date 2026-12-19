import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from rules import CURRENT, LEGACY, OutOfScope, Reject, convert, parse_time  # noqa: E402

STATIONS = set(range(101, 126))
ITEMS = {1, 3, 5, 6, 8, 9}


def legacy(*fields):
    return convert(LEGACY, list(fields), STATIONS, ITEMS)


def current(*fields):
    return convert(CURRENT, list(fields), STATIONS, ITEMS)


def test_legacy_time_format_becomes_timestamp():
    row = legacy("2020010100", "101", "1", "0.004", "0", "0", "0")
    assert row.measured_at == datetime(2020, 1, 1, 0)
    assert row.avg_value == "0.004"
    assert row.saved_at is None


def test_current_time_and_saved_at():
    row = current("2020-01-01 00:00:00", "107", "9", "18.0000", "0", "0", "0", "2020-01-01 00:59:09")
    assert row.measured_at == datetime(2020, 1, 1, 0)
    assert row.saved_at == datetime(2020, 1, 1, 0, 59, 9)


def test_value_string_is_kept_as_is_no_float_rounding():
    assert legacy("2020010100", "101", "5", "0.1", "0", "0", "0").avg_value == "0.1"


def test_negative_missing_marker_is_kept_not_changed():
    assert legacy("2020010100", "101", "1", "-9999", "4", "0", "0").avg_value == "-9999"


@pytest.mark.parametrize("text, reason", [
    ("2020010124", "24시"),
    ("2020023100", "없는 날짜"),
    ("20200101", "형식 오류"),
])
def test_legacy_bad_times_are_rejected_with_reason(text, reason):
    with pytest.raises(Reject, match=reason):
        parse_time(LEGACY, text)


def test_unknown_station_in_legacy_is_an_error():
    with pytest.raises(Reject, match="코드표에 없는"):
        legacy("2020010100", "999", "1", "0.004", "0", "0", "0")


def test_unknown_station_or_item_in_current_is_out_of_scope_not_error():
    with pytest.raises(OutOfScope):
        current("2020-01-01 00:00:00", "312", "1", "0.0040", "0", "0", "0", "")
    with pytest.raises(OutOfScope):
        current("2020-01-01 00:00:00", "101", "11", "302.0", "0", "0", "0", "")


@pytest.mark.parametrize("fields, reason", [
    (("2020010100", "101", "1", "", "0", "0", "0"), "평균값 없음"),
    (("2020010100", "101", "1", "N/A", "0", "0", "0"), "숫자가 아님"),
    (("2020010100", "101", "1", "0.004", "3", "0", "0"), "측정기 상태"),
    (("2020010100", "101", "1", "0.004", "0", "2", "0"), "국가 기준초과"),
    (("2020010100", "101", "1", "0.004", "0", "0"), "열 개수"),
])
def test_bad_rows_are_rejected_with_reason(fields, reason):
    with pytest.raises(Reject, match=reason):
        legacy(*fields)


def test_empty_status_in_current_is_rejected():
    with pytest.raises(Reject, match="측정기 상태"):
        current("2020-01-01 00:00:00", "101", "1", "0.0040", "", "0", "0", "")
