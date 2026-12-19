"""작은 가짜 파일로 이관 전체를 돌려 본다. 실제 PostgreSQL이 필요해서 TEST_DSN 이 있을 때만 돈다.

    TEST_DSN="postgresql://postgres@/air_test?host=/tmp&port=5498" pytest tests
"""
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import psycopg
import pytest

DSN = os.environ.get("TEST_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="TEST_DSN 없음")
ROOT = Path(__file__).parent.parent


def write(path: Path, text: str, encoding: str):
    path.write_bytes(text.encode(encoding))


def test_bad_rows_go_to_reject_table_and_counts_add_up(tmp_path):
    write(tmp_path / "stations.csv",
          '"측정소 코드","측정소 이름","측정소 주소","표시 순서","공인코드"\n"101","종로구","서울 종로구","1","111123"\n',
          "cp949")
    write(tmp_path / "items.csv",
          '"측정항목 코드","측정항목 명(줄임 명칭)","통신기호","측정단위","화면 정렬 순서","사용여부","메인화면 표시",'
          '"소수점 자리 수","범례-파랑","범례-녹색","범례-노랑","범례-빨강"\n'
          '"1","SO2","SO2","ppm","9","Y","Y","4","0.02","0.05","0.15","1"\n', "cp949")
    write(tmp_path / "AIR_HOUR_2020.csv",
          "측정일시,측정소 코드,측정항목,평균값,측정기 상태,국가 기준초과 구분,지자체 기준초과 구분\n"
          "2020010100,101,1,0.004,0,0,0\n"
          "2020010100,101,1,0.005,0,0,0\n"      # 중복
          "2020010124,101,1,0.004,0,0,0\n"      # 24시
          "2020010101,101,1,,0,0,0\n"           # 값 없음
          "2020010102,101,1,0.003,0,0,0\n", "utf-8-sig")
    with zipfile.ZipFile(tmp_path / "air_monitor_2020.zip", "w") as zf:
        zf.writestr("air_monitor_202001.csv", (
            "측정일시,측정소 코드,측정항목 코드,평균값,측정기 상태,국가 기준초과 구분,지자체 기준초과 구분,저장일시\n"
            "2020-01-01 00:00:00,101,1,0.0040,0,0,0,2020-01-01 00:58:37\n"
            "2020-01-01 00:00:00,312,1,0.0040,0,0,0,2020-01-01 00:58:37\n"   # 범위 밖 측정소
            "2020-01-01 00:00:00,101,11,302.0,0,0,0,2020-01-01 00:58:37\n"   # 범위 밖 항목
            ).encode("cp949"))

    subprocess.run([sys.executable, str(ROOT / "src" / "migrate.py"), "--dsn", DSN, "--data", str(tmp_path)],
                   check=True)

    with psycopg.connect(DSN) as conn:
        log = dict((r[0], r[1:]) for r in conn.execute(
            "select source_file, rows_read, rows_loaded, rows_out_of_scope, rows_rejected from migration_file_log"))
        reasons = sorted(r[0] for r in conn.execute("select reason from migration_reject"))
        legacy_value = conn.execute("select avg_value from measurement where source_system = 'legacy' "
                                    "and measured_at = '2020-01-01 00:00'").fetchone()[0]

    assert log["AIR_HOUR_2020.csv"] == (5, 2, 0, 3)
    assert log["air_monitor_2020.zip:air_monitor_202001.csv"] == (3, 1, 2, 0)
    assert any("중복" in r for r in reasons)
    assert any("24시" in r for r in reasons)
    assert any("평균값 없음" in r for r in reasons)
    assert str(legacy_value) == "0.0040"   # 먼저 들어온 줄이 남고 뒤의 중복은 남김 표로 간다


def test_monthly_csv_with_quotes_and_crlf_header_is_loaded(tmp_path):
    """2026년 7월부터 신 시스템 월별 파일은 값마다 따옴표가 붙고 머리줄만 CRLF 로 끝난다."""
    write(tmp_path / "stations.csv",
          '"측정소 코드","측정소 이름","측정소 주소","표시 순서","공인코드"\n"101","종로구","서울 종로구","1","111123"\n',
          "cp949")
    write(tmp_path / "items.csv",
          '"측정항목 코드","측정항목 명(줄임 명칭)","통신기호","측정단위","화면 정렬 순서","사용여부","메인화면 표시",'
          '"소수점 자리 수","범례-파랑","범례-녹색","범례-노랑","범례-빨강"\n'
          '"9","PM2.5","PM25","ug","1","Y","Y","0","15","35","75","500"\n', "cp949")
    write(tmp_path / "air_monitor_202607.csv",
          '"측정일시","측정소 코드","측정항목 코드","평균값","측정기 상태","국가 기준초과 구분","지자체 기준초과 구분","저장일시"\r\n'
          '"2026-07-01 00:00:00","101","9","12.0000","0","0","0","2026-07-01 08:34:16"\n'
          '"2026-07-01 01:00:00","101","9","100000.0000","9","0","0","2026-07-01 08:34:16"\n', "cp949")

    subprocess.run([sys.executable, str(ROOT / "src" / "migrate.py"), "--dsn", DSN, "--data", str(tmp_path)],
                   check=True)

    with psycopg.connect(DSN) as conn:
        log = conn.execute("select rows_read, rows_loaded, rows_rejected from migration_file_log "
                           "where source_file = 'air_monitor_202607.csv'").fetchone()
        values = [float(v) for (v,) in conn.execute(
            "select avg_value from measurement where source_system = 'current' order by measured_at")]

    assert log == (2, 2, 0)
    assert values == [12.0, 100000.0]
