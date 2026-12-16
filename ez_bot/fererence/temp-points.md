# 설비 파라미터 표 (temp_point: 온도 · 속도 · CP) — 챗봇에서 조회·변경

설비마다 **어떤 PLC 주소가 어떤 온도·속도·CP의 현재값(PV)/설정값(SV)인지**를 MariaDB 표(`temp_point`)로 관리합니다.
챗봇이 이 표를 읽어 값을 보여 주고, 필요한 주소를 판단해 **직접 바꿀 수 있습니다** (예: 메시벨트로 소입3~5존 추가).

> 2026-12-07: 처음에는 온도만 담았는데, 챗봇이 CP·벨트속도도 넣어 쓰고 있어서 **구분(`kind`)** 을 추가했습니다.
> - 구분: `TEMP` 온도 · `SPEED` 속도 · `CP` 카본 포텐셜 · `ETC` 기타
> - 챗봇 요청: `GET /api/v1/params?unit=1&kind=CP` (예전 경로 `/api/v1/temp-points` 도 그대로 동작, `kind=` 도 받음)
> - 기존 행은 수집기가 처음 실행될 때 단위·코드·이름으로 자동 분류했습니다 (`%C`·code CP → CP, `mm/min`·"속도" → SPEED, 나머지 TEMP).
> - 설정값(SV) 쓰기: **시뮬레이터와 실제 PLC 모두** `POST /api/v1/params/sv` 로 씁니다 (2026-12-07, 6장).

- **알람은 여기 없습니다.** 설비별 알람은 지금처럼 PLC 알람 비트(태그 `store_mode=ALARM`, 이름에 "이상"이 든 비트)로 판단합니다.
- PLC에는 아무것도 쓰지 않습니다. 바뀌는 것은 `temp_point` 표와 수집 태그 목록(`tag_master`)뿐입니다.

```
챗봇 ──► 수집기 /api/v1/temp-points ──► MariaDB temp_point (온도 주소 표)
                     │                 └► tag_master (수집 안 하던 주소면 태그로 등록 → 1~2초 뒤부터 값 수집)
                     └► 시뮬레이터 (시뮬레이터 PLC만: 샘플값 범위 적용)
```

## 1. 표 구조 (`sql/upgrade/2026-12-03_temp_point.sql`)

| 열 | 뜻 | 예 |
|---|---|---|
| point_id | 번호 (자동) | 5 |
| unit_id | 설비 (equip_unit) | 1 = 메시벨트로 1호기 |
| param_kind | 구분 `TEMP` / `SPEED` / `CP` / `ETC` (API 이름 `kind`, 2026-12-07 추가: `sql/upgrade/2026-12-07_temp_point_kind.sql`, 수집기가 자동 추가) | CP |
| point_code | 설비 안에서 고유한 코드 | Q5 |
| point_name | 이름 | 소입5존 |
| equip_id | 주소가 있는 PLC | 3 = 메시벨트로 |
| pv_address | 현재 온도 주소 (비워 둘 수 있음 = 아직 미정) | D2008 |
| sv_address | 설정 온도 주소 (선택) | R108 |
| data_type, scale | **현재 온도(PV)를 읽는 방법**. "PV*10" 이면 scale 0.1 | INT16, 0.1 |
| unit_label | 단위 | ℃ |
| sim_min, sim_max | **샘플데이터 범위** (시뮬레이터 PLC에만 적용, 실제 PLC는 무시) | 840, 860 |
| sv_min, sv_max | **설정값 쓰기 허용 범위** (API `svMin`/`svMax`). 비어 있으면 쓰기 불가 | 735, 955 |
| sort_order, enabled, description | 표시 순서, 사용 여부, 메모 | |
| updated_at, updated_by | 마지막 변경 (`api:chatbot/로그인사용자`) | |

## 2. API

모두 읽기 API와 같은 키(`Authorization: Bearer <키>`)를 씁니다.
**변경(POST/DELETE)은 수집기 설정 `api.write.keys`에 키 이름이 있어야** 합니다. 개발 PC는 `api.write.keys=chatbot`.

경로는 `/api/v1/params` 와 `/api/v1/temp-points` 가 같습니다 (아래 예는 새 이름).

### GET /api/v1/params — 목록 + 현재값
`group=` / `unit=` / `equip=` 로 범위 지정 (없으면 전체). `kind=TEMP` / `SPEED` / `CP` / `ETC` (쉼표로 여러 개, `온도`·`속도`도 됨, 없으면 전체).
`values=0` 이면 현재값 없이 표만.
예: 메시벨트로 1호기 CP 현재값/설정값 → `GET /api/v1/params?unit=1&kind=CP`
```json
{"canEdit":true,"count":2,"points":[
 {"pointId":5,"unitId":1,"kind":"TEMP","kindName":"온도","unitName":"메시벨트로 1호기","groupId":1,"code":"Q5","name":"소입5존","equipId":3,"plcName":"메시벨트로",
  "pvAddress":"D2008","svAddress":"R108","dataType":"INT16","scale":1.0,"unitLabel":"℃","simMin":840.0,"simMax":860.0,
  "sortOrder":5,"enabled":true,"description":"...","updatedAt":"2026-12-03 17:48:44","updatedBy":"api:chatbot/초기설정",
  "pv":{"address":"D2008","collected":true,"tagId":302299,"value":851.8,"quality":0,"ts":1796287720000},
  "sv":{"address":"R108","collected":true,"tagId":303005,"value":850.0,"quality":0,"ts":1796287720000}},
 {"pointId":1,"code":"Q1","name":"소입1존","pvAddress":null,"pv":null, "...":"..."}]}
```
- `pv` / `sv`: 주소가 없으면 `null`, 수집 중이 아니면 `{"collected":false}`. `quality` 0이 아니면 신뢰 불가.
- `canEdit`: 이 키로 변경 가능한지.
- 과거 추세는 기존 `history?equip=<equipId>&address=<pvAddress>` 를 그대로 쓰면 됩니다.

### POST /api/v1/params — 추가 / 변경 (JSON)
- `pointId` 없음 = **추가**: `unitId`, `code`, `name`, `equipId` 필수. `kind` 를 안 보내면 단위·코드·이름으로 정합니다(예: `unitLabel` `%C` → CP). 단위(`unitLabel`)를 안 보내면 구분별 기본값(℃ / mm/min / %C).
- `pointId` 있음 = **변경**: 보낸 항목만 바뀝니다. 값을 비우려면 `null` (예: `"svAddress":null`).
- `user`: 챗봇 로그인 사용자 (변경 이력 `updated_by`와 감사 로그에 남음).

```json
{"pointId":3,"pvAddress":"D2303","user":"홍길동"}
{"unitId":1,"code":"Q6","name":"소입6존","equipId":3,"pvAddress":"D2306","scale":0.1,"simMin":840,"simMax":860}
{"unitId":1,"kind":"SPEED","code":"BELT","name":"벨트속도","equipId":3,"pvAddress":"D2312","svAddress":"D2313"}
```
응답:
```json
{"ok":true,"point":{...},"tags":[{"role":"pv","address":"D2303","tagId":302301,"dataType":"INT16","scale":1.0,"action":"registered"}],
 "note":"태그를 등록/변경했습니다. 1~2초 뒤부터 값이 들어옵니다"}
```
`tags[].action`: `unchanged` 이미 수집 중 · `registered` 새로 등록 · `enabled` 수집 제외였던 것을 사용으로 · `retyped` 읽는 방법(타입·scale) 변경.

규칙:
- PLC(`equipId`)는 그 설비(`unitId`) 소속이어야 합니다 (`/api/v1/hierarchy` 의 `plcs[].unitId`).
- 주소는 그 PLC 드라이버 형식으로 검사합니다 (MELSEC: `D2000`, `R100` …). 비트 주소(M, X …)는 온도로 쓸 수 없습니다.
- `dataType`/`scale`을 안 보내면 이미 있는 태그의 값을 따릅니다. 보내면 PV 태그를 그 방식으로 바꿉니다 (이전 값 해석이 유지되도록 태그 이력이 새로 생김).
- `simMin`/`simMax`, `svMin`/`svMax`는 각각 함께 넣거나 함께 비웁니다.
- `svDataType` / `svScale`: **설정값(SV) 주소를 읽는 방법** (선택). PV와 배율이 다를 때 씁니다 (예: CP SV `"svScale":0.001`). 표에는 저장되지 않고 SV 태그에 적용됩니다.
  안 보내면 기존 SV 태그 그대로, 새로 등록되는 SV 태그는 PV와 같은 방법. 응답의 `sv.dataType` / `sv.scale` 로 확인할 수 있습니다.
- 설비 안에서 `code`가 겹치면 400.

### DELETE /api/v1/params?pointId=5
표에서만 지웁니다. 태그는 계속 수집됩니다(필요 없으면 관리 화면 태그 탭에서 수집 제외).

### 오류
`400` 입력 오류(메시지에 이유) · `401` 키 · `403` 이 키는 조회만 가능(`api.write.keys`) · `404` 없는 pointId · `503` 표 없음(업그레이드 SQL 미적용)

## 3. 샘플데이터 범위 (시뮬레이터)

`sim_min`~`sim_max`를 넣으면 시뮬레이터가 그 PV 주소의 값을 **범위 안에서만** 만듭니다.
- 10~30분 주기의 완만한 변화 + 1분 남짓의 잔물결. 범위를 벗어나지 않습니다.
- SV 주소는 범위의 가운데 값으로 고정됩니다 (예: 840~860 → 850).
- 값은 PLC 원시값으로 바꿔 보냅니다(scale 반영). 수집기가 읽는 값 = 지정한 ℃ 범위.
- 반영: 저장 후 약 2초, 이후 30초마다 다시 맞춥니다. 시뮬레이터를 재시작해도 유지됩니다(`D:\Dev\DB\run\sim-overrides.tsv`).
- 시뮬레이터 값 변경 화면(/sim/)에서 바꾼 값이 범위보다 **우선**합니다. "원래대로"를 누르면 범위 값으로 돌아갑니다.
- 범위를 새로 넣거나 바꾸면 그 주소에 고정해 둔 시험값은 풀립니다(바로 샘플값이 보이도록).
- 실제 PLC 주소에는 아무 영향이 없습니다.

## 4. 설비별 주소표 (개발 PC · 2026-12-14 메시벨트로·배치로 재등록, 34개)

실제 PLC 래더(GX Works2 프로젝트)의 **디바이스 코멘트**를 기준으로 현재값(PV)·설정값(SV) 주소를 정했습니다.
챗봇은 이 표를 `GET /api/v1/params` 로 그대로 받으므로 **코드에 주소를 적지 말고 API 응답을 쓰세요.** 각 항목의 `description` 에 아래 "근거"가 들어 있습니다.

> 2026-12-14: 메시벨트로·배치로를 새 프로젝트로 바꿨습니다 (설비 3·4·6·7 삭제 후 재등록, 이전 주소표는 아래 "이전 구성" 참고).
> - 메시벨트로(설비 3): `210830-M498.gxw` (PLC 1대, 도면 M498-E1 / M498-E3 변성로)
> - 배치로(설비 4·6·7): `M524_E1_BCF#4.gxw` / `M524_E2_VW#2.gxw` / `M524_E3_TF#2.gxw` (도면 M524-E1~E4)
> - 같은 구성을 다른 PC(103번 등)에 넣을 때: `sql/seed/2026-12-14_mesh_batch_equipment.sql` (설비·태그·코멘트·이 표)
> - 샘플 범위는 챗봇이 code 기준으로 다시 맞춘 값입니다(등록 직후 자동 적용). 아래 표는 처음 넣은 값.

| 설비 | 구분 | code | 이름 | PLC | 현재값(PV) | 설정값(SV) | 근거 (코멘트) | 형식·배율 | 단위 |
|---|---|---|---|---|---|---|---|---|---|
| 메시벨트로 1호기 | 온도 | Q1~Q5 | 소입1~5존 | 3 메시벨트로 | **D2000·D2002·D2004·D2006·D2008** | **R100·R102·R104·R106·R108** | "H-F'CE nZONE PV(R)" / "SP(W)" | INT16 ×1 | ℃ |
|  | 온도 | PROTECT | 소입로 보호온도 | 3 | **D2018** | **R118** | "H-F'CE PREOTECT PV(R) / SP(W)" | INT16 ×1 | ℃ |
|  | 온도 | T1~T4 | 소려1~4존 | 3 | **D2010·D2012·D2014·D2016** | **R110·R112·R114·R116** | "T-F'CE nZONE PV(R) / SP(W)" | INT16 ×1 | ℃ |
|  | 온도 | PRE_WASH | 전세정 | 3 | **D2020** | **R120** | "PRE WASH PV(R) / SP(W)" | INT16 ×1 | ℃ |
|  | 온도 | OIL | 소입유조 | 3 | **D2022** | **R122** | "Q-TANK PV(R) / SP(W)" | INT16 ×1 | ℃ |
|  | 온도 | WASH | 후세정 | 3 | **D2024** | **R124** | "POST WASHER PV(R) / SP(W)" | INT16 ×1 | ℃ |
|  | CP | CP, CP2 | CP-1, CP-2 | 3 | (없음) | **R200, R202** | "CP1 / CP2 SP(W)", ×0.01 가정 | INT16 ×0.01 | %C |
|  | 속도 | BUCKET_INV | 버킷 엘리베이터 인버터 | 3 | **D2250** | **R250** | "BUCKET E/V INV PV(R) / SP(W)" | INT16 ×1 | Hz |
|  | 속도 | BELT | 소입로 인버터 | 3 | (없음) | **R252** | "H-F'CE INV SP(W)" | INT16 ×1 | Hz |
|  | 속도 | OIL_INV | 소입유조 인버터 | 3 | **D2254** | **R254** | "Q-TANK INV PV(R) / SP(W)" | INT16 ×1 | Hz |
|  | 속도 | AGIT | 아지테이터 인버터 | 3 | **D2252** | **R258** | "Q-TANK AGITATOR INV PV(R)" / "AGITATOR INV SP(W)" | INT16 ×1 | Hz |
|  | 속도 | TSPD | 소려로 인버터 | 3 | **D2256** | **R256** | "T-F'CE INV PV(R) / SP(W)" | INT16 ×1 | Hz |
| 배치로 1호기 | 온도 | HEAT | BCF 노내온도 | 4 BCF#4 | **D800** | **R800** | "F'CE TEMP. PV / SP(TIC)" | INT16 ×1 | ℃ |
|  | 온도 | PROTECT | BCF 보호온도 | 4 | **D820** | **R820** | "F'CE PROTECT TEMP. PV / SP(TIC)" | INT16 ×1 | ℃ |
|  | 온도 | QUENCH | 소입유조(QT) | 4 | **D840** | **R840** | "QT TEMP. PV / SP(TIC)" | INT16 ×1 | ℃ |
|  | CP | CP | BCF CP | 4 | **D860** | **R860** | "F'CE CP PV / SP (CP)", ×0.01 가정 | INT16 ×0.01 | %C |
|  | 온도 | TEMPER | TF 템퍼링로 | 7 TF#2 | **D820** | **R820** | "T- F'CE TEMP. PV / SP(TIC)" | INT16 ×1 | ℃ |
| 공통연속로 1호기 | 온도 | HEAT | 가열존 | 5 CCF PLC | **D2301** | **D2321** | 임의지정 | INT16 ×1 | ℃ |
|  | 온도 | CARB | 침탄존 | 5 CCF PLC | **D2302** | **D2322** | 임의지정 | INT16 ×1 | ℃ |
|  | 온도 | DIFF | 확산존 | 5 CCF PLC | **D2303** | **D2323** | 임의지정 | INT16 ×1 | ℃ |
|  | CP | CP | CP | 5 CCF PLC | **D2304** | **D2324** | 임의지정 | INT16 ×0.001 | %C |
|  | 온도 | WASH | 세정조 | 8 CM PLC | **D2301** | **D2321** | 임의지정 | INT16 ×1 | ℃ |
|  | 속도 | CARB_INV | 침탄존 인버터 | 5 CCF PLC | **D2311** | **R170** | SV 코멘트 "CarbZoneCYCLE INVERTERSV (Hz)" 배율 확인 필요 | INT16 ×1 | Hz |
|  | 속도 | DIFF_INV | 확산존 인버터 | 5 CCF PLC | **D2312** | **R180** | SV 코멘트 "DiffZoneCYCLE INVERTERSV (Hz)" 배율 확인 필요 | INT16 ×1 | Hz |
|  | 속도 | AGIT | 교반기 | 5 CCF PLC | **D2313** | **R190** | SV 코멘트 "AGITATORCYCLE INVERTERSV (rpm)" | INT16 ×1 | rpm |

- 형식·배율: 수집기가 읽은 값 = PLC 원시값 × 배율 (예: CP 80 × 0.01 = 0.80 %C). API 응답의 `pv.value` / `sv.value` 는 이미 배율을 곱한 값입니다.
- 샘플 범위: 시뮬레이터 PLC에서만 쓰는 값(SV는 가운데 값으로 고정). 실제 PLC에서는 무시됩니다.
- 배치로 세정기 VW#2(설비 6)는 진공 세정기라 온도 PV/SP가 없습니다(진공도 D70, R2000 등만 있음). 파라미터를 넣지 않았습니다.
- TF#2(설비 7)의 예열로(D800)·변성로(DENE#1/#2, D870~D892)는 코멘트는 있지만 래더에서 쓰지 않는 주소라 넣지 않았습니다.

### 임의지정 주소에 대해 (실제 PLC 연결 시 꼭 확인)
- 공통연속로(설비 5·8)의 임의지정 주소는 **그 래더에서 쓰지 않는 빈 주소**라서 실제 PLC에서는 의미 있는 값이 들어오지 않습니다 (보통 0).
  실제 설비에 연결하기 전에 현장 담당자에게 진짜 주소를 받아 **챗봇 또는 시뮬레이터 화면의 "편집"으로 바꾸면** 됩니다 (태그도 자동으로 바뀜).
- 사용한 빈 주소 블록: PLC 5 `D2301~D2304`, `D2311~D2313`, `D2321~D2324` · PLC 8 `D2301`, `D2321`
- 메시벨트로·배치로(2026-12-14)는 모두 코멘트에 있는 주소라 임의지정이 없습니다.

### 확인이 필요한 항목
| 항목 | 내용 |
|---|---|
| 메시벨트로 CP 현재값, 소입로 인버터 현재값 | 코멘트에 PV 주소가 없습니다. 통신 컨트롤러(EPC3004 `D1210`, GH1000 `D1110`, INV `D1320`)에서 읽어 오는 값으로 보이며, 실제 주소 확인 후 `pvAddress` 를 넣으세요 |
| 메시벨트로 온도 주소 간격 2 (D2000, D2002 …) | 32비트(INT32/FLOAT32) 값일 수 있습니다. 실제 PLC 값과 비교해 형식을 확인하세요 |
| CP 배율 ×0.01 | 메시벨트로 R200/R202, 배치로 D860/R860 은 0.80 %C = 80 으로 가정 |
| 인버터 배율 | 메시벨트로 인버터는 ×1(Hz)로 가정. 0.01 Hz 단위일 수 있습니다 |

### 이전 구성 (2026-12-07 ~ 2026-12-14, 삭제됨)
메시벨트로 메인/서브(설비 3·6), 배치로 TF#1/침탄로#1(설비 4·7) 래더 기준 주소표였습니다. 백업: 102번 PC `D:\Dev\DB\backup\2026-12-14_equip-3-4-6-7\temp_point.sql`.

## 5. 시뮬레이터 화면에서 보기·입력 (2026-12-07)

시뮬레이터 값 변경 화면(`/sim/`) 위쪽 **"설비 파라미터"** 탭에서 챗봇이 받는 것과 같은 목록을 봅니다 (`docs/sim-panel.md`).
- 설비·구분(온도/속도/CP)을 고르면 현재값(PV)·설정값(SV)이 2초마다 바뀌고, 챗봇 요청 주소(`GET /api/v1/params?unit=1&kind=CP`)가 표시됩니다.
- **+ 파라미터 추가 / 편집**: 구분·코드·이름·PLC·PV/SV 주소·배율·단위·샘플 범위를 입력해 이 표에 저장합니다 (API의 POST와 같음, 변경자 `sim:<키 이름>`).
- **설정값 바꾸기**: 시뮬레이터 PLC의 SV 주소 값을 바꿉니다(HMI에서 바꾼 것처럼). "원래대로"를 누르면 샘플 범위 가운데 값으로 돌아갑니다.

## 6. 설정값 쓰기 — 시뮬레이터 · 실제 PLC (2026-12-07)

챗봇이 설비 파라미터의 **설정값(SV)을 PLC에 씁니다.** 시뮬레이터와 실제 PLC가 같은 경로(MELSEC MC 프로토콜 일괄 쓰기 0x1401)를 씁니다.

```
챗봇 ──► POST /api/v1/params/sv {pointId, value} ──► 수집기: 잠금 검사 ──► 그 PLC 수집 스레드가 읽기 사이 쓰기 ──► 다시 읽어 확인
                                                                          └► 이력 param_write_log + 감사 로그
```

### 잠금 (모두 통과해야 씀)
| 잠금 | 내용 |
|---|---|
| 수집기 설정 `plc.setpoint.write` | `off`(기본, 아무것도 안 씀) / `sim`(시뮬레이터 PLC만 = 127.0.0.1) / `all`(실제 PLC 포함). **개발 PC = all** |
| 키 | 수집기 `api.write.keys` 에 있는 키만 (개발 PC: chatbot). 챗봇 백엔드에서는 관리자만 부르게 하세요 |
| 주소 | 이 표에 등록된 파라미터의 **SV 주소만**. MELSEC 데이터 레지스터 D / W / R / ZR 워드만 (X, Y, M, 특수, 타이머, D100.3 같은 비트는 거부) |
| 값 | 그 파라미터의 **svMin ~ svMax 안**만. 범위가 비어 있으면 쓰기 불가 |
| 상태 | 사용 중인 파라미터, 수집 중이고 통신 정상인 PLC, SV 주소가 수집 태그일 때만 |

### API
`POST /api/v1/params/sv` (JSON)
```json
{"pointId":1, "value":850, "user":"홍길동"}               실제로 씀
{"pointId":1, "value":850, "dryRun":true}                 검사만 (확인 창용)
```
응답:
```json
{"ok":true,"pointId":1,"code":"Q1","name":"소입1존","equipId":3,"simulated":true,"address":"R100","dataType":"INT16","scale":1.0,
 "before":845.0,"value":850.0,"raw":850.0,"unitLabel":"℃","svMin":735.0,"svMax":955.0,
 "readBack":850.0,"result":"OK","note":"썼습니다. 현재값 조회에는 1~2초 뒤 반영됩니다"}
```
- `value` 는 화면 단위(℃, %C …). 수집기가 SV 태그의 배율로 원시값(`raw`)을 만듭니다 (예: CP 0.85 → 850).
- `readBack`: 쓴 직후 다시 읽은 값. 다르면 `ok:false`, `result:"MISMATCH"` (PLC 프로그램이 값을 덮어쓴 경우 등).
- 오류: `400` 범위 밖·입력 오류 / `403` 쓰기 꺼짐(plc.setpoint.write) 또는 조회 전용 키 / `409` 수집 중이 아닌 PLC·SV 미수집 / `502` PLC가 거부(엔드 코드) / `503` 통신 끊김 / `504` PLC 응답 없음(8초 — 실제로 쓰였는지 현재값 확인)

`GET /api/v1/params/writes?pointId=1&unit=1&limit=50` — 쓰기 이력 (최근 것부터)
```json
{"count":1,"writes":[{"logId":1,"ts":"2026-12-07 17:15:19","pointId":1,"unitId":1,"equipId":3,"address":"R100","oldValue":845.0,
 "newValue":850.0,"raw":850.0,"readBack":850.0,"result":"OK","message":null,"user":"api:chatbot/홍길동"}]}
```
`result`: OK / MISMATCH / FAIL(통신·거부·시간 초과, `message`에 이유). 검사에서 거부된 요청은 이력에 남지 않습니다(감사 로그에만).

챗봇 백엔드(전달 패키지): `client.writeSetpoint(pointId, value, user, dryRun)`, `client.setpointWrites(...)`,
`POST /api/bigdata/params/{pointId}/sv`, `GET /api/bigdata/params/writes`, 프런트 `writeSetpoint()` (bigdataApi.js).
**권장 흐름: dryRun → "현재 845 → 850 ℃ (PLC 3 R100) 바꿀까요?" 확인 → 실제 쓰기 → readBack 표시.**

### 시뮬레이터에서
- 쓴 값은 시뮬레이터 메모리에 그대로 남습니다(실제 PLC처럼). 시뮬레이터 화면에는 "고정 850"으로 보이고, "원래대로"를 누르면 샘플 값으로 돌아갑니다. 재시작해도 유지됩니다.

### 설정값 허용 범위 (2026-12-07 임시값 — 현장 확인 후 바꾸세요)
| 구분 | 기준 |
|---|---|
| 온도 | 샘플 범위 −100 ~ +100 ℃ (0 미만은 0). 예: 소입1존 735~955, 소입조 0~180 |
| CP | 0.2 ~ 1.4 %C |
| 속도 | 인버터 0~60 Hz (메시벨트로 2026-12-14), 공통연속로 교반기 0~1200 rpm |

- 바꾸는 방법: `POST /api/v1/params {"pointId":1,"svMin":800,"svMax":900}` 또는 시뮬레이터 화면 "편집"의 "설정값 허용 최소/최대".
- 참고: 이전 메시벨트로 래더(2026-12-14 이전)에는 품질용 상·하한 코멘트(R4100~R4127)가 있었습니다. 새 M498 래더에서는 아직 확인하지 않았습니다.

### 실제 PLC에 연결하기 전 체크리스트
1. 임의지정 SV 주소(4장, 공통연속로)를 **현장의 실제 주소로 교체** — 임의 주소에 쓰면 PLC 메모리의 빈 영역을 바꾸게 됩니다.
2. SV 배율 확인 (CP ×0.01/×0.001, 인버터 Hz 등) — 틀리면 10배·1000배 값이 써집니다. **dryRun 의 raw 값으로 먼저 확인.**
3. 설정값 허용 범위(svMin/svMax)를 현장 기준으로.
4. PLC 이더넷 포트의 MC 프로토콜 설정에서 **RUN 중 쓰기 허용**(GX Works "RUN 중 쓰기를 허가")이 켜져 있어야 합니다. 꺼져 있으면 `502 PLC가 쓰기를 거부했습니다`.
5. 처음에는 `plc.setpoint.write=sim` 으로 두고 시뮬레이터로 챗봇 흐름을 확인한 뒤 `all` 로.
