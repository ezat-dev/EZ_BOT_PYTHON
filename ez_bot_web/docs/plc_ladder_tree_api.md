# PLC 래더 조건트리 조회 — 챗봇 평가 엔진용

디바이스(코일) 하나가 **어떤 조건일 때 켜지고/꺼지는지**를 트리로 돌려주는 API와 데이터 구조, 그리고 지금 래더 조회 화면이 쓰는 판정 규칙을 정리한 문서입니다.
디바이스 검색·현재값 API는 따로 전달됩니다. 이 문서는 **트리 조회**만 다룹니다.

- 실제 응답 샘플: [plc_ladder_samples/](plc_ladder_samples/) (MISSSSSSSSS, plcId=1)
  - `device_M132_depth0.json` — SET/RST, AND/OR/CONTACT/NOT_CONTACT/COMPARE/PULSE, 펄스 접점(edge), 코멘트, expandable이 모두 들어 있는 작은 예
  - `device_M132_depth1.json` — 같은 디바이스를 `depth=1`로 조회(하위 디바이스 트리가 `expansion`에 붙음)
  - `device_M360_NOT.json` — NOT(INV) 노드 예
  - `device_T850_compareFloat.json` — 실수 비교(`compareSize: "E"`, `R356 >= E30`)

---

## 1. API

```
GET /bot/adm/plc/ladder/device/Q_S?plcId={PLC id}&device={디바이스}&depth={0~5}
```

| 파라미터 | 필수 | 설명 |
|---|---|---|
| `plcId` | O | PLC id. 설비 코드로 PLC를 찾으려면 `GET /bot/adm/plc/list/Q_S?facCode=2420M011` → 각 행의 `id` |
| `device` | O | 디바이스 주소(`M132`, `Y20`, `T10` …). 대소문자 무관(서버가 대문자로 바꿈) |
| `depth` | - | 기본 0. 1 이상이면 트리 안의 "다른 곳에서 출력으로도 쓰이는 접점"을 그 깊이까지 미리 펼쳐서 붙여 줌. 최대 5(넘기면 5) |

- 인증: EZ BOT 세션 쿠키(`JSESSIONID`)가 필요합니다. 다른 `/bot/adm/...` API와 같습니다.
- 공통 응답 껍데기: `{ success, code, message, data }`

| 상황 | 응답 |
|---|---|
| 정상 | `success: true`, `data` = DeviceView |
| 래더에 출력으로 없는 디바이스 | `success: true`, `data.outputs = {}` — **오류가 아님** |
| 없는 PLC | HTTP 400, `{"success":false,"code":"INVALID_INPUT","message":"존재하지 않는 PLC입니다: 999"}` |
| device 누락/빈 값 | HTTP 400, `code: "INVALID_INPUT"` |

---

## 2. 응답 구조

```
DeviceView
├─ device     : "M132"
├─ comment    : "승온 정지" | null          ← 디바이스 코멘트
└─ outputs    : { "SET": [OutputView…], "RST": [OutputView…], … }   ← 있는 종류만 키가 생김

OutputView                                   ← 출력 명령 하나 = 렁 하나
├─ outputId, categoryId
├─ categoryCode : "DATA"                     ← 분류(래더 파일 단위: AUTO/MAIN/ALARM/DATA …)
├─ categoryName : "03_DATA.csv"
├─ section      : "[Title](미사용)분당승온/강온" | null   ← 렁 설명(래더의 Title/Note)
├─ startStepNo, endStepNo                    ← 렁의 Step 범위(endStepNo = 출력 명령 위치)
├─ incomplete   : false                      ← true면 사전에 없는 명령이 렁에 있어 조건이 빠졌을 수 있음
└─ tree         : NodeView                   ← 조건 트리 루트

NodeView
├─ id           : DB 노드 id
├─ type         : AND | OR | CONTACT | NOT_CONTACT | COMPARE | NOT | PULSE
├─ device       : 접점 디바이스 / 비교의 왼쪽(S1)         (AND/OR/NOT/PULSE는 null)
├─ compareOp    : "=" "<>" ">" "<" ">=" "<="              (COMPARE만)
├─ compareSize  : "W" | "D" | "E" | "$"                   (COMPARE만, 4-1 참고)
├─ constValue   : 비교의 오른쪽(S2) — 상수(K100, H1F, E1.5) 또는 디바이스(D1000)  (COMPARE만)
├─ edge         : "RISING" | "FALLING" | null             (펄스 접점, PULSE)
├─ comment      : device의 코멘트 | null
├─ constComment : constValue가 디바이스면 그 코멘트 | null
├─ expandable   : 접점 디바이스가 이 PLC에서 출력으로도 쓰이면 true → 그 디바이스로 다시 조회하면 하위 조건이 나옴
├─ expansion    : DeviceView | null                       (depth>0일 때만, 3번 참고)
└─ children     : [NodeView…]                             (순서 있음)
```

### 2-1. 출력 종류 (`outputs`의 키)

키 순서는 항상 `OUT, SET, RST, FF, PLS, PLF`입니다(있는 것만).

| 키 | 래더 명령 | 의미 |
|---|---|---|
| `OUT` | OUT | 조건이 참인 동안 ON, 거짓이면 OFF |
| `SET` | SET | 조건이 참이 되면 ON으로 **유지**(래치) |
| `RST` | RST | 조건이 참이 되면 OFF(SET 해제, 타이머/카운터 리셋) |
| `FF` | FF | 조건이 참이 될 때마다 ON/OFF 반전 |
| `PLS` | PLS | 조건이 OFF→ON 되는 순간 1스캔만 ON |
| `PLF` | PLF | 조건이 ON→OFF 되는 순간 1스캔만 ON |

한 종류 안의 목록 순서: 분류 정렬순서 → 분류 코드 → `endStepNo` 순입니다. 같은 디바이스의 OUT이 여러 개면(이중 코일) 여러 개 그대로 옵니다.

### 2-2. 노드 종류

| type | children | 쓰는 필드 | 래더 명령 예 |
|---|---|---|---|
| `AND` | 2개 이상(현재 파서는 항상 2개) | – | 직렬 연결, ANB |
| `OR` | 2개 이상(현재 파서는 항상 2개) | – | 병렬 연결, ORB |
| `CONTACT` | 없음 | device, edge | a접점 LD/AND/OR, 펄스 접점 LDP/ANDP/LDF … |
| `NOT_CONTACT` | 없음 | device, edge | b접점 LDI/ANI/ORI |
| `COMPARE` | 없음 | device(S1), compareOp, compareSize, constValue(S2) | LD= / AND> / ORD<> / ANDE< … |
| `NOT` | 1개 | – | INV(연산 결과 반전) |
| `PULSE` | 1개 | edge | MEP(RISING) / MEF(FALLING) |

- AND/OR는 이진 트리로 중첩되어 옵니다. `AND(AND(a,b),c)`는 `a AND b AND c`와 같으므로 평가할 때 그대로 재귀하면 됩니다. 화면은 표시할 때만 같은 연산자를 한 단계로 펼칩니다.
- COMPARE는 미쓰비시 표기대로 **`device compareOp constValue`** 입니다. 예: `AND> R400 D1000` → `R400 > D1000`.
- `compareSize`는 명령의 크기 표시입니다.

  | compareSize | 명령 예 | 뜻 |
  |---|---|---|
  | `W` | `LD=` `AND>` `OR<=` | 16비트 정수(워드) — 가장 흔함 |
  | `D` | `LDD=` `ANDD<>` | 32비트 정수(더블워드) — 디바이스 2개(D10·D11)를 한 값으로 |
  | `E` | `LDE<` `ANDE>=` | 실수(32비트 부동소수점) — 디바이스 2개를 실수 하나로 |
  | `$` | `LD$=` `AND$<>` | 문자열 비교 |
- MC/MCR(마스터 컨트롤) 조건은 파서가 해당 구간의 모든 출력 트리에 AND로 이미 붙여 두었습니다. 따로 처리할 필요가 없습니다.

### 2-3. 작은 예 (M132, 실제 응답을 줄임)

```json
{
  "device": "M132",
  "comment": "승온 정지",
  "outputs": {
    "SET": [{
      "categoryCode": "DATA", "section": "[Title](미사용)분당승온/강온",
      "startStepNo": 1017, "endStepNo": 1065, "incomplete": false,
      "tree": { "type": "AND", "children": [
        { "type": "AND", "children": [
          { "type": "AND", "children": [
            { "type": "CONTACT", "device": "SM401", "comment": "항상 OFF" },
            { "type": "CONTACT", "device": "M130", "comment": "분당 승온 시작", "expandable": true }
          ]},
          { "type": "CONTACT", "device": "T10", "expandable": true }
        ]},
        { "type": "COMPARE", "device": "R400", "compareOp": ">", "compareSize": "W", "constValue": "D1000", "comment": "현재 온도" }
      ]}
    }],
    "RST": [ … ]
  }
}
```

뜻: `SM401 AND M130 AND T10 AND (R400 > D1000)`이 참이 되면 M132를 SET.

---

## 3. 하위 디바이스 펼치기 (`expandable` / `expansion`)

- `expandable: true`: CONTACT/NOT_CONTACT의 `device`가 이 PLC의 다른 렁에서 **출력(코일)으로도 쓰인다**는 뜻입니다. 그 디바이스를 다시 조회하면 "그 접점은 언제 켜지나"가 나옵니다.
- `depth=N`으로 조회하면 서버가 N단계까지 미리 조회해 `expansion`(DeviceView, 구조는 위와 같음)에 붙여 줍니다.
  - 펼치는 대상은 `expandable`인 접점만입니다. COMPARE의 디바이스는 펼치지 않습니다.
  - **순환 방지**: 이미 펼쳐 온 경로에 있는 디바이스는 `expandable: true`여도 `expansion: null`입니다(예: M131 → M130 → M131).
  - 응답이 빠르게 커집니다. M132는 depth 0일 때 9KB, depth 1일 때 61KB입니다. 챗봇은 `depth=0`으로 받고 필요한 접점만 다시 조회하는 쪽을 권합니다.

---

## 4. 판정 규칙 (지금 래더 조회 화면 기준)

화면(`frontend/src/components/bot/plc/LadderDiagram.jsx`의 `evaluate`)은 **3값 논리**를 씁니다. 결과는 `true`(성립) / `false`(불성립) / `null`(판정 불가: 값 없음, 펄스 등)입니다.

### 4-1. 값 해석

현재값 API 응답 `{"M302": 1, "R712": 350}`(값이 없는 디바이스는 키가 없음)을 이렇게 씁니다.

- **비트로 볼 때**(접점): 값이 있으면 `값 != 0` → ON. 키가 없으면 `null`.
- **수로 볼 때**(비교):
  - 상수면 직접 계산합니다. `K-?숫자` → 10진, `H[0-9A-F]+` → 16진, `E-?숫자` → 실수.
    판별 정규식: `^(K-?\d+|H[0-9A-F]+|E-?[\d.]+)$` (대소문자 무시)
  - 상수가 아니면 디바이스로 보고 현재값을 씁니다. 키가 없으면 `null`.
- 값을 받아 올 디바이스 목록: 트리의 모든 `device`와 `constValue` 중 상수가 아닌 것입니다.
- **`compareSize`에 따른 값**: 화면은 `D`·`E`도 현재값 API가 준 숫자를 그대로 씁니다(테스트 테이블은 디바이스마다 값 하나).
  실제 PLC 값을 붙일 때는 아래처럼 읽어야 맞습니다.
  - `W`: 그 디바이스 한 워드(부호 있는 16비트)
  - `D`: 그 디바이스와 다음 번호 디바이스 두 워드(하위·상위)를 부호 있는 32비트로. 예: `D10` → D10·D11
  - `E`: 같은 두 워드를 IEEE754 단정도 실수로. 상수 `E30`은 그대로 30.0
  - `$`: 문자열 — **숫자로 판정하지 않습니다**(결과 null)
  - `K8M701`처럼 `K숫자` 뒤에 비트 디바이스가 붙은 것은 상수가 아니라 **자리 지정**입니다(M701부터 4비트×8 = 32비트를 한 값으로).
    지금 MISSSSSSSSS(MAIN/ALARM/DATA)에는 없지만 다른 PLC 래더에는 나올 수 있습니다.
    위 상수 정규식에 걸리지 않아 디바이스로 취급되며, 현재값 API에 그 키가 없으면 null입니다.

### 4-2. 노드별 규칙

| type | 결과 |
|---|---|
| `CONTACT` | `edge`가 있으면 **null**(펄스는 "바뀌는 순간"이라 현재값 한 번으로 판정 안 함). 아니면 ON이면 true |
| `NOT_CONTACT` | `edge`가 있으면 null. 아니면 ON이면 false, OFF면 true |
| `COMPARE` | `compareSize`가 `$`면 null. 아니면 양쪽 수가 다 있을 때 `a op b`, 하나라도 없으면 null. `=`/`<>`는 숫자 같음/다름 |
| `AND` | 자식 중 false가 하나라도 있으면 **false**. 모두 true면 true. 그 외 null |
| `OR` | 자식 중 true가 하나라도 있으면 **true**. 모두 false면 false. 그 외 null |
| `NOT` | 자식이 null이면 null, 아니면 반대 |
| `PULSE` | 항상 null |

AND의 false와 OR의 true는 다른 자식이 null이어도 확정됩니다. 그래서 "값을 모르는 접점이 있어도 이 조건 때문에 안 켜진다"를 말할 수 있습니다.

### 4-3. 출력 종류별로 결과를 읽는 법

화면은 출력마다 "조건 성립/불성립"만 표시합니다. 코일의 실제 상태는 그 디바이스의 현재값으로 따로 봅니다. 챗봇 답변을 만들 때 아래처럼 읽으면 됩니다.

| 출력 | 트리 결과의 의미 |
|---|---|
| OUT | 트리 결과 = 코일이 지금 켜져야 하는지. 현재값과 다르면 다른 렁(이중 코일)이나 스캔 순서를 의심 |
| SET / RST | 조건이 **지금** 참인지일 뿐입니다. 현재 ON/OFF는 래치라서 마지막으로 성립한 SET/RST가 정합니다. 현재값과 같이 봐야 합니다 |
| FF / PLS / PLF | 에지로 동작하므로 현재값 한 번으로는 "왜 지금 이 상태인지"를 단정할 수 없습니다. 조건만 설명하는 걸 권합니다 |

`incomplete: true`인 출력은 조건 일부가 빠졌을 수 있습니다. 답변에 "조건이 불완전할 수 있음"을 붙여 주세요(지금 MISSSSSSSSS에는 해당 출력이 없습니다).

---

## 5. 알아 둘 제약

1. **비교 크기(`compareSize`)는 2026-10-06부터 저장합니다.** 그 전에 파싱한 PLC는 `null`일 수 있으니, [PLC·래더 업로드] 화면에서 [전체 다시 파싱]을 하면 채워집니다(MISSSSSSSSS는 다시 파싱함: W 102개, E 4개 — 32비트·문자열 비교는 없음). `null`은 `W`로 보면 됩니다.
2. **특수 릴레이**(`SM400` 항상 ON, `SM401` 항상 OFF 등)는 현재값 테이블에 넣지 않으면 null이 됩니다. 화면도 지금은 따로 처리하지 않습니다. 엔진에서 고정값으로 넣어 두는 것을 권합니다.
3. 타이머·카운터 접점(`T10`, `C5`)도 일반 비트처럼 현재값 `!= 0`으로 봅니다. 접점 값은 "시간 도달" 비트입니다.
4. 출력 목록의 순서는 분류 정렬 → Step 순이며, PLC의 실제 실행(스캔) 순서와 같다고 보장하지 않습니다.
5. 사용 중(use_yn='Y')인 분류의 출력만 나옵니다.
