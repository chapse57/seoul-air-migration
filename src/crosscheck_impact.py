"""영향 계산 교차 확인: 원본 파일을 DuckDB 로 직접 읽어 권장 방법(D)의 연평균, 기준 초과 일수를
따로 계산하고 impact_by_station_year.csv 와 비교한다. PostgreSQL 이관 결과와 SQL 뷰를 거치지 않는 독립 계산이다.

- 구 시스템: AIR_HOUR_*.csv
- 신 시스템: air_monitor_YYYY.zip 안의 월별 CSV, air_monitor_YYYYMM.csv (모두 CP949)

사용법: python src/crosscheck_impact.py --data data/raw --docs docs
"""
import argparse
import csv
import io
import tempfile
import zipfile
from pathlib import Path

import duckdb

DAILY = {"1": 0.05, "3": 0.06, "8": 100, "9": 35}
NAMES = {"1": "SO2", "3": "NO2", "8": "PM10", "9": "PM2.5"}


def current_to_utf8(data: Path, workdir: Path) -> None:
    for z in sorted(data.glob("air_monitor_*.zip")):
        with zipfile.ZipFile(z) as zf:
            for info in zf.infolist():
                with zf.open(info) as src:
                    text = io.TextIOWrapper(src, encoding="cp949", newline="").read()
                (workdir / f"{z.stem}__{Path(info.filename).name}").write_text(text.replace("\r\n", "\n"), encoding="utf-8")
    for m in sorted(data.glob("air_monitor_[0-9][0-9][0-9][0-9][0-9][0-9].csv")):
        text = m.read_text(encoding="cp949")
        (workdir / m.name).write_text(text.replace("\r\n", "\n"), encoding="utf-8")


def compute(con, source_sql, time_col, item_col):
    """원본 테이블에서 권장 방법 D 를 계산한다. 반환: {(측정소코드, 항목코드, 연도): (연평균|None, 초과일수)}"""
    std_values = ", ".join(f"('{k}', {v})" for k, v in DAILY.items())
    rows = con.execute(f"""
        with std(item, daily_std) as (values {std_values}),
        src as ({source_sql}),
        h as (select "측정소 코드" st, {item_col} item, {time_col} ts, cast("평균값" as double) v
              from src
              where "측정기 상태" = '0' and cast("평균값" as double) >= 0 and {item_col} in ('1','3','8','9')
                and cast("측정소 코드" as int) between 101 and 125),
        last as (select year(max({time_col})) yr, max({time_col}) last_ts from src group by year({time_col})),
        dd as (select st, item, cast(ts as date) d, avg(v) dm from h group by 1, 2, 3 having count(*) >= 18),
        y as (select st, item, year(ts) yr, avg(v) am, count(*) n from h group by 1, 2, 3)
        select y.st, y.item, y.yr,
               case when l.last_ts >= make_timestamp(y.yr, 12, 31, 23, 0, 0)
                         and y.n >= 0.75 * (case when y.yr % 4 = 0 then 8784 else 8760 end) then y.am end,
               (select count(*) from dd join std s using (item)
                 where dd.st = y.st and dd.item = y.item and year(dd.d) = y.yr and dm > s.daily_std)
        from y join last l using (yr) order by 1, 2, 3""").fetchall()
    return {(st, item, yr): (am, ex) for st, item, yr, am, ex in rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/raw")
    ap.add_argument("--docs", default="docs")
    args = ap.parse_args()
    data, docs = Path(args.data).resolve(), Path(args.docs)

    stations = {}
    with open(data / "stations.csv", encoding="cp949") as f:
        for row in csv.reader(f):
            if row and row[0].isdigit():
                stations[row[0]] = row[1]

    con = duckdb.connect()
    duck = {}
    legacy_files = sorted(str(p) for p in data.glob("AIR_HOUR_*.csv"))
    legacy_sql = (f"select * from read_csv({legacy_files!r}, header=true, all_varchar=true)")
    legacy = compute(con, f"select *, strptime(\"측정일시\", '%Y%m%d%H') ts0 from ({legacy_sql})",
                     "ts0", "\"측정항목\"")
    for (st, item, yr), v in legacy.items():
        duck[("legacy", stations[st], NAMES[item], yr)] = v

    with tempfile.TemporaryDirectory() as tmp:
        current_to_utf8(data, Path(tmp))
        cur_sql = (f"select * from read_csv('{tmp}/*.csv', header=true, all_varchar=true, "
                   "delim=',', quote='\"', escape='\"')")
        current = compute(con, f"select *, strptime(\"측정일시\", '%Y-%m-%d %H:%M:%S') ts0 from ({cur_sql})",
                          "ts0", "\"측정항목 코드\"")
    for (st, item, yr), v in current.items():
        duck[("current", stations[st], NAMES[item], yr)] = v

    pg = {}
    with open(docs / "impact_by_station_year.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["방법"] == "D":
                am = None if r["연평균"] == "" else float(r["연평균"])
                pg[(r["시스템"], r["측정소"], r["항목"], int(r["연도"]))] = (am, int(r["기준초과일수"]))

    mismatches = []
    for k in sorted(set(duck) | set(pg)):
        d, p = duck.get(k), pg.get(k)
        if d is None or p is None:
            mismatches.append((k, d, p))
            continue
        same_mean = (d[0] is None and p[0] is None) or (
            d[0] is not None and p[0] is not None and abs(d[0] - p[0]) < 1e-4)
        if not same_mean or d[1] != p[1]:
            mismatches.append((k, d, p))

    keys = set(duck) | set(pg)
    by_sys = {s: sorted({k[3] for k in keys if k[0] == s}) for s in ("legacy", "current")}
    lines = ["# 영향 계산 교차 확인\n",
             "원본 파일을 DuckDB 로 직접 읽어 권장 방법(D)으로 다시 계산한 값과, "
             "PostgreSQL 이관 자료 위의 뷰로 계산한 값을 비교했습니다.\n",
             f"- 구 시스템 {by_sys['legacy'][0]}~{by_sys['legacy'][-1]}년, "
             f"신 시스템 {by_sys['current'][0]}~{by_sys['current'][-1]}년(마지막 해는 받은 달까지)",
             f"- 비교한 시스템·측정소·항목·연도 조합: {len(keys)}개",
             f"- 연평균(소수 넷째 자리까지)과 24시간 기준 초과 일수가 다른 조합: {len(mismatches)}개\n"]
    for k, d, p in mismatches[:20]:
        lines.append(f"  - {k}: DuckDB {d} / PostgreSQL {p}")
    (docs / "impact-crosscheck.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    raise SystemExit(1 if mismatches else 0)


if __name__ == "__main__":
    main()
