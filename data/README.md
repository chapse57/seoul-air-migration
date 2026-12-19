# 원본 데이터

원본은 용량이 커서(약 680MB) 저장소에 넣지 않았습니다. 서울 열린데이터광장에서 받아 `data/raw/`에 아래 이름으로 두면 됩니다. 모두 공공누리 1유형(출처표시) 자료입니다.

| 저장할 이름 | 받는 곳 | 내용 |
|---|---|---|
| `AIR_HOUR_2020.csv` ~ `AIR_HOUR_2022.csv` | 서울시 대기오염 측정정보 (OA-15526) | 구 시스템: 보건환경연구원 대기오염측정망시스템 |
| `air_monitor_2020.zip` ~ `air_monitor_2025.zip` | 서울시 대기오염물질 측정정보 (OA-23044) | 신 시스템: 신(新)대기환경정보시스템, 월별 CSV 12개씩 |
| `air_monitor_202601.csv` ~ `air_monitor_202611.csv` | 같은 곳 (OA-23044) | 신 시스템 올해 월별 파일 (연도 묶음이 나오기 전). 2026년 7월 파일부터 값에 따옴표가 붙음 |
| `stations.csv` | 서울시 대기오염물질 측정소 정보 (OA-23045), 미리보기에서 CSV 내려받기 | 신 시스템 측정소 코드표 |
| `legacy_stations.csv` | 서울시 대기오염 측정소 정보 (OA-23039), 미리보기에서 CSV 내려받기 | 구 시스템 측정소 코드표 (대조용) |
| `items.csv` | 서울시 대기오염물질 측정항목 정보 (OA-23046), 미리보기에서 CSV 내려받기 | 측정항목 코드표 |

## 이 저장소의 결과를 만든 파일 (2026-12-19 받음)

구 시스템 파일은 2022년까지만 있습니다(열린데이터광장 파일 수정일 2023-04-03).

같은 파일인지는 SHA-256으로 확인할 수 있습니다. 열린데이터광장 파일은 나중에 고쳐 올라올 수 있어서, 결과를 다시 만들 때 값이 다르면 먼저 이 값을 비교하세요.

| 파일 | 바이트 | SHA-256 |
|---|---|---|
| AIR_HOUR_2020.csv | 38,549,843 | `611b6ba43c85cbe237780ad7b0da6abd2262707bedbb94c9f8c65738429d3cc4` |
| AIR_HOUR_2021.csv | 38,448,196 | `587e18fec6f8215491a76629c64cfdd8ed16796bc6537ae154a19bc1ce4d26df` |
| AIR_HOUR_2022.csv | 38,447,705 | `895836b6ce4b8ba3b2807042f25996ea1116282d6b269116494c208ab449c8bd` |
| air_monitor_2020.zip | 24,130,115 | `e0e93d85f881dd9399f6cd632f7f9935d19a62254a7b0c497b5d101b45ca17b1` |
| air_monitor_2021.zip | 25,419,166 | `ec1143dbc48182e90bed5a0f652e6164b9c794e4ad18049315840790099e5b97` |
| air_monitor_2022.zip | 26,344,375 | `0fabae9bbbce9d0b9d09abd7870ddddbe77a974bb0e44c1af1acf266fdf359ba` |
| air_monitor_2023.zip | 28,623,426 | `7dbd7478540a1a245f96211dce901df8c8c48f56fb93d08ef662c4444fb9d515` |
| air_monitor_2024.zip | 28,367,676 | `a23d0992569d2aa29c7628fd9a48edaf4a0d0f5b0d1a838a151231390eb215ba` |
| air_monitor_2025.zip | 28,657,954 | `0b3797db4eb76d7d0fb5133813e566c1e499aeb76ab3346219ebe2760d76fe4a` |
| air_monitor_202601.csv | 29,405,378 | `c3b693efa2f45c6bdc51fdf879c1741989157c6784dae7ea1104d5bad8e0548b` |
| air_monitor_202602.csv | 26,491,275 | `3951db99f154930d4616ed9d696d0ba5cac6c0507ccf9e0c09833bb0b2082170` |
| air_monitor_202603.csv | 29,286,381 | `39189c55b5d3721c15c35499b0fd4f5797763c1595bc7076f28cfffa04048d7f` |
| air_monitor_202604.csv | 28,403,754 | `94a43f1b3620d0d8bb79ce58d10d1cc2e558dad892ca268ff671f95018f0fd3e` |
| air_monitor_202605.csv | 29,354,384 | `c769bd87a00753dd4215a0a0faa0ea084ebdef25adb08f72450e17b197102677` |
| air_monitor_202606.csv | 28,460,418 | `cb618b2dd1ff33c9cb0bbc9e004d5a2595a6eee73902cd1ef3bf0a90af711ad3` |
| air_monitor_202607.csv | 36,619,160 | `2e11d3dd191fbc20b9eff807d93d0f3b3b5f1c9b5123e87093267be9cc82772e` |
| air_monitor_202608.csv | 36,656,664 | `ab83292d1c30383d3698d62e0cad14d85f582f20765bb4b19e0c8cfba5ca6f41` |
| air_monitor_202609.csv | 35,561,101 | `db635a7a821680151bac6d1166ab8885f31602d97e3b4f1666ed958d715a73a1` |
| air_monitor_202610.csv | 36,662,880 | `36be48a23a4665ca76a6cad28f3be4a808aa00986cbe8f9102fc2d9e17e4d116` |
| air_monitor_202611.csv | 35,408,752 | `ab6a2a2c7662cc11885c86a56f1fe326d3d79fa4a5b7f75bf3cd74dc11281249` |
| stations.csv | | `29c28d261e972827cd10764419b78052e2ca0658521d4d389f99848b2d67bbe8` |
| legacy_stations.csv | | `b00000b8e17c6bffca5005235493def48511fc869defe0be3ee2aa9c15bfa745` |
| items.csv | | `aef77e7bd494d3b964e7e02ab36ee5edabe685a10fb81df1dabef3d0562cc48d` |
