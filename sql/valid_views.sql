-- 바르게 걸러 쓰는 규칙 (조치)
-- 1) 시간값: 측정기 상태가 0(정상)이고 값이 0 이상인 것만 쓴다.
--    결측 표시는 -9999 말고도 -9.999, -100, -1000, -1 등 여러 가지라서
--    값으로 거르지 않고 상태로 거른다.
-- 2) 일평균: 유효 시간값이 18시간(24시간의 75%) 이상인 날만 계산한다.
-- 3) 연평균: 유효 시간값이 그해 전체 시간의 75% 이상일 때만 계산한다.
--    아직 끝나지 않은 해(자료가 12월 31일 23시까지 없는 해)는 연평균을 판정하지 않는다.
--    (서울시: 통계 처리 기간 중 75% 이상 측정치가 확보된 경우에만 유효)
-- 원본 이관 테이블(measurement)은 건드리지 않고 뷰로만 만든다.

drop view if exists valid_annual, valid_daily, valid_hour cascade;

create view valid_hour as
select source_system, measured_at, station_code, item_code, avg_value
from measurement
where instrument_status = 0 and avg_value >= 0;

create view valid_daily as
select source_system, station_code, item_code,
       measured_at::date as day,
       count(*)          as valid_hours,
       avg(avg_value)    as daily_mean
from valid_hour
group by 1, 2, 3, 4
having count(*) >= 18;

create view valid_annual as
with h as (
  select source_system, station_code, item_code,
         extract(year from measured_at)::int as yr,
         count(*) as valid_hours, avg(avg_value) as annual_mean
  from valid_hour group by 1, 2, 3, 4
),
last as (
  select source_system, extract(year from measured_at)::int as yr, max(measured_at) as last_hour
  from measurement group by 1, 2
)
select h.*,
       l.last_hour >= make_timestamp(h.yr, 12, 31, 23, 0, 0) as is_full_year,
       (extract(epoch from make_date(h.yr + 1, 1, 1)::timestamp - make_date(h.yr, 1, 1)::timestamp) / 3600)::int as year_hours,
       l.last_hour >= make_timestamp(h.yr, 12, 31, 23, 0, 0)
       and valid_hours >= 0.75 * (extract(epoch from make_date(h.yr + 1, 1, 1)::timestamp - make_date(h.yr, 1, 1)::timestamp) / 3600) as is_valid
from h join last l using (source_system, yr);
