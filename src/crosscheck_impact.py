"""영향 계산 교차 확인: 구 시스템 원본 CSV 를 DuckDB 로 직접 읽어
권장 방법(D)의 연평균, 기준 초과 일수를 따로 계산하고 impact_by_station_year.csv 와 비교한다.
PostgreSQL 이관 결과와 SQL 뷰를 전혀 거치지 않는 독립 계산이다.

사용법: python src/crosscheck_impact.py --data data/raw --docs docs
"""
import argparse
import csv
from pathlib import Path

import duckdb

DAILY = {"1": 0.05, "3": 0.06, "8": 100, "9": 35}
NAMES = {"1": "SO2", "3": "NO2", "8": "PM10", "9": "PM2.5"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/raw")
    ap.add_argument("--docs", default="docs")
    args = ap.parse_args()
    data, docs = Path(args.data), Path(args.docs)

    con = duckdb.connect()
    files = sorted(str(p) for p in data.glob("AIR_HOUR_*.csv"))
    con.execute(f"create view raw as select * from read_csv({files!r}, header=true, all_varchar=true)")
    stations = {}
    with open(data / "stations.csv", encoding="cp949") as f:
        for row in csv.reader(f):
            if row and row[0].isdigit():
                stations[row[0]] = row[1]
    std_values = ", ".join(f"('{k}', {v})" for k, v in DAILY.items())
    rows = con.execute(f"""
        with std(item, daily_std) as (values {std_values}),
        h as (select "측정소 코드" st, "측정항목" item, substr("측정일시",1,8) d, substr("측정일시",1,4) yr,
                     cast("평균값" as double) v
              from raw
              where "측정기 상태" = '0' and cast("평균값" as double) >= 0 and "측정항목" in ('1','3','8','9')),
        dd as (select st, item, yr, d, avg(v) dm from h group by 1,2,3,4 having count(*) >= 18),
        y as (select st, item, yr, avg(v) am, count(*) n from h group by 1,2,3)
        select y.st, y.item, y.yr,
               case when y.n >= 0.75 * (case when y.yr = '2020' then 8784 else 8760 end) then y.am end,
               (select count(*) from dd join std s using (item)
                 where dd.st = y.st and dd.item = y.item and dd.yr = y.yr and dm > s.daily_std)
        from y order by 1, 2, 3""").fetchall()
    duck = {(stations[st], NAMES[item], int(yr)): (am, ex) for st, item, yr, am, ex in rows}

    pg = {}
    with open(docs / "impact_by_station_year.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["방법"] == "D" and r["시스템"] == "legacy":
                am = None if r["연평균"] == "" else float(r["연평균"])
                pg[(r["측정소"], r["항목"], int(r["연도"]))] = (am, int(r["기준초과일수"]))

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

    lines = ["# 영향 계산 교차 확인\n",
             "구 시스템 원본 CSV 를 DuckDB 로 직접 읽어 권장 방법(D)으로 다시 계산한 값과, "
             "PostgreSQL 이관 자료 위의 뷰로 계산한 값을 비교했습니다.\n",
             f"- 비교한 측정소·항목·연도 조합: {len(set(duck) | set(pg))}개",
             f"- 연평균(소수 넷째 자리까지)과 24시간 기준 초과 일수가 다른 조합: {len(mismatches)}개\n"]
    for k, d, p in mismatches[:20]:
        lines.append(f"  - {k}: DuckDB {d} / PostgreSQL {p}")
    (docs / "impact-crosscheck.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    raise SystemExit(1 if mismatches else 0)


if __name__ == "__main__":
    main()
