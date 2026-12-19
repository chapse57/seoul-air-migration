"""구 시스템 자료를 이관 대상 구조로 옮기고, 같은 기간 신 시스템 자료도 같은 구조로 넣는다.

사용법
    python src/migrate.py --dsn "postgresql://..." --data data/raw

data/raw 에 있어야 하는 파일 (data/README.md 참고)
    AIR_HOUR_2020.csv ... AIR_HOUR_2022.csv        구 시스템
    air_monitor_2020.zip ... air_monitor_2025.zip  신 시스템 (월별 CSV 묶음)
    air_monitor_202601.csv ...                     신 시스템 (아직 연도 묶음이 없는 올해 월별 파일)
    stations.csv, items.csv                         코드표 (CP949)

한 번 더 돌려도 결과가 같다. 표를 지우고 처음부터 다시 넣는다.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).parent))
from rules import CURRENT, ENCODING, HEADER, LEGACY, OutOfScope, Reject, convert  # noqa: E402

COPY_COLUMNS = ("source_system, measured_at, station_code, item_code, avg_value, instrument_status, "
                "national_exceed, local_exceed, saved_at, source_file, source_line")


class HashingReader(io.RawIOBase):
    """읽는 바이트를 그대로 넘기면서 SHA-256과 크기를 같이 잰다."""

    def __init__(self, raw):
        self.raw, self.hash, self.bytes = raw, hashlib.sha256(), 0

    def readable(self):
        return True

    def readinto(self, buf):
        data = self.raw.read(len(buf))
        self.hash.update(data)
        self.bytes += len(data)
        buf[: len(data)] = data
        return len(data)


def load_codes(conn, data: Path) -> tuple[set[int], set[int]]:
    with open(data / "stations.csv", encoding="cp949", newline="") as f:
        stations = list(csv.DictReader(f))
    with open(data / "items.csv", encoding="cp949", newline="") as f:
        items = list(csv.DictReader(f))
    with conn.cursor() as cur:
        cur.executemany(
            "insert into ref_station values (%s, %s, %s, %s, %s)",
            [(int(s["측정소 코드"]), s["측정소 이름"], s["측정소 주소"].strip(),
              int(s["표시 순서"]), s["공인코드"]) for s in stations])
        cur.executemany(
            "insert into ref_item values (%s, %s, %s, %s, %s)",
            [(int(i["측정항목 코드"]), i["측정항목 명(줄임 명칭)"], i["통신기호"],
              i["측정단위"], int(i["소수점 자리 수"])) for i in items])
    return {int(s["측정소 코드"]) for s in stations}, {int(i["측정항목 코드"]) for i in items}


def migrate_file(conn, system: str, name: str, raw, stations, items, seen: set[int]) -> dict:
    """seen 은 시스템마다 하나를 파일 사이에 같이 써서 파일을 넘는 중복도 잡는다."""
    started = datetime.now(timezone.utc)
    reader_bytes = HashingReader(raw)
    text = io.TextIOWrapper(io.BufferedReader(reader_bytes, 1 << 20), encoding=ENCODING[system], newline="")
    rows = csv.reader(text)

    header = [h.strip() for h in next(rows)]
    if header != HEADER[system]:
        raise SystemExit(f"{name}: 머리글이 예상과 다릅니다 {header}")

    read = loaded = out_of_scope = 0
    rejects: list[tuple] = []
    with conn.cursor() as cur:
        with cur.copy(f"copy measurement ({COPY_COLUMNS}) from stdin") as copy:
            buf = []
            for line_no, fields in enumerate(rows, start=2):
                read += 1
                try:
                    row = convert(system, fields, stations, items)
                    key = int(row.measured_at.timestamp()) // 3600 * 1_000_000 + row.station_code * 1000 + row.item_code
                    if key in seen:
                        raise Reject("같은 측정일시·측정소·항목이 이미 있음 (중복)")
                    seen.add(key)
                except OutOfScope:
                    out_of_scope += 1
                    continue
                except Reject as e:
                    rejects.append((system, name, line_no, str(e), ",".join(fields)))
                    continue
                buf.append("\t".join((
                    system, row.measured_at.isoformat(sep=" "), str(row.station_code), str(row.item_code),
                    row.avg_value, str(row.instrument_status), str(row.national_exceed), str(row.local_exceed),
                    row.saved_at.isoformat(sep=" ") if row.saved_at else "\\N", name, str(line_no))) + "\n")
                loaded += 1
                if len(buf) >= 50_000:
                    copy.write("".join(buf))
                    buf.clear()
            if buf:
                copy.write("".join(buf))
        if rejects:
            cur.executemany("insert into migration_reject values (%s, %s, %s, %s, %s)", rejects)
        text.read()  # 끝까지 읽어서 해시가 파일 전체를 덮게 한다
        log = dict(source_system=system, source_file=name, sha256=reader_bytes.hash.hexdigest(),
                   bytes=reader_bytes.bytes, encoding=ENCODING[system], rows_read=read, rows_loaded=loaded,
                   rows_out_of_scope=out_of_scope, rows_rejected=len(rejects),
                   started_at=started, finished_at=datetime.now(timezone.utc))
        cur.execute(
            "insert into migration_file_log values (%(source_system)s, %(source_file)s, %(sha256)s, %(bytes)s, "
            "%(encoding)s, %(rows_read)s, %(rows_loaded)s, %(rows_out_of_scope)s, %(rows_rejected)s, "
            "%(started_at)s, %(finished_at)s)", log)
    conn.commit()
    print(f"{name}: 읽음 {read:,} / 넣음 {loaded:,} / 범위 밖 {out_of_scope:,} / 남김 {len(rejects):,}")
    return log


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--data", type=Path, default=Path("data/raw"))
    args = ap.parse_args()

    with psycopg.connect(args.dsn) as conn:
        conn.execute((Path(__file__).parent.parent / "sql" / "schema.sql").read_text(encoding="utf-8"))
        stations, items = load_codes(conn, args.data)
        conn.commit()

        seen = {LEGACY: set(), CURRENT: set()}
        for path in sorted(args.data.glob("AIR_HOUR_*.csv")):
            with open(path, "rb") as raw:
                migrate_file(conn, LEGACY, path.name, raw, stations, items, seen[LEGACY])

        for path in sorted(args.data.glob("air_monitor_*.zip")):
            with zipfile.ZipFile(path) as zf:
                for info in sorted(zf.infolist(), key=lambda i: i.filename):
                    with zf.open(info) as raw:
                        migrate_file(conn, CURRENT, f"{path.name}:{info.filename}", raw, stations, items, seen[CURRENT])

        for path in sorted(args.data.glob("air_monitor_[0-9][0-9][0-9][0-9][0-9][0-9].csv")):
            with open(path, "rb") as raw:
                migrate_file(conn, CURRENT, path.name, raw, stations, items, seen[CURRENT])

        conn.execute("analyze measurement")
        conn.commit()


if __name__ == "__main__":
    main()
