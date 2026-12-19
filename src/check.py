"""월별 점검표: 한 달 자료를 보고서에 쓰기 전에 돌리는 점검.

측정소·항목마다 유효 측정 비율, 일평균을 낼 수 없는 날, 정상이 아닌 칸의 종류를 세고,
월평균을 판정하면 안 되는 곳(유효 75% 미만)을 표시한다. 매달 새 자료를 받을 때 다시 돌리면 된다.

사용법: python src/check.py --dsn postgresql://localhost/air --month 2022-08 [--system current] --out docs
"""
import argparse
from pathlib import Path

import psycopg

STATUS_NAMES = {1: "교정", 2: "비정상", 4: "전원단절", 8: "보수중", 9: "자료이상"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--month", required=True, help="YYYY-MM")
    ap.add_argument("--system", default="current", choices=["legacy", "current"])
    ap.add_argument("--out", default="docs")
    args = ap.parse_args()
    start = f"{args.month}-01"

    with psycopg.connect(args.dsn) as conn:
        rows = conn.execute("""
            with bounds as (select %s::timestamp a, (%s::timestamp + interval '1 month') b),
            hours as (select extract(epoch from b - a) / 3600 as n from bounds),
            m as (select * from measurement, bounds
                  where source_system = %s and measured_at >= a and measured_at < b),
            days as (select station_code, item_code, measured_at::date d,
                            count(*) filter (where instrument_status = 0 and avg_value >= 0) ok
                     from m group by 1, 2, 3)
            select s.station_name, i.item_name,
                   count(*) filter (where instrument_status = 0 and avg_value >= 0) ok_hours,
                   (select n from hours)::int month_hours,
                   (select n from hours)::int - count(*) missing_rows,
                   count(*) filter (where instrument_status = 1),
                   count(*) filter (where instrument_status = 2),
                   count(*) filter (where instrument_status = 4),
                   count(*) filter (where instrument_status = 8),
                   count(*) filter (where instrument_status = 9),
                   (select count(*) from days dd where dd.station_code = m.station_code
                      and dd.item_code = m.item_code and dd.ok < 18)
                     + ((select n from hours)::int / 24
                        - (select count(*) from days dd where dd.station_code = m.station_code and dd.item_code = m.item_code)) bad_days
            from m join ref_station s using (station_code) join ref_item i using (item_code)
            group by s.station_name, i.item_name, i.item_code, m.station_code, m.item_code
            order by s.station_name, i.item_code""", (start, start, args.system)).fetchall()

    if not rows:
        raise SystemExit(f"{args.month} 자료가 없습니다.")
    flagged = [r for r in rows if r[2] < 0.75 * r[3]]
    with_bad_days = [r for r in rows if r[10] > 0]
    L = [f"# 월별 점검표: {args.month} ({'신' if args.system == 'current' else '구'} 시스템)\n",
         f"- 측정소·항목 {len(rows)}개를 점검했습니다.",
         f"- 월평균을 판정하면 안 되는 곳(유효 측정 75% 미만): **{len(flagged)}개**",
         f"- 일평균을 낼 수 없는 날(유효 18시간 미만)이 있는 곳: **{len(with_bad_days)}개**\n",
         "## 월평균 판정 불가\n"]
    if flagged:
        L.append("| 측정소 | 항목 | 유효 시간 | 그달 시간 | 유효 비율 |")
        L.append("|---|---|---|---|---|")
        for r in flagged:
            L.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[2] / r[3]:.1%} |")
    else:
        L.append("없음.")
    L.append("\n## 측정소·항목별 상세 (정상이 아닌 칸이 있는 곳만)\n")
    L.append("| 측정소 | 항목 | 유효 비율 | 칸 없음 | " + " | ".join(STATUS_NAMES.values()) + " | 일평균 불가 일수 |")
    L.append("|---|---|---|---|" + "---|" * len(STATUS_NAMES) + "---|")
    for r in rows:
        if r[2] == r[3]:
            continue
        L.append(f"| {r[0]} | {r[1]} | {r[2] / r[3]:.1%} | {r[4]} | " + " | ".join(str(x) for x in r[5:10]) + f" | {r[10]} |")
    out = Path(args.out) / f"check-{args.month}.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:5]))
    print(f"-> {out}")


if __name__ == "__main__":
    main()
