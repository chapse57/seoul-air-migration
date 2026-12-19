"""이관 규칙. 파일을 읽는 코드와 분리해 두어서 규칙만 따로 시험할 수 있다.

구 시스템(대기오염측정망시스템, AIR_HOUR_연도.csv)
    UTF-8(BOM), 측정일시 = YYYYMMDDHH, 열 이름 "측정항목"
신 시스템(신대기환경정보시스템, air_monitor_연월.csv)
    CP949, 측정일시 = YYYY-MM-DD HH:MM:SS, 열 이름 "측정항목 코드", "저장일시" 열이 더 있음
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

LEGACY = "legacy"
CURRENT = "current"

ENCODING = {LEGACY: "utf-8-sig", CURRENT: "cp949"}

HEADER = {
    LEGACY: ["측정일시", "측정소 코드", "측정항목", "평균값", "측정기 상태",
             "국가 기준초과 구분", "지자체 기준초과 구분"],
    CURRENT: ["측정일시", "측정소 코드", "측정항목 코드", "평균값", "측정기 상태",
              "국가 기준초과 구분", "지자체 기준초과 구분", "저장일시"],
}

# 측정기 상태: 0 정상, 1 교정, 2 비정상, 4 전원단절, 8 보수중, 9 자료이상
STATUS_CODES = {"0", "1", "2", "4", "8", "9"}
FLAG_CODES = {"0", "1"}

_VALUE = re.compile(r"^-?\d+(\.\d+)?$")
_INT = re.compile(r"^\d+$")


class Reject(Exception):
    """이 줄은 옮기지 않고 이유와 함께 남긴다."""


class OutOfScope(Exception):
    """공개 코드표에 없는 측정소나 항목. 잘못된 자료가 아니라 이관 범위 밖이다."""


@dataclass(frozen=True)
class Row:
    measured_at: datetime
    station_code: int
    item_code: int
    avg_value: str          # 숫자 문자열 그대로 넘겨서 반올림 오차를 만들지 않는다
    instrument_status: int
    national_exceed: int
    local_exceed: int
    saved_at: datetime | None

    @property
    def key(self) -> tuple:
        return (self.measured_at, self.station_code, self.item_code)


def parse_time(system: str, text: str) -> datetime:
    text = text.strip()
    if system == LEGACY:
        if not re.fullmatch(r"\d{10}", text):
            raise Reject(f"측정일시 형식 오류: {text!r}")
        hour = int(text[8:10])
        if hour == 24:
            raise Reject("측정일시 24시 표기 (00~23시 체계와 다름)")
        try:
            return datetime.strptime(text, "%Y%m%d%H")
        except ValueError:
            raise Reject(f"없는 날짜나 시각: {text!r}") from None
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        raise Reject(f"측정일시 형식 오류: {text!r}") from None


def _code(text: str, label: str) -> int:
    text = text.strip()
    if not _INT.fullmatch(text):
        raise Reject(f"{label} 형식 오류: {text!r}")
    return int(text)


def _flag(text: str, allowed: set[str], label: str) -> int:
    text = (text or "").strip()
    if text not in allowed:
        raise Reject(f"{label} 값 오류: {text!r}")
    return int(text)


def convert(system: str, fields: list[str], stations: set[int], items: set[int]) -> Row:
    """원본 한 줄을 이관 대상 구조로 바꾼다. 실패하면 Reject 또는 OutOfScope."""
    expected = len(HEADER[system])
    if len(fields) != expected:
        raise Reject(f"열 개수 {len(fields)}개 (기대 {expected}개)")

    station = _code(fields[1], "측정소 코드")
    item = _code(fields[2], "측정항목 코드")

    if station not in stations or item not in items:
        if system == LEGACY:
            # 구 시스템 자료는 모두 코드표 안에 있어야 한다. 없으면 이관 오류로 본다.
            raise Reject(f"코드표에 없는 측정소 {station} 또는 항목 {item}")
        raise OutOfScope()

    measured_at = parse_time(system, fields[0])

    value = fields[3].strip()
    if value == "":
        raise Reject("평균값 없음")
    if not _VALUE.fullmatch(value):
        raise Reject(f"평균값이 숫자가 아님: {value!r}")

    status = _flag(fields[4], STATUS_CODES, "측정기 상태")
    national = _flag(fields[5], FLAG_CODES, "국가 기준초과 구분")
    local = _flag(fields[6], FLAG_CODES, "지자체 기준초과 구분")

    saved_at = None
    if system == CURRENT and fields[7].strip():
        try:
            saved_at = datetime.strptime(fields[7].strip(), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            raise Reject(f"저장일시 형식 오류: {fields[7]!r}") from None

    return Row(measured_at, station, item, value, status, national, local, saved_at)
