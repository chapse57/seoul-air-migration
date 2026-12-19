"""원인 판명: 이상한 값을 종류별로 나누고, 각각 왜 생겼는지 근거를 데이터에서 찾는다.

사용법: python src/causes.py --dsn postgresql://localhost/air --out docs
"""
import argparse
from pathlib import Path

import psycopg

STATUS_NAMES = {0: "정상", 1: "교정", 2: "비정상", 4: "전원단절", 8: "보수중", 9: "자료이상"}
# 여의도 한강공원 서울세계불꽃축제 날짜 (서울시·한강공원 공지로 확인)
FIREWORKS = ("2023-10-07", "2025-09-27", "2026-09-05")


def q(conn, sql):
    return conn.execute(sql).fetchall()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--out", default="docs")
    args = ap.parse_args()

    with psycopg.connect(args.dsn) as conn:
        by_status = q(conn, """
            select instrument_status, count(*), count(*) filter (where avg_value < 0), max(avg_value)
            from measurement where source_system = 'current' group by 1 order by 1""")
        neg_kinds = q(conn, """
            select avg_value, count(*), count(*) filter (where instrument_status = 0)
            from measurement where source_system = 'current' and avg_value < 0
            group by 1 order by 2 desc""")
        calib_hours = q(conn, """
            select extract(hour from measured_at)::int, count(*) from measurement
            where source_system = 'current' and instrument_status = 1 group by 1 order by 1""")
        calib_high = q(conn, """
            select avg_value, count(*) from measurement
            where source_system = 'current' and instrument_status <> 0 and avg_value >= 500
            group by 1 order by 2 desc limit 5""")
        long_repairs = q(conn, """
            with t as (select station_code, item_code, measured_at,
                              measured_at - row_number() over (partition by station_code, item_code
                                                               order by measured_at) * interval '1 hour' g
                       from measurement where source_system = 'current' and instrument_status = 8),
            runs as (select station_code, item_code, min(measured_at) a, max(measured_at) b, count(*) n
                     from t group by 1, 2, g having count(*) >= 24 * 14)
            select s.station_name, string_agg(i.item_name, ', ' order by i.item_code), a, b, n
            from runs join ref_station s using (station_code) join ref_item i using (item_code)
            group by s.station_name, a, b, n order by 5 desc""")
        missing = q(conn, """
            with grid as (select s.station_code, i.item_code, t measured_at
                          from ref_station s cross join ref_item i
                          cross join generate_series('2020-01-01'::timestamp, '2022-12-31 23:00', '1 hour') t)
            select st.station_name, min(g.measured_at), max(g.measured_at), count(*),
                   count(*) filter (where exists (select 1 from measurement c where c.source_system = 'current'
                         and c.station_code = g.station_code and c.item_code = g.item_code and c.measured_at = g.measured_at))
            from grid g join ref_station st using (station_code)
            where not exists (select 1 from measurement l where l.source_system = 'legacy'
                              and l.station_code = g.station_code and l.item_code = g.item_code and l.measured_at = g.measured_at)
            group by 1""")
        diffs = q(conn, f"""
            select s.station_name, to_char(l.measured_at, 'YYYY-MM'),
                   count(*) filter (where l.avg_value <> c.avg_value),
                   count(*) filter (where l.instrument_status <> c.instrument_status),
                   string_agg(distinct to_char(c.saved_at, 'YYYY-MM-DD'), ', ')
            from measurement l
            join measurement c on c.source_system = 'current' and c.measured_at = l.measured_at
                 and c.station_code = l.station_code and c.item_code = l.item_code
            join ref_station s on s.station_code = l.station_code
            where l.source_system = 'legacy' and (l.avg_value <> c.avg_value or l.instrument_status <> c.instrument_status)
            group by 1, 2 order by 1, 2""")
        late = q(conn, """
            select extract(year from c.measured_at)::int, count(*),
                   count(*) filter (where l.avg_value = c.avg_value and l.instrument_status = c.instrument_status)
            from measurement c
            join measurement l on l.source_system = 'legacy' and l.measured_at = c.measured_at
                 and l.station_code = c.station_code and l.item_code = c.item_code
            where c.source_system = 'current' and c.saved_at > c.measured_at + interval '30 day'
            group by 1 order by 1""")
        big_marker = q(conn, """
            select extract(year from measured_at)::int, count(*), min(measured_at),
                   count(*) filter (where instrument_status = 0)
            from measurement where source_system = 'current' and avg_value >= 99999 group by 1 order by 1""")
        last = q(conn, "select max(measured_at) from measurement where source_system = 'current'")[0][0]
        fw = ",".join(f"'{d}'" for d in FIREWORKS)
        spike_rows = q(conn, f"""
            with v as (select measured_at, station_code, item_code, avg_value from measurement
                       where source_system = 'current' and instrument_status = 0 and item_code in (8, 9)),
            med as (select measured_at, item_code, percentile_cont(0.5) within group (order by avg_value) md, count(*) k
                    from v group by 1, 2)
            select s.station_name, i.item_name, v.measured_at, v.avg_value, md,
                   v.measured_at::date in ({fw}) and extract(hour from v.measured_at) between 19 and 23
            from v join med using (measured_at, item_code) join ref_item i using (item_code)
                 join ref_station s using (station_code)
            where k >= 15 and md > 0 and v.avg_value >= 10 * md order by v.avg_value desc""")
    total_bad = sum(n for st, n, *_ in by_status if st != 0)
    neg_total = sum(n for _, n, _ in neg_kinds)
    neg_ok = sum(z for *_, z in neg_kinds)
    day_calib = sum(n for h, n in calib_hours if 9 <= h <= 17)
    calib_total = sum(n for _, n in calib_hours)
    L = ["# 원인 판명: 이상한 값은 왜 생겼나\n",
         f"신 시스템 자료(2020년 1월 ~ {last:%Y년 %m월}, 25개 측정소, 6개 항목)를 기준으로, 보고서에 그대로 쓰면 안 되는 값을 종류별로 나누고 "
         "각각의 원인을 데이터 안에서 찾은 근거와 함께 적었습니다.\n",
         "## 요약\n",
         "| 번호 | 종류 | 규모 | 원인 | 근거 | 판단 |",
         "|---|---|---|---|---|---|"]
    st = {s: (n, ng, mx) for s, n, ng, mx in by_status}
    L.append(f"| 1 | 측정기 교정 중 값 | {st[1][0]:,}칸 | 정기 장비 점검(교정) 시간의 값 | "
             f"{day_calib / calib_total:.0%}가 9~17시에 몰림, 점검 때 나오는 큰 값(985, 1985 등)이 섞임 | 버림 |")
    L.append(f"| 2 | 장기 보수 | {st[8][0]:,}칸 | 장비 고장·수리 | 2주 넘게 이어진 구간이 있음(아래 표) | 버림, 해당 기간 월보고는 대표성 없음 표시 |")
    L.append(f"| 3 | 전원 단절·비정상·자료 이상 | {st[4][0] + st[2][0] + st[9][0]:,}칸 | 정전, 장비 이상, 전송 오류 | "
             f"자료 이상 값 최대 {float(st[9][2]):,.1f} | 버림 |")
    L.append(f"| 4 | 음수 값 | {neg_total:,}칸 (위 1~3에 포함) | 결측 표시(-9999, -9.999, -1000 등)와 장비 이상 때의 음수 측정값 | "
             f"서로 다른 값이 {len(neg_kinds)}가지, 상태가 정상인 칸은 {neg_ok}개 | "
             "값으로 거르지 말고 상태로 거름 |")
    bm_total = sum(r[1] for r in big_marker)
    if big_marker:
        L.append(f"| 4-1 | 큰 양수 표시 100000 | {bm_total:,}칸 (위 1~3에 포함) | {big_marker[0][2]:%Y년 %m월}부터 새로 쓰이기 시작한 결측 표시 | "
                 f"상태가 정상인 칸은 {sum(r[3] for r in big_marker)}개, 음수가 아니라서 음수만 거르는 방식에도 남음 | 상태로 거름 |")
    L.append(f"| 5 | 원천 결측 | {sum(r[3] for r in missing)}칸 | 측정·전송 자체가 안 됨 | "
             f"구·신 시스템 모두 없음 | 채우지 않고 결측으로 둠 |")
    L.append(f"| 6 | 구 시스템에 사후 정정 미반영 (2020~2022 대조) | {len({(r[0], r[1]) for r in diffs})}개 측정소·월 | "
             "신 시스템에서 2023년 5~6월에 한 정정이 구 시스템 사본에 안 들어감 | 다른 칸 전부가 같은 날 신 시스템에 다시 저장됨 | 신 시스템 자료 사용 |")
    fw_hits = [r for r in spike_rows if r[5]]
    big_spikes = [r for r in spike_rows if float(r[3]) >= 100]
    L.append(f"| 7 | 정상 상태인데 다른 측정소보다 크게 튀는 값 | {len(spike_rows)}건 | 실제 사건: 100㎍/㎥ 넘는 {len(big_spikes)}건 중 "
             f"{sum(1 for r in big_spikes if r[5])}건이 여의도 불꽃축제 밤(영등포·양천·마포 측정소) | "
             "같은 시각 다른 측정소 중앙값의 10배 이상, 축제 날짜·시간과 일치 | 오류가 아니므로 지우지 않음 |")
    L.append("")

    L.append("## 1. 측정기 상태별 규모\n")
    L.append("| 상태 | 칸 수 | 그중 음수 | 최댓값 |")
    L.append("|---|---|---|---|")
    for s, n, ng, mx in by_status:
        L.append(f"| {s} {STATUS_NAMES[s]} | {n:,} | {ng:,} | {float(mx):,.4g} |")
    L.append(f"\n정상이 아닌 칸은 모두 {total_bad:,}칸입니다.\n")

    L.append("## 2. 교정은 낮 시간에 몰림\n")
    L.append("| 시 | " + " | ".join(str(h) for h, _ in calib_hours) + " |")
    L.append("|" + "---|" * (len(calib_hours) + 1))
    L.append("| 칸 수 | " + " | ".join(f"{n:,}" for _, n in calib_hours) + " |")
    L.append("\n정상이 아닌 칸에 섞인 큰 값 (교정·점검용 값으로 보임):\n")
    L.append("| 값 | 칸 수 |")
    L.append("|---|---|")
    for v, n in calib_high:
        L.append(f"| {float(v):,.1f} | {n:,} |")
    L.append("\n이 값이 하루에 한 시간만 섞여도 미세먼지 일평균이 약 40㎍/㎥ 올라가 기준 초과일로 잘못 잡힙니다.\n")

    L.append("## 3. 2주 넘게 이어진 보수 구간\n")
    L.append("| 측정소 | 항목 | 시작 | 끝 | 시간 |")
    L.append("|---|---|---|---|---|")
    for name, items, a, b, n in long_repairs:
        L.append(f"| {name} | {items} | {a:%Y-%m-%d %H시} | {b:%Y-%m-%d %H시} | {n} |")
    L.append("")

    L.append("## 4. 음수 값의 종류 (많은 순 10가지)\n")
    L.append("| 값 | 칸 수 | 그중 상태 정상 |")
    L.append("|---|---|---|")
    for v, n, z in neg_kinds[:10]:
        L.append(f"| {float(v):g} | {n:,} | {z} |")
    L.append(f"\n이 밖에 {len(neg_kinds) - 10}가지 값이 {sum(n for _, n, _ in neg_kinds[10:]):,}칸 더 있습니다. -9999만 빼는 흔한 방식으로는 나머지 표시와 교정 중 큰 값이 남습니다. 모든 음수는 상태가 정상이 아니므로, 상태로 거르면 한 번에 걸러집니다.\n")

    if big_marker:
        L.append("## 4-1. 최근 새로 생긴 표시 100000\n")
        L.append("| 연도 | 칸 수 | 처음 나온 시각 | 그중 상태 정상 |")
        L.append("|---|---|---|---|")
        for y, n, first, ok in big_marker:
            L.append(f"| {y} | {n} | {first:%Y-%m-%d %H시} | {ok} |")
        L.append("\n2022년까지는 없던 값입니다. 음수만 결측으로 보는 처리에서는 이 값이 그대로 평균에 들어가, "
                 "한 측정소의 연평균이 수백 ㎍/㎥로 나옵니다(영향 보고서 참고). 상태가 모두 정상이 아니어서 상태로 거르면 빠집니다.\n")
    L.append("## 5. 원천 결측 (구 시스템에 칸 자체가 없음, 2020~2022)\n")
    L.append("| 측정소 | 시작 | 끝 | 칸 수 | 신 시스템에도 없는지 |")
    L.append("|---|---|---|---|---|")
    for name, a, b, n, in_cur in missing:
        L.append(f"| {name} | {a:%Y-%m-%d %H시} | {b:%Y-%m-%d %H시} | {n} | {'신 시스템에도 없음' if in_cur == 0 else f'신 시스템엔 {in_cur}칸 있음'} |")
    L.append("")

    L.append("## 6. 구·신 시스템 차이의 원인: 사후 정정 (2020~2022)\n")
    L.append("| 측정소 | 월 | 값이 다른 칸 | 상태가 다른 칸 | 신 시스템에 다시 저장된 날 |")
    L.append("|---|---|---|---|---|")
    for name, ym, a, b, saved in diffs:
        L.append(f"| {name} | {ym} | {a} | {b} | {saved} |")
    L.append(f"\n다른 칸은 모두 신 시스템에서 측정 몇 달 뒤 같은 날에 다시 저장됐습니다. 즉 나중에 고친 값입니다.\n")
    L.append("측정 30일 뒤에 다시 저장된(정정된) 신 시스템 칸 중 구 시스템과 같은 칸:\n")
    L.append("| 측정 연도 | 정정된 칸 | 구 시스템도 같은 값 |")
    L.append("|---|---|---|")
    for y, n, same in late:
        L.append(f"| {y} | {n:,} | {same:,} |")
    L.append("\n2020~2021년 정정은 두 시스템에 모두 들어갔지만, 2023년 5~6월에 한 2022년 자료 정정은 구 시스템에 없습니다. "
             "구 시스템 공개 파일은 모두 2023년 4월 3일에 마지막으로 수정되었고 2022년에서 끝나므로, 그 뒤 정정이 들어갈 수 없었습니다. "
             "2022년 자료도 신 시스템 것을 써야 합니다. "
             "금천구 측정소의 경우 신 시스템에는 2022-10-06 15시와 11월 15~16일에 전원단절 기록이 있지만 구 시스템에는 정상으로 남아 있습니다.\n")

    L.append("## 7. 정상 상태인데 크게 튄 값 (신 시스템, 미세먼지)\n")
    L.append("같은 시각 다른 측정소 중앙값의 10배 이상인 값 중 100㎍/㎥ 넘는 것:\n")
    L.append("| 측정소 | 항목 | 시각 | 값 | 다른 측정소 중앙값 | 불꽃축제 밤 |")
    L.append("|---|---|---|---|---|---|")
    for st_name, it, t, v, md, is_fw in big_spikes:
        L.append(f"| {st_name} | {it} | {t:%Y-%m-%d %H시} | {float(v):g} | {float(md):g} | {'예' if is_fw else ''} |")
    L.append(f"\n여의도 한강공원에서 서울세계불꽃축제가 열린 날({', '.join(FIREWORKS)}) 밤에 가까운 측정소만 크게 올랐습니다. "
             "장비 오류가 아니라 실제로 공기가 나빠진 것이므로 **이상값이라고 지우면 안 됩니다.** "
             f"나머지 {len(spike_rows) - len(fw_hits)}건은 다른 곳이 깨끗할 때 한 측정소만 오른 경우로, 가장 큰 것이 "
             f"{max((float(r[3]) for r in spike_rows if not r[5]), default=0):g}㎍/㎥입니다.\n")

    Path(args.out, "causes.md").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
