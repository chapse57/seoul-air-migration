-- 이관 대상 구조: 신(新)대기환경정보시스템 공개 파일 구조를 기준으로 한다.
-- 구 시스템(대기오염측정망시스템) 자료와 신 시스템 자료를 같은 표에 넣고,
-- source_system 으로 출처를 구분해 같은 기간을 대조할 수 있게 한다.

drop table if exists migration_reject, migration_file_log, measurement, ref_item, ref_station cascade;

create table ref_station (
    station_code   integer primary key,
    station_name   text    not null,
    address        text,
    display_order  integer,
    official_code  text
);

create table ref_item (
    item_code      integer primary key,
    item_name      text    not null,
    comm_symbol    text,
    unit           text,
    decimals       integer not null
);

create table measurement (
    source_system      text      not null check (source_system in ('legacy', 'current')),
    measured_at        timestamp not null,
    station_code       integer   not null references ref_station,
    item_code          integer   not null references ref_item,
    avg_value          numeric(12, 4) not null,
    instrument_status  smallint  not null check (instrument_status in (0, 1, 2, 4, 8, 9)),
    national_exceed    smallint  not null check (national_exceed in (0, 1)),
    local_exceed       smallint  not null check (local_exceed in (0, 1)),
    saved_at           timestamp,
    source_file        text      not null,
    source_line        integer   not null,
    primary key (source_system, measured_at, station_code, item_code)
);

-- 옮기지 못한 줄은 버리지 않고 이유와 원문을 남긴다.
create table migration_reject (
    source_system  text    not null,
    source_file    text    not null,
    source_line    integer not null,
    reason         text    not null,
    raw_line       text    not null
);

-- 파일마다 무엇을 읽어서 몇 줄을 넣고 몇 줄을 남겼는지 기록한다.
create table migration_file_log (
    source_system   text    not null,
    source_file     text    primary key,
    sha256          text    not null,
    bytes           bigint  not null,
    encoding        text    not null,
    rows_read       integer not null,
    rows_loaded     integer not null,
    rows_out_of_scope integer not null,
    rows_rejected   integer not null,
    started_at      timestamptz not null,
    finished_at     timestamptz not null
);
