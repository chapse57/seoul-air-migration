"""걸러 쓰는 규칙(sql/valid_views.sql)을 작은 가짜 자료로 시험한다. TEST_DSN 이 있을 때만 돈다.

    TEST_DSN="postgresql://postgres@/air_test?host=/tmp&port=5498" pytest tests
"""
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import psycopg
import pytest

DSN = os.environ.get("TEST_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="TEST_DSN 없음")
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))


def hours(day, n, value, status=0, start=0):
    base = datetime.fromisoformat(day)
    return [(base + timedelta(hours=start + h), value, status) for h in range(n)]


@pytest.fixture
def conn():
    with psycopg.connect(DSN) as c:
        c.execute((ROOT / "sql" / "schema.sql").read_text())
        c.execute("insert into ref_station values (101, '종로구', null, 1, null)")
        c.execute("insert into ref_item values (9, 'PM2.5', 'PM25', 'ug', 0)")
        rows = []
        rows += hours("2021-01-01", 18, 20)                    # 유효 18시간: 일평균 계산
        rows += hours("2021-01-02", 17, 20)                    # 17시간: 일평균 안 냄
        rows += hours("2021-01-03", 23, 20)                    # 정상 23시간
        rows += hours("2021-01-03", 1, 985, status=1, start=23)  # 교정 중 985: 빠져야 함
        rows += hours("2021-01-04", 23, 40)                    # 일평균 40: 기준 35 초과
        rows += hours("2021-01-04", 1, -9.999, status=4, start=23)  # 결측 표시: 빠져야 함
        rows += hours("2021-01-05", 24, 35)                    # 정확히 35: 초과 아님
        with c.cursor() as cur:
            cur.executemany(
                "insert into measurement values ('legacy', %s, 101, 9, %s, %s, 0, 0, null, 't', 1)", rows)
        c.execute((ROOT / "sql" / "valid_views.sql").read_text())
        yield c
        c.rollback()


def test_daily_mean_needs_18_valid_hours(conn):
    days = dict(conn.execute("select day::text, valid_hours from valid_daily").fetchall())
    assert days["2021-01-01"] == 18
    assert "2021-01-02" not in days


def test_calibration_and_missing_markers_are_excluded(conn):
    means = dict(conn.execute("select day::text, daily_mean from valid_daily").fetchall())
    assert float(means["2021-01-03"]) == 20
    assert float(means["2021-01-04"]) == 40


def test_exceedance_is_strictly_above_standard(conn):
    import impact
    over = conn.execute("select count(*) from valid_daily where daily_mean > 35").fetchone()[0]
    assert over == 1
    assert impact.verdict(35, 35) == "달성"
    assert impact.verdict(35.01, 35) == "초과"
    assert impact.verdict(None, 35) == "판정 불가"


def test_annual_mean_needs_75_percent_of_year(conn):
    valid = conn.execute("select is_valid, year_hours from valid_annual").fetchone()
    assert valid == (False, 8760)
