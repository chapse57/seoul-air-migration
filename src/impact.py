"""영향 계산: 자료를 어떻게 걸러 쓰느냐에 따라 보고서 숫자가 얼마나 달라지는가.

방법 A  원자료 그대로 평균
방법 B  -9999 만 빼고 평균 (흔히 하는 처리)
방법 C  측정기 상태 0(정상) 값만, 유효시간 기준 없이
방법 D  권장 규칙 (sql/valid_views.sql): 상태 0, 일평균 18시간 이상, 연평균 75% 이상

D 는 구 시스템과 신 시스템 둘 다 계산해서, 사후 정정 반영 여부의 영향도 본다.
대상: 연평균과 24시간 기준이 함께 있는 4개 항목 (SO2, NO2, PM10, PM2.5).

사용법: python src/impact.py --dsn postgresql://localhost/air --out docs
"""
import argparse
import csv
from pathlib import Path

import psycopg

# 항목코드: (이름, 단위, 연간 기준, 24시간 기준)  출처: 환경정책기본법 시행령 대기환경기준
STANDARDS = {
    1: ("SO2", "ppm", 0.02, 0.05),
    3: ("NO2", "ppm", 0.03, 0.06),
    8: ("PM10", "㎍/㎥", 50, 100),
    9: ("PM2.5", "㎍/㎥", 15, 35),
}

METHOD_ROWS = {
    "A": "true",
    "B": "avg_value <> -9999",
    "C": "instrument_status = 0 and avg_value >= 0",
}

STD_CTE = "std(item_code, annual_std, daily_std) as (values " + ", ".join(
    f"({k}, {v[2]}::numeric, {v[3]}::numeric)" for k, v in STANDARDS.items()) + ")"


def simple_method_sql(method, cond):
    return f"""
    select '{method}' as method, m.source_system, m.station_code, m.item_code, y.yr,
           y.annual_mean, coalesce(d.exceed_days, 0) as exceed_days, d.days as daily_days
    from (select source_system, station_code, item_code, extract(year from measured_at)::int yr,
                 avg(avg_value) annual_mean
          from measurement where {cond} and item_code in ({",".join(map(str, STANDARDS))})
          group by 1,2,3,4) y
    join (select distinct source_system, station_code, item_code from measurement) m
      using (source_system, station_code, item_code)
    left join (
          select source_system, station_code, item_code, extract(year from day)::int yr,
                 count(*) filter (where dm > s.daily_std) exceed_days, count(*) days
          from (select source_system, station_code, item_code, measured_at::date as day, avg(avg_value) as dm
                from measurement where {cond} group by 1,2,3,4) dd
          join std s using (item_code)
          group by 1,2,3,4) d using (source_system, station_code, item_code, yr)
    """


def build_sql():
    parts = [simple_method_sql(k, v) for k, v in METHOD_ROWS.items()]
    parts.append(f"""
    select 'D' as method, a.source_system, a.station_code, a.item_code, a.yr,
           case when a.is_valid then a.annual_mean end as annual_mean,
           coalesce(d.exceed_days, 0) as exceed_days, d.days as daily_days
    from valid_annual a
    left join (
          select source_system, station_code, item_code, extract(year from day)::int yr,
                 count(*) filter (where daily_mean > s.daily_std) exceed_days, count(*) days
          from valid_daily join std s using (item_code)
          group by 1,2,3,4) d using (source_system, station_code, item_code, yr)
    where a.item_code in ({",".join(map(str, STANDARDS))})
    """)
    return f"""
    with {STD_CTE},
    r as ({" union all ".join(parts)})
    select r.method, r.source_system, s.station_name, r.item_code, r.yr,
           r.annual_mean, r.exceed_days, r.daily_days, std.annual_std
    from r join ref_station s using (station_code) join std using (item_code)
    where r.method = 'D' or r.source_system = 'legacy'
    order by 2, 1, 3, 4, 5
    """


def verdict(mean, std):
    if mean is None:
        return "판정 불가"
    return "초과" if mean > std else "달성"


def fmt(item, v):
    if v is None:
        return "-"
    return f"{v:.1f}" if STANDARDS[item][1] != "ppm" else f"{v:.4f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--out", default="docs")
    args = ap.parse_args()
    out = Path(args.out)

    with psycopg.connect(args.dsn) as conn:
        conn.execute(Path(__file__).resolve().parent.parent.joinpath("sql/valid_views.sql").read_text())
        rows = conn.execute(build_sql()).fetchall()
        # 연평균을 판정할 수 없는 측정소-연도와 그 이유
        invalid_years = conn.execute("""
            select a.source_system, s.station_name, a.item_code, a.yr, a.valid_hours, a.year_hours
            from valid_annual a join ref_station s using (station_code)
            where not a.is_valid and a.item_code in (1,3,8,9) order by 1,2,3,4""").fetchall()
        long_gaps = conn.execute("""
            with t as (select source_system, station_code, item_code, measured_at,
                              measured_at - row_number() over (partition by source_system, station_code, item_code
                                                               order by measured_at) * interval '1 hour' g
                       from measurement where instrument_status <> 0 and source_system = 'current')
            select s.station_name, i.item_name, min(measured_at), max(measured_at), count(*) hrs
            from t join ref_station s using (station_code) join ref_item i using (item_code)
            group by 1, 2, g having count(*) >= 24 * 7 order by 5 desc""").fetchall()

    # 키: (system, method, station, item, yr)
    data = {(r[1], r[0], r[2], r[3], r[4]): r for r in rows}
    keys = sorted({(k[2], k[3], k[4]) for k in data})

    with open(out / "impact_by_station_year.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["측정소", "항목", "연도", "방법", "시스템", "연평균", "연간기준", "판정", "기준초과일수"])
        for r in rows:
            method, system, st, item, yr, mean, exceed, _, std = r
            w.writerow([st, STANDARDS[item][0], yr, method, system,
                        None if mean is None else round(float(mean), 4), std,
                        verdict(mean, std), exceed])

    def get(system, method, st, item, yr):
        return data.get((system, method, st, item, yr))

    # 방법별 요약 (구 시스템 기준, 권장 D 와 비교)
    summary = []
    for method in "ABC":
        neg = flips = undecidable_flips = 0
        max_dev = {}
        day_diff = 0
        worst_days = None
        for st, item, yr in keys:
            x, d = get("legacy", method, st, item, yr), get("legacy", "D", st, item, yr)
            if not x or not d:
                continue
            if x[5] is not None and x[5] < 0:
                neg += 1
            vx, vd = verdict(x[5], x[8]), verdict(d[5], d[8])
            if vd == "판정 불가" and vx != vd:
                undecidable_flips += 1
            elif vx != vd:
                flips += 1
            if x[5] is not None and d[5] is not None:
                dev = abs(float(x[5]) - float(d[5]))
                if dev > max_dev.get(item, (0,))[0]:
                    max_dev[item] = (dev, st, yr, float(x[5]), float(d[5]))
            day_diff += abs(x[6] - d[6])
            if worst_days is None or abs(x[6] - d[6]) > abs(worst_days[3] - worst_days[4]):
                worst_days = (st, STANDARDS[item][0], yr, x[6], d[6])
        summary.append((method, neg, flips, undecidable_flips, max_dev, day_diff, worst_days))

    # 구 시스템(D) vs 신 시스템(D): 사후 정정 반영 여부의 영향
    sys_diffs = []
    for st, item, yr in keys:
        l, c = get("legacy", "D", st, item, yr), get("current", "D", st, item, yr)
        if not l or not c:
            continue
        lm, cm = l[5], c[5]
        if lm != cm or l[6] != c[6]:
            sys_diffs.append((st, STANDARDS[item][0], yr, fmt(item, lm), fmt(item, cm),
                              verdict(lm, l[8]), verdict(cm, c[8]), l[6], c[6]))

    final_exceed = [(k, get("current", "D", *k)) for k in keys if get("current", "D", *k)]

    names = {"A": "원자료 그대로", "B": "-9999 만 빼고", "C": "정상 상태 값만 (유효시간 기준 없음)"}
    L = []
    L.append("# 영향 보고서: 걸러 쓰는 방법에 따라 보고서 숫자가 얼마나 달라지나\n")
    L.append("대상: 서울 25개 측정소, 2020~2022년, 연평균과 24시간 기준이 함께 있는 4개 항목(SO2, NO2, PM10, PM2.5). "
             f"측정소·항목·연도 조합 {len(keys)}개.\n")
    L.append("권장 방법(D): 측정기 상태 정상 값만 쓰고, 일평균은 유효 18시간 이상인 날만, 연평균은 그해 시간의 75% 이상 측정된 경우만 계산.\n")
    L.append("## 1. 방법별 비교 (구 시스템 자료, 권장 방법 D 와 비교)\n")
    L.append("| 방법 | 연평균이 음수로 나온 조합 | 기준 달성/초과 판정이 D 와 다른 조합 | D 에서는 판정 불가인데 판정을 낸 조합 | 기준 초과 일수 차이 합계 |")
    L.append("|---|---|---|---|---|")
    for method, neg, flips, und, _, day_diff, _ in summary:
        L.append(f"| {method}. {names[method]} | {neg} | {flips} | {und} | {day_diff}일 |")
    L.append("")
    L.append("24시간 기준 초과 일수가 D 와 가장 크게 다른 예:\n")
    L.append("| 방법 | 측정소 | 항목 | 연도 | 그 방법의 초과 일수 | D 초과 일수 |")
    L.append("|---|---|---|---|---|---|")
    for method, *_, w in summary:
        L.append(f"| {method} | {w[0]} | {w[1]} | {w[2]} | {w[3]}일 | {w[4]}일 |")
    L.append("")
    L.append("항목별로 D 와 가장 크게 벌어진 연평균:\n")
    L.append("| 방법 | 항목 | 측정소 | 연도 | 그 방법의 연평균 | D 연평균 |")
    L.append("|---|---|---|---|---|---|")
    for method, *_, max_dev, _, _ in summary:
        for item in sorted(max_dev):
            dev, st, yr, xv, dv = max_dev[item]
            L.append(f"| {method} | {STANDARDS[item][0]} | {st} | {yr} | {fmt(item, xv)} | {fmt(item, dv)} |")
    L.append("")
    L.append("## 2. 연평균을 판정하면 안 되는 경우 (유효 측정 75% 미만)\n")
    if invalid_years:
        L.append("| 시스템 | 측정소 | 항목 | 연도 | 유효 시간 | 그해 시간 |")
        L.append("|---|---|---|---|---|---|")
        for sysname, st, item, yr, vh, yh in invalid_years:
            L.append(f"| {sysname} | {st} | {STANDARDS[item][0]} | {yr} | {vh} | {yh} |")
    else:
        L.append("없음. 모든 측정소·항목·연도가 75% 이상 측정되어 연평균 판정이 가능합니다.")
    L.append("")
    L.append("측정이 1주일 넘게 연속으로 멈춘 구간 (신 시스템, 월보고·계절 분석에서 해당 기간은 대표성이 없음):\n")
    L.append("| 측정소 | 항목 | 시작 | 끝 | 시간 |")
    L.append("|---|---|---|---|---|")
    for st, it, a, b, h in long_gaps:
        L.append(f"| {st} | {it} | {a:%Y-%m-%d %H시} | {b:%Y-%m-%d %H시} | {h} |")
    L.append("")
    L.append("## 3. 구 시스템과 신 시스템 (같은 권장 방법 D 적용)\n")
    L.append("신 시스템에는 2023년 5~6월에 한 사후 정정이 들어 있고 구 시스템에는 없습니다. 그 차이가 보고 숫자에 미치는 영향:\n")
    if sys_diffs:
        L.append("| 측정소 | 항목 | 연도 | 구 연평균 | 신 연평균 | 구 판정 | 신 판정 | 구 초과일수 | 신 초과일수 |")
        L.append("|---|---|---|---|---|---|---|---|---|")
        for row in sys_diffs:
            L.append("| " + " | ".join(map(str, row)) + " |")
    else:
        L.append("차이 없음.")
    L.append("")
    L.append("## 4. 권장 방법으로 낸 결과 (신 시스템)\n")
    L.append("| 항목 | 연도 | 연평균 기준 초과 측정소 수 | 24시간 기준 초과 일수 합계 | 초과 일수 가장 많은 측정소 |")
    L.append("|---|---|---|---|---|")
    for item in STANDARDS:
        for yr in (2020, 2021, 2022):
            rs = [r for (st, it, y), r in final_exceed if it == item and y == yr]
            over = sum(1 for r in rs if verdict(r[5], r[8]) == "초과")
            days = sum(r[6] for r in rs)
            top = max(rs, key=lambda r: r[6])
            top_s = f"{top[2]} {top[6]}일" if top[6] else "-"
            L.append(f"| {STANDARDS[item][0]} | {yr} | {over} / {len(rs)} | {days}일 | {top_s} |")
    L.append("")
    L.append("서울 25개 측정소 연평균의 평균 (공식 통계와 맞춰 보기 위한 값, 신 시스템·방법 D):\n")
    L.append("| 항목 | 2020 | 2021 | 2022 |")
    L.append("|---|---|---|---|")
    for item in STANDARDS:
        vals = []
        for yr in (2020, 2021, 2022):
            ms = [float(r[5]) for (st, it, y), r in final_exceed if it == item and y == yr and r[5] is not None]
            vals.append(fmt(item, sum(ms) / len(ms)) if ms else "-")
        L.append(f"| {STANDARDS[item][0]} | " + " | ".join(vals) + " |")
    L.append("")
    L.append("측정소별 전체 숫자는 `impact_by_station_year.csv` 에 있습니다.\n")
    (out / "impact-report.md").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
