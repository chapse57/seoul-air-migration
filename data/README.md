# 원본 데이터

원본은 용량이 커서(약 190MB) 저장소에 넣지 않았습니다. 서울 열린데이터광장에서 받아 `data/raw/`에 아래 이름으로 두면 됩니다. 모두 공공누리 1유형(출처표시) 자료입니다.

| 저장할 이름 | 받는 곳 | 내용 |
|---|---|---|
| `AIR_HOUR_2020.csv` ~ `AIR_HOUR_2022.csv` | 서울시 대기오염 측정정보 (OA-15526) | 구 시스템: 보건환경연구원 대기오염측정망시스템 |
| `air_monitor_2020.zip` ~ `air_monitor_2022.zip` | 서울시 대기오염물질 측정정보 (OA-23044) | 신 시스템: 신(新)대기환경정보시스템, 월별 CSV 12개씩 |
| `stations.csv` | 서울시 대기오염물질 측정소 정보 (OA-23045), 미리보기에서 CSV 내려받기 | 신 시스템 측정소 코드표 |
| `legacy_stations.csv` | 서울시 대기오염 측정소 정보 (OA-23039), 미리보기에서 CSV 내려받기 | 구 시스템 측정소 코드표 (대조용) |
| `items.csv` | 서울시 대기오염물질 측정항목 정보 (OA-23046), 미리보기에서 CSV 내려받기 | 측정항목 코드표 |

## 이 저장소의 결과를 만든 파일 (2026-12-19 받음)

같은 파일인지는 SHA-256으로 확인할 수 있습니다. 열린데이터광장 파일은 나중에 고쳐 올라올 수 있어서, 결과를 다시 만들 때 값이 다르면 먼저 이 값을 비교하세요.

| 파일 | 바이트 | SHA-256 |
|---|---|---|
| AIR_HOUR_2020.csv | 38,549,843 | `611b6ba43c85cbe237780ad7b0da6abd2262707bedbb94c9f8c65738429d3cc4` |
| AIR_HOUR_2021.csv | 38,448,196 | `587e18fec6f8215491a76629c64cfdd8ed16796bc6537ae154a19bc1ce4d26df` |
| AIR_HOUR_2022.csv | 38,447,705 | `895836b6ce4b8ba3b2807042f25996ea1116282d6b269116494c208ab449c8bd` |
| air_monitor_2020.zip | 24,130,115 | `e0e93d85f881dd9399f6cd632f7f9935d19a62254a7b0c497b5d101b45ca17b1` |
| air_monitor_2021.zip | 25,419,166 | `ec1143dbc48182e90bed5a0f652e6164b9c794e4ad18049315840790099e5b97` |
| air_monitor_2022.zip | 26,344,375 | `0fabae9bbbce9d0b9d09abd7870ddddbe77a974bb0e44c1af1acf266fdf359ba` |
| stations.csv | | `29c28d261e972827cd10764419b78052e2ca0658521d4d389f99848b2d67bbe8` |
| legacy_stations.csv | | `b00000b8e17c6bffca5005235493def48511fc869defe0be3ee2aa9c15bfa745` |
| items.csv | | `aef77e7bd494d3b964e7e02ab36ee5edabe685a10fb81df1dabef3d0562cc48d` |
