# plc-flow-contract.md 갱신안 (2026-10-23, Python 저장소 작업 결과)

> 방향 논의 채팅에 붙여 넣어, 계약서(`md/plc-flow-contract.md`)와 각 저장소 사본에 반영할 내용을 정하기 위한 초안이다.
> 계약서 본문은 고치지 않았다. 절 번호는 계약서 기준. **[확정 제안]** = 사용자가 고른 것(계약서의 "(제안)"을 "확정"으로 바꿀 것),
> **[발견]** = 실제 시험에서 확인된 사실, **[열림]** = 아직 정할 것.

## 0. 구현 상태 한눈에

| 단계(§7) | 상태 | 위치 |
|---|---|---|
| 1 Python 읽기 모듈 | 완료 · 실제 C#/PLC로 확인 | `ez_bot/app/core/plc_gateway.py`, `app/api/plc.py` |
| 2 관리 화면 + 관리 백엔드 | 완료 · 실제 PLC까지 확인 | 자바 `BotPlcPythonClient`, `POST /bot/adm/plc/ladder/read/Q_S` / 프론트 `PlcLadderPage` |
| 3 챗봇 (칩 → 주소/코멘트 → 후보 → 래더 모달) | 완료 · 프록시 경유 확인, 화면은 사용자 확인 | `ez_bot/app/api/plc_chat.py`, `ez_bot_front/src/components/plc/` |
| 4 판정 → 설명 → 모달 | 완료 (설명은 DB 우선, 없으면 LLM) | `plc_diagnosis_service.py`, `plc_symptom_cache.py` |
| 5 프롬프트 정리 (JSON 전용 호출에서 기본 페르소나 분리) | 완료 — 연관 질문·문맥 분류(JSON), 질문 재작성(한 줄)에 중립 system 프롬프트. 같은 입력 54회 비교로 확인 | `ez_bot/app/api/chat.py` |
| (추가) 일반 채팅의 PLC 질문 | 완료 — "M132 왜 안 켜져?" → 같은 진단 + [⛶ 래더 보기] | `ez_bot/app/core/plc_question.py` |

## §2-0b 7번 — 오류 뒤 복구 [확정 제안]

- 복구에 들어가는 오류 / 들어가지 않는 오류는 §3 ※ 표대로 확정 (D1). 알 수 없는 문구는 복구 쪽.
- 복구 순서: 정리 호출(SM400 하나, 결과 버림) → 대기 3초 → 카나리 확인(SM400 ON, SM401 OFF) → 재개.
  실패·쿨다운이면 정리 호출부터 다시, 대기 2배, 최대 60초. **쿨다운·타임아웃·통신 실패이면 정리 호출을 생략**한다 (D8).
- 복구 확인은 백그라운드 작업이 대기 시간에 맞춰 한다 (값을 자동으로 반복 조회하지는 않음). 요청 없이 10분 지나면 멈추고 다음 요청 때 다시 시작 (D7).
- **같은 PLC로 가는 C# 호출 사이 최소 3초** (`PLC_CALL_GAP_SEC`) — 시험에서 "성공 직후 바로 이어서 요청"이 쿨다운에 걸렸기 때문. 정리 호출만 예외.

## §2-1 요청 규칙 [확정 제안]

- 주소 상한 100 (`PLC_MAX_ADDRESSES`). 관리 백엔드는 100개를 넘으면 앞의 100개만 보내고 `skippedCount`로 알린다 (J4).
- PLC 기종: `bot_adm_plc.instr_set`이 허용 목록(`PLC_ALLOWED_INSTR_SETS`, 기본 `MELSEC_Q`)에 있어야 읽는다. `plcCode` 조회 결과는 60초 캐시 (D12).
- 주소 오류(0xC056, 형식 오류)가 난 주소는 1시간 차단 (D3). "PLC 응답에 값이 없습니다"는 차단하지 않는다.

## §2-3 정규화 [확정 제안 + 확장]

- 복구 대상 오류가 섞인 응답은 "성공"으로 나온 값도 전부 `ok:false, reason:uncertain` + 직전 값(`last`, `lastReadAt`) (D2).
- WORD: `{ok:true, value, judgeable:false}` — 숫자는 보여주되 비교 판정에는 쓰지 않는다 (D5).
- 주소 검증은 번호와 함께 `device` 이름도 확인한다 — 응답에서 확인된 것만: X·Y·M·D, C→`CS`, T→`TS`. 나머지는 번호만.
- 주소별 확장 필드: `reason`(read_failed / address_error / blocked / uncertain / addr_mismatch), `message`(분류된 문구), `last`, `lastReadAt` (D4).
- 응답 최상위 확장: `state`(normal/recovering), `message`, `warnings[]`, (관리 백엔드가 붙임) `skippedCount`.

## §2-4 Python 읽기 API [확정 제안]

- HTTP 상태: 정상·일부 실패 200 / 통신 실패 503 `plc_unreachable` / 복구 중 503 `plc_recovering` / 토큰 불일치 403 /
  잘못된 요청 400 (`bad_request`, `too_many_addresses`, `plc_not_found`, `plc_not_supported`) / 설정 누락 503 `plc_not_configured` / PLC 정보 조회 실패 503 `plc_lookup_failed` (D10).
- 최소 간격 안에 캐시에 없는 주소가 오면 간격이 끝날 때까지 기다렸다가 합쳐서 한 번에 읽는다 (D6) — 호출하는 쪽 타임아웃 20초 이상 필요.

## §3 접근 제어 [확정 제안]

- Python `/api/plc/read`는 **공유 비밀 헤더** `X-EZBOT-Internal-Token`(= `.env` `PLC_INTERNAL_TOKEN`)만 받는다. 비어 있으면 전부 거부 (D9).
  [발견] 내부 주소 제한만으로는 안 된다 — 위젯 Vite 프록시가 `/api` 전체를 Python으로 넘겨서, 인터넷에서 온 요청도 103번 PC에서 온 것으로 보인다.
- 관리 백엔드는 같은 토큰을 `run-backend.bat`의 `PLC_INTERNAL_TOKEN`(환경변수)으로 받고, 로그인 ID를 `X-EZBOT-User`로 보낸다.
- 관리 백엔드 경로는 로그인 + `sidebar.plc_ladder` 권한(읽기/수정/삭제)을 직접 확인한다 (J3). [발견] `/bot/**`에는 서버 쪽 로그인 검사가 따로 없다.
- 챗봇 경로(§8 열린 질문 9 해소): 메인관리자 또는 `sidebar.plc_ladder` 읽기 권한 (K6).
  **[열림]** 위젯의 `user_id`는 위젯 URL 값이라 서버가 검증하지 못한다. 나중에 MES 로그인 계정 정보로 바꿀 예정 — 서명된 토큰 등 방식은 정해야 한다.
  (기존 "설비상태조회"의 값 쓰기 권한도 같은 한계)
- **[열림]** 관리 백엔드의 `/bot/test/login`(비밀번호 없이 아무 ID로 로그인)은 운영 전에 빼야 한다.

## §3 새로고침 정책 [확정 제안]

- 관리 화면: [◉ PLC 값]을 켤 때 한 번, 그 뒤는 [PLC 새로고침]을 누를 때만. **버튼은 누른 뒤 최소 5초(서버 `retryAfterSec`과 5초 중 긴 쪽) 잠금.**
  테스트 테이블을 1초마다 읽던 "● 실시간 값"·"값 바꾸기(테스트)"는 화면에서 제거했다 (자바 경로 `values/Q_S`, `value/save/Q_U`는 남아 있음).
- 챗봇 모달은 **5초마다 자동 갱신** (사용자 결정 — §3 "자동 반복 조회 금지"의 예외, §8 열린 질문 5 해소). 모달에 보이는 주소만,
  앞의 읽기가 끝난 뒤 다음을 예약(겹치지 않음), 서버 `retryAfterSec`이 더 길면 그만큼, 브라우저 탭이 안 보이면 멈춤, [자동 갱신 멈춤] 가능.
  PLC 호출은 Python이 PLC당 5초에 1번으로 묶으므로 여러 사람이 열어도 늘지 않는다.
- 실패 시 버튼은 5초 뒤 풀린다 (§3 "(확인 필요)" 해소).

## §4 흐름 A — 관리 화면 [발견]

- 자바 → Python 호출은 **HTTP/1.1로 고정해야 한다.** JDK HttpClient 기본(HTTP/2)은 `Upgrade: h2c` 헤더를 붙이는데 uvicorn이 이 요청의 본문을 잃는다 (Python이 400 "JSON 객체여야 합니다").
- `BotAdmPlcValueSource`(디바이스당 숫자 하나)로는 실제 PLC 값을 붙이지 않는다 — 카운터·타이머의 접점/현재값, "모름·불확실", 경고를 담을 수 없다. 별도 경로(`ladder/read/Q_S`)로 Python 응답을 그대로 전달한다 (J1).

## §5 흐름 B — 챗봇 [확정 제안]

- 칩: 기존 "🖥️ PLC 입출력 확인이 필요하신가요?"(`chip_key=equipment_status`)를 새 흐름으로 바꿨다. 옛 설비상태조회는 코드만 남김.
- 대화방 설비 → `bot_adm_plc_facility`로 PLC. 여러 대면 고르게 한다 (K1).
- "비슷한 코멘트" = 주소·코멘트 낱말 포함 검색, 최대 20개 (§8 열린 질문 7 해소, K2).
- 한 번에 주소 1개 (§8 열린 질문 6 해소, K3). 모달은 관리 화면 래더 컴포넌트의 사본(K4) — 모양을 고칠 때 두 곳을 같이 고친다.
- 내부 디바이스 코멘트는 `bot_adm_plc_device_comment`(CSV 업로드)에서 (§8 열린 질문 8 해소).
- 모달은 호스트가 띄우는 확대창(`tableType: "plc_io"`). 관리 포털 호스트는 이 창만 크게(96vw·최대 1600px × 92vh).
  **[열림]** MES의 `chatbot-loader.js`는 이 저장소에 없어 크기·동작을 확인하지 못했다.
- 진단은 트리를 DB에서 먼저 모아 **PLC를 한 번만 읽는다** (PLC당 5초에 1번이라 단계마다 읽으면 느려진다).

## §6 판정과 LLM [확정 제안 + 발견]

- 판정 근거 목록은 항상 코드(템플릿)가 만든다. 설명문은 **DB(이상현상 캐시)에 있으면 DB, 없으면 LLM으로 만들어 저장** (사용자 결정).
  판정을 먼저 보여주고 LLM 설명은 뒤이어 붙인다(§6 "(제안)" 확정).
- [발견] 7.8B LLM은 느슨한 프롬프트로 코멘트와 반대 해석("항상 OFF"를 "항상 켜져 있어야 하는"), 지어낸 배경, 판정과 반대 주장("SET 상태 유지")을 만들었다.
  → 해석 금지 프롬프트 + 검증(원인 주소 전부 포함, 해석 표현·반대 주장·없는 주소·숫자 금지) + 주소 표기는 코드가 확정. 걸리면 저장하지 않고 판정 근거만.
- 코멘트가 없는 주소는 답변 전체에서 `주소 (코멘트 없음)`.
- 이상현상 캐시: `ez_bot_mes.bot_adm_plc_symptom_cache` (DDL `ez_bot_web/docs/sql/bot_adm_plc_symptom_cache.sql`).
  행 = PLC + 출력(output_id) + 불일치 조건 조합(현재값 숫자 제외, 코멘트는 해시에 포함). 래더 업로드·다시 파싱·PLC 삭제 때 자바가 그 PLC 행을 지운다.
  관리 화면 [이상현상 설명]에서 보고·고치고(`source=ADMIN`은 LLM이 덮어쓰지 않음)·지운다.

## §8 열린 질문 정리

| 번호 | 상태 |
|---|---|
| C# 1 X/Y 16진수 수정 | 그대로 열림 — 내부 테스트는 `PLC_ADDRESS_CHECK=warn` |
| C# 2 WORD value/raw, 32비트·실수 | 그대로 열림 — WORD는 판정 보류 |
| C# 3 readAt 의미, 응답 시간 | 응답 시간은 측정됨(2-0b 5번). readAt 의미는 열림 |
| C# 4 주소 상한 | 임시 100으로 확정 제안 |
| 5 챗봇 모달 새로고침 | 해소 — 있음, 5초 잠금 |
| 6 주소 개수·표시 방식 | 해소 — 1개, 확대 모달 |
| 7 비슷한 코멘트 범위 | 해소 — 낱말 포함, 20개 |
| 8 내부 디바이스 코멘트 출처 | 해소 — `bot_adm_plc_device_comment` |
| 9 챗봇 권한 | 해소 — `sidebar.plc_ladder` 읽기. 단 위젯 사용자 검증은 열림(위 §3) |
| 10 C# 주소 키 | 확정 — `PLC_API_URL` |
| (새) 위젯 사용자 인증(MES 로그인 연동) | 열림 |
| (새) `/bot/test/login` 제거 시점 | 열림 |
| (새) MES `chatbot-loader.js`의 `plc_io` 모달 크기·동작 | 열림 |
| (새) §7 5단계 — JSON 전용 LLM 호출의 기본 페르소나 분리 | 해소 — 형식이 정해진 호출 3개만. 일반 답변 페르소나(마크다운 지시)는 그대로 열림 |
| (새) 문맥 재작성 다시 켜기(`CONTEXT_REWRITE_ENABLED`, 현재 N) | 열림 — 프롬프트가 고쳐져 켤 수 있는 상태 |

## 설정 키 (Python `.env`)

`PLC_API_URL`, `PLC_INTERNAL_TOKEN`, `PLC_ADDRESS_CHECK`(block|warn), `PLC_API_TIMEOUT_SEC`(5), `PLC_MIN_INTERVAL_SEC`(5), `PLC_CALL_GAP_SEC`(3),
`PLC_RECOVERY_WAIT_SEC`(3), `PLC_RECOVERY_MAX_SEC`(60), `PLC_ADDRESS_BLOCK_SEC`(3600), `PLC_MAX_ADDRESSES`(100), `PLC_ALLOWED_INSTR_SETS`(MELSEC_Q).
관리 백엔드: `PLC_INTERNAL_TOKEN`(같은 값), `EZBOT_PYTHON_URL`(기본 `http://localhost:8000`).
