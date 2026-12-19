"""이관 결과 검증. 이관 코드(Python + PostgreSQL)와 다른 길(DuckDB가 원본 파일을 직접 읽음)로
다시 세어서 맞춰 보고, 같은 기간 구·신 시스템 값을 한 칸씩 대조해 보고서를 만든다.

사용법
    python src/verify.py --dsn "postgresql://..." --data data/raw --out docs
"""
from __future__ import annotations

import argparse
import csv
import io
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

import duckdb
import psycopg

STATIONS = range(101, 126)
ITEMS = (1, 3, 5, 6, 8, 9)
HOURS_2020_2022 = (366 + 365 + 365) * 24


def duck_source(data: Path, workdir: Path) -> duckdb.DuckDBPyConnection:
    """원본을 DuckDB로 직접 읽는다. 신 시스템 CP949 파일은 UTF-8 사본을 만들어 읽는다."""
    for z in sorted(data.glob("air_monitor_*.zip")):
        with zipfile.ZipFile(z) as zf:
            for info in zf.infolist():
                out = workdir / f"{z.name}__{Path(info.filename).name}"
                with zf.open(info) as src, open(out, "w", encoding="utf-8", newline="") as dst:
                    dst.write(io.TextIOWrapper(src, encoding="cp949", newline="").read())
    for m in sorted(data.glob("air_monitor_[0-9][0-9][0-9][0-9][0-9][0-9].csv")):
        # 2026-07 파일부터 값에 따옴표가 붙고 머리줄만 CRLF 로 끝난다. 줄바꿈만 LF 로 맞춰 읽는다.
        with open(m, encoding="cp949", newline="") as src, open(workdir / m.name, "w", encoding="utf-8", newline="") as dst:
            dst.write(src.read().replace("\r\n", "\n"))
    con = duckdb.connect()
    con.execute(f"""create table legacy as select filename f, "측정일시" t, "측정소 코드"::int st, "측정항목"::int it,
        "평균값" v from read_csv('{data}/AIR_HOUR_*.csv', header=true, all_varchar=true, filename=true)""")
    con.execute(f"""create table cur as select filename f, "측정일시" t, "측정소 코드"::int st, "측정항목 코드"::int it,
        "평균값" v from read_csv('{workdir}/*.csv', header=true, all_varchar=true, filename=true, delim=',', quote='"', escape='"')""")
    return con


def md_table(header: list[str], rows: list[tuple]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for r in rows:
        out.append("| " + " | ".join(f"{c:,}" if isinstance(c, int) else str(c) for c in r) + " |")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--data", type=Path, default=Path("data/raw"))
    ap.add_argument("--out", type=Path, default=Path("docs"))
    args = ap.parse_args()
    args.out.mkdir(exist_ok=True)

    checks: list[tuple[str, bool, str]] = []
    sections: list[str] = []

    with tempfile.TemporaryDirectory() as tmp, psycopg.connect(args.dsn) as pg:
        duck = duck_source(args.data.resolve(), Path(tmp))
        q = lambda sql: pg.execute(sql).fetchall()  # noqa: E731

        # 1. 파일별 줄 수: 이관 기록 vs DuckDB 직접 계산
        log = {r[0]: r for r in q("select source_file, rows_read, rows_loaded, rows_out_of_scope, rows_rejected, "
                                   "sha256, source_system from migration_file_log order by 1")}
        duck_rows = {Path(f).name: n for f, n in duck.execute("select f, count(*) from legacy group by 1").fetchall()}
        duck_rows.update({Path(f).name.replace("__", ":"): n
                          for f, n in duck.execute("select f, count(*) from cur group by 1").fetchall()})
        bad = [k for k, r in log.items() if duck_rows.get(k) != r[1] or r[1] != r[2] + r[3] + r[4]]
        checks.append(("파일별 줄 수 (읽은 줄 = 넣은 줄 + 범위 밖 + 남긴 줄, DuckDB 재계산과 일치)", not bad,
                       f"{len(log)}개 파일" + (f", 불일치 {bad}" if bad else "")))
        sections.append("## 1. 파일별 줄 수\n\n" + md_table(
            ["파일", "읽은 줄", "넣은 줄", "범위 밖", "남긴 줄", "DuckDB 재계산", "SHA-256 앞 12자"],
            [(k, r[1], r[2], r[3], r[4], duck_rows.get(k, "없음"), r[5][:12]) for k, r in log.items()]))

        # 2. 항목별 건수와 값 합계: PostgreSQL vs DuckDB
        pg_sum = {(s, i): (n, str(v)) for s, i, n, v in q(
            "select source_system, item_code, count(*), sum(avg_value) from measurement group by 1, 2")}
        dk_sum = {}
        for name, table in (("legacy", "legacy"), ("current", "cur")):
            for i, n, v in duck.execute(f"""select it, count(*), sum(v::decimal(18,4)) from {table}
                    where st between 101 and 125 and it in {ITEMS} group by 1""").fetchall():
                dk_sum[(name, i)] = (n, str(v))
        rows, ok = [], True
        for key in sorted(dk_sum):
            p, d = pg_sum.get(key), dk_sum[key]
            same = p is not None and p[0] == d[0] and float(p[1]) == float(d[1])
            ok &= same
            rows.append((key[0], key[1], p[0] if p else "없음", d[0], p[1] if p else "없음", d[1],
                         "일치" if same else "불일치"))
        checks.append(("항목별 건수와 값 합계 (PostgreSQL = DuckDB)", ok, f"{len(rows)}개 묶음"))
        sections.append("## 2. 항목별 건수와 값 합계\n\n원본 파일을 DuckDB로 직접 읽은 값과 이관된 DB 값을 비교했습니다.\n\n"
                        + md_table(["시스템", "항목 코드", "DB 건수", "원본 건수", "DB 합계", "원본 합계", "결과"], rows))

        # 3. 빠진 칸: 25개 측정소 x 6개 항목 x 시간. 겹치는 기간(2020~2022)은 두 시스템을, 그 뒤는 신 시스템만 본다.
        expected = len(STATIONS) * len(ITEMS) * HOURS_2020_2022
        counts = dict(q("""select source_system, count(*) from measurement
                           where measured_at < '2023-01-01' group by 1"""))
        last = q("select max(measured_at) from measurement where source_system = 'current'")[0][0]
        missing = q("""
            with g as (select h, s, i from generate_series(timestamp '2020-01-01', timestamp '2022-12-31 23:00',
                         interval '1 hour') h, generate_series(101, 125) s, unnest(array[1,3,5,6,8,9]) i)
            select src, h, s, count(*) from (values ('legacy'), ('current')) v(src) cross join g
            where not exists (select 1 from measurement m where m.source_system = v.src and m.measured_at = g.h
                              and m.station_code = g.s and m.item_code = g.i)
            group by 1, 2, 3 order by 1, 2, 3""")
        recent_hours = q(f"select (extract(epoch from timestamp '{last}' - timestamp '2023-01-01') / 3600)::int + 1")[0][0]
        recent_expected = len(STATIONS) * len(ITEMS) * recent_hours
        recent_count = q("""select count(*) from measurement
                            where source_system = 'current' and measured_at >= '2023-01-01'""")[0][0]
        sections.append(
            "## 3. 빠진 시간\n\n"
            f"두 시스템이 겹치는 2020~2022년의 기대 칸 수는 측정소 25곳 x 항목 6개 x {HOURS_2020_2022:,}시간 = **{expected:,}칸**입니다.\n\n"
            + md_table(["시스템", "들어간 칸", "빠진 칸"],
                       [(s, counts.get(s, 0), expected - counts.get(s, 0)) for s in ("legacy", "current")])
            + "\n\n빠진 자리 (두 시스템에서 같은 자리가 빠졌으면 원본 자체가 없는 시간입니다)\n\n"
            + md_table(["시스템", "측정일시", "측정소", "빠진 항목 수"], missing)
            + f"\n\n구 시스템 공개 자료는 2022년에서 끝납니다. 신 시스템만 있는 2023-01-01 ~ {last:%Y-%m-%d %H시}는 "
              f"기대 칸 {recent_expected:,}칸 중 **{recent_count:,}칸**이 들어갔습니다 (빠진 칸 {recent_expected - recent_count:,}).")
        same_gap = {(h, s) for src, h, s, _ in missing if src == "legacy"} == \
                   {(h, s) for src, h, s, _ in missing if src == "current"}
        checks.append(("빠진 시간이 두 시스템에서 같은 자리인지 (2020~2022)", same_gap,
                       f"빠진 칸 구 {expected - counts.get('legacy', 0)}, 신 {expected - counts.get('current', 0)}"))
        checks.append((f"신 시스템 2023-01 ~ {last:%Y-%m} 빠진 칸 없음", recent_count == recent_expected,
                       f"{recent_count:,} / {recent_expected:,}칸"))

        # 4. 구 시스템 vs 신 시스템 값 대조
        recon = q("""
            select count(*) total,
                   count(*) filter (where c.avg_value is null) only_legacy,
                   count(*) filter (where l.avg_value = c.avg_value) same_value,
                   count(*) filter (where l.avg_value <> c.avg_value) diff_value,
                   count(*) filter (where l.instrument_status <> c.instrument_status) diff_status
            from measurement l left join measurement c
              on c.source_system = 'current' and (c.measured_at, c.station_code, c.item_code)
                 = (l.measured_at, l.station_code, l.item_code)
            where l.source_system = 'legacy'""")[0]
        only_current = q("""select count(*) from measurement c where c.source_system = 'current'
              and c.measured_at < '2023-01-01' and not exists (
            select 1 from measurement l where l.source_system = 'legacy'
              and (l.measured_at, l.station_code, l.item_code) = (c.measured_at, c.station_code, c.item_code))""")[0][0]
        by_place = q("""
            select l.station_code, s.station_name, to_char(l.measured_at, 'YYYY-MM') ym, count(*)
            from measurement l join measurement c on c.source_system = 'current'
              and (c.measured_at, c.station_code, c.item_code) = (l.measured_at, l.station_code, l.item_code)
            join ref_station s on s.station_code = l.station_code
            where l.source_system = 'legacy' and l.avg_value <> c.avg_value
            group by 1, 2, 3 order by 4 desc""")
        status_pairs = q("""
            select l.instrument_status, c.instrument_status, count(*),
                   count(*) filter (where l.avg_value <> c.avg_value)
            from measurement l join measurement c on c.source_system = 'current'
              and (c.measured_at, c.station_code, c.item_code) = (l.measured_at, l.station_code, l.item_code)
            where l.source_system = 'legacy' and l.instrument_status <> c.instrument_status
            group by 1, 2 order by 3 desc""")
        diffs = q("""
            select l.measured_at, l.station_code, i.item_name, l.avg_value, c.avg_value,
                   l.instrument_status, c.instrument_status, l.source_file, l.source_line, c.source_file, c.source_line
            from measurement l join measurement c on c.source_system = 'current'
              and (c.measured_at, c.station_code, c.item_code) = (l.measured_at, l.station_code, l.item_code)
            join ref_item i on i.item_code = l.item_code
            where l.source_system = 'legacy' and l.avg_value <> c.avg_value order by 1, 2, 3""")
        with open(args.out / "legacy_vs_current_diffs.csv", "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["측정일시", "측정소", "항목", "구 시스템 값", "신 시스템 값", "구 상태", "신 상태",
                        "구 파일", "구 줄", "신 파일", "신 줄"])
            w.writerows(diffs)
        total, only_legacy, same_value, diff_value, diff_status = recon
        rate = same_value / total * 100
        checks.append(("구·신 시스템 키가 서로 빠짐없이 짝지어지는지 (2020~2022)", only_legacy == 0 and only_current == 0,
                       f"구에만 {only_legacy}, 신에만 {only_current}"))
        sections.append(
            "## 4. 구 시스템과 신 시스템 값 대조\n\n"
            "같은 측정일시, 측정소, 항목끼리 짝지어 값을 비교했습니다. 구 시스템은 소수 3자리, 신 시스템은 4자리라 "
            "숫자로 비교했습니다 (0.004 = 0.0040).\n\n"
            + md_table(["구분", "칸 수"], [
                ("짝지은 칸", total), ("값 같음", same_value), ("값 다름", diff_value),
                ("측정기 상태 다름", diff_status), ("구 시스템에만 있음", only_legacy), ("신 시스템에만 있음", only_current)])
            + f"\n\n값 일치율 **{rate:.3f}%**. 다른 칸 {diff_value:,}개는 전부 "
            "`docs/legacy_vs_current_diffs.csv`에 원본 파일 이름과 줄 번호까지 남겼습니다.\n\n"
            "### 값이 다른 곳\n\n" + md_table(["측정소 코드", "측정소", "연월", "다른 칸"], by_place)
            + "\n\n### 측정기 상태가 다른 곳\n\n"
            + md_table(["구 상태", "신 상태", "칸 수", "그중 값도 다름"], status_pairs)
            + "\n\n측정기 상태: 0 정상, 1 교정, 2 비정상, 4 전원단절, 8 보수중, 9 자료이상")

        # 5. 범위 밖 자료와 측정소 코드표 대조
        oos = q("select source_system, sum(rows_out_of_scope) from migration_file_log group by 1")
        dk_oos = duck.execute(f"""select count(*) filter (where st not between 101 and 125),
                 count(*) filter (where st between 101 and 125 and it not in {ITEMS}), count(distinct st),
                 count(distinct it) from cur""").fetchone()
        with open(args.data / "stations.csv", encoding="cp949") as a, \
             open(args.data / "legacy_stations.csv", encoding="cp949") as b:
            cur_st = {r["측정소 코드"]: r["측정소 이름"] for r in csv.DictReader(a)}
            old_st = {r["측정소 코드"]: r["측정소 이름"] for r in csv.DictReader(b)}
        st_same = cur_st == old_st
        checks.append(("구·신 측정소 코드표가 같은지 (코드와 이름 25곳)", st_same, f"{len(cur_st)}곳"))
        sections.append(
            "## 5. 이관 범위와 코드표\n\n"
            "공개된 신 시스템 코드표에는 측정소 25곳과 항목 6개만 있습니다. 신 시스템 원본에는 "
            f"측정소 {dk_oos[2]}곳, 항목 {dk_oos[3]}종이 들어 있어서, 코드표에 없는 자료는 **잘못된 자료가 아니라 이관 범위 밖**으로 "
            "따로 세었습니다.\n\n"
            + md_table(["구분", "줄 수"], [
                ("범위 밖으로 센 줄 (이관 기록)", int(dict(oos).get("current", 0))),
                ("코드표에 없는 측정소의 줄 (DuckDB)", dk_oos[0]),
                ("코드표에 없는 항목의 줄 (DuckDB, 25곳 안)", dk_oos[1])])
            + f"\n\n구 시스템 측정소 코드표와 신 시스템 측정소 코드표는 코드와 이름이 {'모두 같습니다' if st_same else '다릅니다'}.")

        negative = q("""select source_system, instrument_status, count(*), min(avg_value), max(avg_value)
            from measurement where avg_value < 0 group by 1, 2 order by 1, 2""")
        sections.append(
            "## 6. 음수 값 (결측 표시로 보이는 값)\n\n"
            "농도는 음수가 될 수 없는데 두 시스템 모두 -9.999, -9999 같은 값이 있습니다. "
            + ("모두" if all(r[1] != 0 for r in negative) else "대부분") + " 측정기 상태가 "
            "정상(0)이 아닐 때 들어 있어서 결측을 숫자로 표시한 것으로 보입니다. **이관에서는 값을 바꾸지 않고 그대로 옮겼습니다.** "
            "평균을 낼 때 이 값을 빼야 해서, 2번 표의 합계가 음수로 나옵니다. 결측을 NULL로 바꿀지는 발주처와 정할 일입니다.\n\n"
            + md_table(["시스템", "측정기 상태", "칸 수", "가장 작은 값", "가장 큰 값"], negative))

        rejects = q("select source_system, reason, count(*) from migration_reject group by 1, 2 order by 3 desc")
        sections.append("## 7. 옮기지 못하고 남긴 줄\n\n"
                        + (md_table(["시스템", "이유", "줄 수"], rejects) if rejects else
                           "없습니다. 형식이 틀린 줄이 들어오면 `migration_reject` 표에 이유와 원문이 남습니다. "
                           "규칙은 `tests/test_rules.py`에서 시험합니다."))

    head = ["# 이관 검증 보고서", "",
            f"만든 시각: {datetime.now():%Y-%m-%d %H:%M}  ",
            "대상: 서울시 대기오염 1시간 평균 자료, 측정소 25곳, 항목 6종 (SO2, NO2, CO, O3, PM10, PM2.5). "
            "구·신 시스템 대조는 두 자료가 겹치는 2020~2022년, 신 시스템은 2026년 최신 월까지", "",
            "## 요약", "", md_table(["검사", "결과", "내용"],
                                    [(n, "통과" if ok else "확인 필요", d) for n, ok, d in checks]), ""]
    (args.out / "verification-report.md").write_text("\n".join(head) + "\n\n" + "\n\n".join(sections) + "\n",
                                                      encoding="utf-8")
    for n, ok, d in checks:
        print(("통과 " if ok else "확인 필요 ") + n + " - " + d)


if __name__ == "__main__":
    main()
