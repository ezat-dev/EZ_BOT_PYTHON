# EZ BOT (이지봇) — Python 백엔드 프로젝트 안내

> 초안입니다. 아는 범위만 적었고, `(확인 필요)` 표시는 Claude Code가 코드를 직접 보고 채워 주세요.
> 방향·설계 논의와 요약은 사용자가 별도 채팅(Claude 웹/앱)에서 합니다. 여기서는 **코드 수정과 검증**을 맡습니다.

## 1. 한눈에

- **무엇**: 폐쇄망 제조현장(MES)용 챗봇 플랫폼. 이 프로젝트는 그중 **Python FastAPI 백엔드**(LLM 호출, RAG, DB 조회, SCADA 연동).
- **전체 구성**
  - Java Spring MVC 관리 포털 — 192.168.1.101:4040
  - Python FastAPI (이 프로젝트) — 192.168.1.103:8082 (2026-11-05 8000→8082, 8000은 창고재고 서버 인증서 안내 페이지가 씀), Ollama(LLM), ChromaDB(FAQ/매뉴얼 검색)
  - 프론트 채팅 위젯 — Vite(`ez_bot_front`, 5173), `ChatWidget.jsx` + `chatbot-loader.js`
- **DB**: MariaDB. `ez_bot_mes`(192.168.1.19) / `ez_scada`는 서버마다 따로 있음(192.168.1.19, 192.168.1.45, 로컬 192.168.1.101 테스트).
- **외부 접속**: ezat.iptime.org (4040→4040, 1035→5173, 1038→8082)
- **포트 전환 예정** (`md/plc-flow-contract.md` 기준, 103번 PC): Python 운영 6010 / 개발 6011, 위젯 6020/6021, 관리 백엔드(`ez_bot_web/backend`) 6030/6031, 관리 프론트(`ez_bot_web/frontend`) 6040/6041.
  기준 파일은 `ez_bot_master/config/ezbot-ports.properties`로 되어 있으나 **2026-10-22 현재 `config` 폴더가 없다.** 전환 전까지는 기존 포트(8082, 5173)를 쓴다.
- **PLC·래더 작업의 기준 문서**: `ez_bot_master/md/plc-flow-contract.md`. 그 문서의 **(제안)·(확인 필요)** 항목은 코드로 먼저 구현하지 말고 사용자에게 확인한다.
- **언어**: 코드 주석·사용자 대화·답변 문구는 한국어. 기존 주석 스타일(✅ / ⚠️ 로 이유와 주의점을 적음)을 따릅니다.

## 2. 폴더 구조 (아는 범위 — 전체는 직접 확인해서 보완)

```
ez_bot/
├─ app/
│  ├─ main.py                 라우터 등록
│  ├─ api/chat.py             채팅 라우팅 (/api/chat/...). 단계: 매뉴얼목록→키워드→FAQ→DB→RAG→종합답변
│  ├─ api/files.py            매뉴얼 업로드/삭제 (알람 매뉴얼 캐시 무효화 포함)
│  ├─ api/plc.py              POST /api/plc/read — 관리 백엔드 전용(내부 토큰), plc_gateway 호출만 함
│  └─ core/
│     ├─ db_query.py          execute_query / execute_write (ez_bot_mes 쪽), DB 질문 처리
│     ├─ rag.py, ollama.py    검색·LLM 호출·답변 다듬기
│     ├─ scada_status.py      설비상태조회(PLC 입출력 칩) — 아래 4번 참고
│     ├─ permissions.py       is_main_admin / has_permission
│     ├─ ladder_eval.py       PLC 래더 조건 평가 엔진 (순수 로직, 5번 참고)
│     ├─ ladder_diagnosis.py  래더 진단 + 답변 템플릿
│     ├─ plc_gateway.py       PLC 값 읽기의 유일한 관문 (C# 호출·캐시·복구) — 10-2번 참고
│     └─ test_*.py            단위 테스트
└─ venv/
```

## 3. 실행·테스트

- 테스트는 **`app` 폴더가 보이는 위치(`ez_bot` 폴더)에서** 실행: `python -m unittest app.core.test_파일명`
  (다른 위치에서 하면 `ModuleNotFoundError: No module named 'app'`)
- 서버 실행(103번 PC): `venv` 활성화 후 `uvicorn app.main:app --host 0.0.0.0 --port 8082` (운영 서버는 `--reload` 없이)
- Python 3.14 가상환경(`ez_bot\venv`). 명령은 항상 venv 안에서 실행한다.
- `.env`에서 확인된 키 이름(값은 적지 않음): `DATABASE_URL`(ez_bot_mes), 설비별 SCADA DB용 변수(`bot_adm_scada_source.db_env_key`가 가리킴),
  `FAQ_THRESHOLD_HIGH`, `FAQ_THRESHOLD_LOW`, `FAQ_SCORE_THRESHOLD`, `CANDIDATE_MAX`, `RAG_THRESHOLD_HIGH`, `RAG_THRESHOLD_LOW`,
  `FEEDBACK_START_DATE`, `FEEDBACK_DAYS`. 그 외 전체 목록 (2026-10-19 코드·`.env` 키 이름 대조):
  - `.env`에 있는 키(11개): 위 항목 + `SCADA_DREAMSTEEL_DATABASE_URL`(설비별 SCADA DB — `db_env_key`가 가리키는 예), `RAG_SCORE_THRESHOLD`
  - ⚠️ `.env`에 있지만 코드에서 읽지 않음: `RAG_SCORE_THRESHOLD` (코드는 `RAG_THRESHOLD_HIGH/LOW` 사용)
  - 코드에서 읽지만 `.env`에 없음(기본값 사용): `CHROMA_PATH`(기본 `./chroma_db`, `rag.py`), `RAG_THRESHOLD_MANUAL`(기본 0.25, 부품매뉴얼 검색, `rag.py`), `RAG_MANUAL_GROUNDING_MIN`(기본 0.5, 매뉴얼 답변 근거 검사, `rag.py`)
  - 동적으로 읽는 키: `scada_status.py`의 `os.getenv(source["db_env_key"])` — 설비별 SCADA DB 키 이름은 `bot_adm_scada_source.db_env_key` 값에 따라 달라짐
  - PLC 값 읽기(`plc_gateway.py`, 2026-10-23 추가 — **아직 `.env`에 없음, 넣어야 동작**):
    `PLC_API_URL`(C# 기본 주소, 경로 없음 — 없으면 읽기 거부), `PLC_INTERNAL_TOKEN`(관리 백엔드와 나눠 갖는 비밀 — 없으면 `/api/plc/read` 전부 거부),
    `PLC_ADDRESS_CHECK`(`block` 기본 / 내부 테스트 서버만 `warn`), `PLC_API_TIMEOUT_SEC`(5), `PLC_MIN_INTERVAL_SEC`(5), `PLC_CALL_GAP_SEC`(3),
    `PLC_RECOVERY_WAIT_SEC`(3), `PLC_RECOVERY_MAX_SEC`(60), `PLC_ADDRESS_BLOCK_SEC`(3600), `PLC_MAX_ADDRESSES`(100), `PLC_ALLOWED_INSTR_SETS`(`MELSEC_Q`, 쉼표 구분)
  - Ollama 주소는 `.env`에 없음 → `ollama` 라이브러리 기본값(`OLLAMA_HOST` 미설정 시 localhost:11434). 모델명은 코드에 고정: LLM `exaone3.5:7.8b`(`ollama.py`), 임베딩 `bge-m3`(`rag.py`, `faq.py`)
- mock SCADA 서버(별도 프로젝트): `D:\Dev\Python\scada_test\mock_scada_server.py`
  `uvicorn mock_scada_server:app --host 0.0.0.0 --port 5050` — 192.168.1.101에서 실행, `.env`의 `MOCK_SCADA_DATABASE_URL` 사용

## 4-1. PLC 입출력 칩 — 새 래더 진단 흐름 (2026-10-23)

- 질문영역의 "🖥️ PLC 입출력 확인이 필요하신가요?" 칩(`chip_key=equipment_status`, DB `bot_adm_chip_quick`)은 **새 흐름으로 간다**
  (위젯 `ChatWidget.jsx` `startPlcIo`). 아래 4번의 옛 설비상태조회(`startEquipmentStatusLookup`)는 코드만 남아 있다.
- 흐름: 칩 → (PLC 여러 대면 선택) → 주소/코멘트 입력(질문영역을 바꾸기 전까지 계속 검색) → 후보 버튼 → 확대 모달(`tableType: "plc_io"`, `ez_bot_front/src/components/plc/PlcIoModal.jsx`)
- 경로: `app/api/plc_chat.py` (`/api/chat/plc/plcs|search|diagnose|explain|device|refresh`). 권한 `sidebar.plc_ladder` 읽기.
  ⚠️ `user_id` 는 위젯 URL 값이라 서버가 검증하지 못한다 — 나중에 MES 로그인 계정으로 바뀔 예정(`plc_chat._context` 한 곳만 고치면 됨).
- 래더 컴포넌트는 관리 화면 것을 옮긴 사본(`ez_bot_front/src/components/plc/LadderDiagram.jsx`, `plcLadder.css`) — 모양을 고칠 때 두 곳을 같이 고친다.
- 챗봇 모달은 **5초마다 자동 갱신**(사용자 요청, 탭이 안 보이면 멈춤, [자동 갱신 멈춤] 가능). 관리 화면은 [PLC 새로고침]을 누를 때만.
- **일반 채팅의 PLC 질문**(`app/core/plc_question.py`, `chat()` 맨 앞): "M132 왜 안 켜져?"처럼 주소 + 의도 낱말 + 이 설비 PLC 래더/코멘트에 있는 주소일 때만
  같은 진단으로 답하고 [⛶ 래더 보기]를 붙인다. 아니면 원래 채팅 단계로 간다. 위젯이 `/api/chat`에 `user_id`를 보낸다(권한 확인용).
- **주소 설명**(2026-11-01): 진단 낱말 없이 "X20 뭐야? / M302 역할"이면 PLC 값을 읽지 않고 DB만으로 답한다(LLM 없음) —
  코멘트·종류(입력/출력/내부 릴레이…)·이 주소를 켜고 끄는 래더·이 주소를 조건으로 쓰는 출력(`LadderDb.device_usage`). 권한은 진단과 같다.
- **I/O 도면 질문**(2026-11-01, `chat.is_io_doc_query`): "어느 입력/출력, 입력 주소, 단자, 결선, I/O 도면"이면 알람·온도 DB와
  문맥 보강을 건너뛰고 문서 검색으로 간다("이상 신호" 낱말에 알람 DB가 걸려 엉뚱한 알람을 답하던 문제).
- **예시 데이터**(2026-11-01): 등록 PLC(MISSSSSSSSS, 침탄로 6호 2420M011)에 볼트 열처리 기준 예시 코멘트 639건, 문서종류 `I/O도면` 추가,
  예시 I/O 도면 PDF(설비 전용) 등록. 원본·생성 스크립트·기존 코멘트 백업은 `ez_bot_master/sample/침탄로6호_PLC/`.
  도면 PDF는 표만 있으면 LLM이 주소를 잘못 읽어(3존 OTC를 X3으로) 주소마다 한 문장으로 쓴 쪽을 붙였다.
- **I/O도면 관리 / 설비별 PLC**(2026-11-09, 관리 웹): I/O도면은 PLC에 묶는다 — `uploaded_files.doc_type='I/O도면'`, `ref_id=bot_adm_plc.id`.
  대상 설비(`bot_adm_file_facility`)는 그 PLC의 설비 연결을 따라가고, 관리 백엔드가 연결이 바뀔 때마다 다시 맞춘다
  (BotAdmPlcMapper `deleteIoDocFacilities`/`insertIoDocFacilities`). 챗봇 쪽 코드는 바뀐 것 없음.
  `bot_adm_plc_facility.sort_order`는 "그 설비 안에서 PLC 순서"(= `plcs_for_facility` 순서) — 기준관리 > 설비별 PLC에서 정한다.
  I/O도면이 남은 PLC는 삭제가 막힌다. 설비별 PLC관리의 [통신 PLC] 탭은 `ez_scada.tb_plc` 목록 + 관리 서버에서 IP:포트
  TCP 접속 테스트(값은 안 읽음, BotPlcCommService) + C# `/api/plc/status-all` 게이트웨이 상태. 권한 키 `sidebar.mst_plc_facility`, `sidebar.plc_io_doc`
  (SQL: `ez_bot_web/docs/sql/bot_plc_io_doc_and_facility_plc.sql`). ⚠️ Python `/files`는 여전히 권한 확인이 없다(MES 로그인 연동 때).

## 4. 설비상태조회 / PLC 입출력 칩 (기존 방식, 이미 동작 확인됨 — 칩은 2026-10-23부터 4-1번으로 감)

- 챗봇 → mock 서버(101:5050) → DB 테이블. **값 읽기/쓰기는 PLC가 아니라 DB 테이블.**
- 설비별 설정: `ez_bot_mes.bot_adm_scada_source`(접속 주소, `db_env_key`), `bot_adm_scada_mapping`(폴더 매핑).
- 테스트 설비: **2420M011 (침탄6호)**, 데이터는 `동우당진_침탄6호_입출력코멘트.xlsx` 기준.
  - 엑셀 입출력: `ez_scada.tb_test_plc_folders`(9001=입력 X, 9002=출력 Y) / `tb_test_plc_folders_tags` / `tb_test_plc_tag_value`
  - 옛 폴더(D 등): `ez_scada.folders_tags` + mock의 `tag_values`(태그 **이름** 기준)
- `scada_status.py` 상단 설정값
  - `TEST_LIST_MODE`: `"commented"`(코멘트 있는 것만, 현재) / `"first"` / `"all"` — 조회 모달에만 적용
  - `TEST_FOLDERS_FIRST = True`: 엑셀 탭(입력→출력)을 앞, 옛 폴더를 뒤에
  - poll_base_url이 `db://`로 시작하는 설비는 mock 없이 DB 직접 읽기/쓰기(선택 사항)
- 자유 입력(예: "X0E 값 보여줘")은 위젯에서 **한 번 입력하면 모드가 꺼지는 방식**(칩 → "예"를 매번 다시 눌러야 함). 지금은 그대로 두기로 함.
- 같은 코멘트가 여러 주소에 있으면(예: 유조 입구문폐 = X47, X0A8, Y0C6) **임의로 하나를 고르지 말고 후보를 보여주고 되묻는다.** 쓰기는 후보가 1개일 때만.
- 비트(X/Y)에 0/1이 아닌 값을 쓰는 건 거부한다. 서버가 `success:false`를 돌려주면 성공으로 처리하지 않고 그 메시지를 보여준다.

## 5. PLC 래더 조건 진단 (신규용 — 엔진만 완성, 챗봇 연결은 보류)

- `ladder_eval.py`: 3값 논리(참/거짓/모름), 값이 없는 접점을 OFF로 단정하지 않는다. SM400=ON, SM401=OFF 고정.
- `ladder_diagnosis.py`: 꺼진 내부릴레이를 따라가며 원인 수집. **판정 근거 목록은 항상 템플릿**(PLC 조건을 자신 있게 틀리게 말하면 위험하므로).
- 이상현상 설명(2026-10-23): `plc_symptom_cache.py` — 출력별 "불일치 조건 조합"을 키로 **DB(`bot_adm_plc_symptom_cache`)에 있으면 DB, 없으면 LLM으로 만들어 저장**.
  ⚠️ 실제 시험에서 LLM이 코멘트와 반대 해석·지어낸 배경·판정과 반대 주장("SET 상태 유지")을 만들었다 → 해석 금지 프롬프트 +
  검증(원인 주소 전부 포함, 해석 표현·반대 주장 금지, 없는 주소·숫자 금지) + 주소 표기는 코드가 확정(`normalize_names`).
  검증에 걸리면 저장하지 않고 판정 근거만 보인다. 래더 업로드·다시 파싱·PLC 삭제 때 자바가 그 PLC 행을 지운다.
  관리 화면(2026-10-23): 관리 포털 "PLC 래더 조회" → [이상현상 설명] (자바 `/bot/adm/plc/symptom/*`, 로그인 + `sidebar.plc_ladder` 읽기/수정/삭제 권한).
  관리자가 고친 설명은 `source=ADMIN` — Python 저장(`SymptomCacheStore.save`)이 덮어쓰지 않는다.
- 진단 한 번 = `plc_diagnosis_service.diagnose_device`: 트리를 DB에서 먼저 모아 **PLC는 한 번만 읽는다**(게이트웨이가 PLC당 5초에 1번이라). 래더 DB 조회는 `plc_ladder_db.py`(읽기 전용).
- 코멘트가 없는 주소는 답변 전체에서 `주소 (코멘트 없음)`으로 표시한다(`ladder_eval.name_of`).
- 읽기 전용: 값 쓰기 계열 API는 래더 진단에서 절대 호출하지 않는다.
- 데이터는 자바 쪽 `bot_adm_plc_*` 테이블(파싱된 래더) / 현재값 API. 기존 `ladder_source_db.py` 는 **옛 테이블 구조 기준이라 쓰지 않는다.**
  ⚠️ `ladder_source_db.py`는 2026-10-22 기준 이 저장소에 없다 — 래더 DB 조회 모듈은 새 구조(`bot_adm_plc_*` 실제 DDL)에 맞춰 새로 만든다.
- 확정(2026-10-22, `md/plc-flow-contract.md`): **PLC 값 읽기의 관문은 Python.** 자바 관리 백엔드는 로그인·권한 확인 후 Python에 요청만 전달하고,
  Python이 래더·코멘트를 DB에서 읽기 전용으로 직접 조회한다 → 기존 "서버 간 인증 방식" 보류 항목은 해소됨.
- 보류 중: 32/실수 비교(compareSize) 처리, WORD `value`/`raw` 의미(확인 전까지 WORD는 판정 불가).
- 결정(2026-10-23): `/api/plc/read` 접근 제어는 **공유 비밀 헤더**(`X-EZBOT-Internal-Token`). 내부 주소 제한만으로는 안 된다 —
  위젯 Vite 프록시가 `/api` 전체를 넘겨서 인터넷에서 온 요청도 103번 PC에서 온 것으로 보인다.

## 6. 작업 규칙 (중요)

1. **큰 변경은 계획부터** 보여주고 사용자가 OK 하면 시작한다. 한 번에 여러 화면/파일을 바꾸지 않는다.
2. **기존 동작은 바꾸지 않는다.** 바꾸면 이유와 영향을 적는다. 가능하면 변경 전/후 결과를 같은 입력으로 비교해 회귀가 없음을 보인다.
3. **파일을 덮어쓰기 전에 현재 내용과 차이를 확인**한다 (사용자가 직접 고친 부분이 있을 수 있음).
4. 운영 설정 테이블(`bot_adm_scada_source`, `bot_adm_scada_mapping` 등)은 **직접 UPDATE/DELETE 하지 말고 SQL을 안내**한다. 되돌리는 방법을 함께 적는다.
5. 접속정보·비밀번호는 `.env`에만 둔다. `.env` 내용을 출력하거나 코드/문서에 옮기지 않는다.
6. LLM 프롬프트 원칙(기존 `chat.py`와 동일): 제공된 내용만 사용, 추측·창작 금지, 마크다운 기호 금지, 한국어, 출처 표시 안 함.
7. 작업이 끝나면 **무엇을 바꿨는지 / 어떻게 검증했는지 / 남은 것·확인할 것**을 짧게 요약한다 (사용자가 방향 논의 채팅에 붙여 넣음).
8. 검증하지 못한 부분(실제 DB, 실제 PLC, 화면)은 **검증하지 못했다고 분명히 적는다.**
9. **운영 서버(uvicorn, 8082번)를 직접 시작·종료·재시작하지 않는다.** 사용자가 직접 한다. 테스트가 필요하면 단위 테스트를 돌리거나
   다른 포트(예: 8001)에서 `--reload` 없이 띄운다. (이유: 서버가 두 벌 떠서 8000번(당시)이 막혔던 적이 있음 — 7번 참고)
10. 파일을 수정하면 `--reload` 로 떠 있는 서버가 자동 재시작될 수 있다. 수정 전에 그 점을 사용자에게 알린다.

## 7. 겪었던 함정

- `ez_scada`라는 DB 이름이 서버마다 있다. `scada_status.py`는 `ez_scada.테이블`로 고정 참조하므로 테스트 DB 이름도 `ez_scada`여야 한다.
- mock의 `tag_values` 조인은 `tag_name`에 **인덱스가 없거나 정렬(collation)이 다르면** 태그 1,000개에 3~5초 걸려 챗봇이 3초 타임아웃으로 포기한다(정상은 수 ms). mock 시작 로그가 이를 점검해 알려준다.
- 한글이 든 파일은 UTF-8(BOM 가능성 → `utf-8-sig`)로 읽는다. 윈도우 콘솔 출력은 `errors="replace"`로.
- 기존 자유 입력 코드는 숫자를 전부 지워서 `M300`, `1존 SV`처럼 숫자가 든 주소/이름을 못 찾았고 쓸 값을 첫 숫자로 읽었다 → 수정됨(`scada_status.py`). 되돌리지 말 것.

- **8000번이 응답하지 않는데 시작 로그는 정상**이었던 적이 있다: 전날 시작한 uvicorn(실행기+`--reload` 감시+서버 프로세스)이 포트를 잡은 채 응답을 못 하고(`CloseWait` 100개 이상 누적),
  오늘 새로 띄운 서버는 오류 없이 시작됐지만 요청이 오지 않아 로그가 비어 있었다. Windows는 같은 포트에 두 번째 서버가 붙는 것을 막지 않는다.
  확인: `Get-NetTCPConnection -LocalPort 8000` / `Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'uvicorn' }`, 정리: `taskkill /PID <실행기 PID> /T /F`.
- 위젯은 `API_URL=""` 이라 채팅창 안의 `/api/…` 는 Vite 프록시가 Python으로 넘기지만, **로더(`chatbot-loader.js`)는 브라우저에서 `pythonUrl`(기본 `ezat.iptime.org:1038`)로 직접** 요청한다. 두 경로를 구분해서 볼 것.

## 8. 보류·미결정 (결정되면 이 파일을 갱신)

- 래더 진단의 챗봇 연결 방식(위 5번)
- 위젯: 자유 입력 예시 문구를 데이터에 맞게 바꿀지 / 조회 모드를 유지할지
- 신규 MES(자바+리액트, `ez_mate`)로의 포팅 — EZ BOT 관리 기능을 템플릿에 포함시켜 고객사별로 복제 배포하는 방향

## 9. LLM 프롬프트 (이 프로젝트의 핵심)

- 알려진 프롬프트 위치(`chat.py`): `rewrite_question_with_context`(대화방 문맥으로 질문 재작성), `classify_context_needs`(온도/알람 데이터 필요 여부 — **JSON만 반환**),
  `generate_suggestions`(연관 질문 3개 — **JSON 배열만 반환**), `generate_combined_answer`(FAQ+매뉴얼+DB 종합 — 제공된 문장을 그대로 조합, 재해석 금지).
- 전체 프롬프트 위치 (2026-10-19 확인. LLM 호출은 모두 `app/core/ollama.py`의 `chat_with_ollama` / `refine_answer`를 거침)

  | 파일 | 함수 | 역할 | 출력 형식 / 호출되는 곳 |
  |---|---|---|---|
  | `core/ollama.py` | `chat_with_ollama` (기본 system 프롬프트) | "제조 설비 전문 챗봇" 페르소나. `system_prompt` 인자를 주면 통째로 대체 | 아래 모든 `chat_with_ollama` 호출에 공통으로 붙음 |
  | `core/ollama.py` | `refine_answer` | 출처가 1개일 때 원본 답변을 형식만 정리(문장·수치 유지, 추측 금지) | `chat.py` `generate_combined_answer`(answers 1개일 때) |
  | `api/chat.py` | `rewrite_question_with_context` | 최근 대화(2분 이내 3건)로 생략된 주제를 채워 질문 재작성 | 질문 한 줄. 200자 이상이면 원본 사용. `chat()` |
  | `api/chat.py` | `classify_context_needs` | 매뉴얼 답변을 보고 온도 차트/알람 목록 필요 여부 판단 | **JSON 객체** `{"needs_temp_chart","needs_alarm_list"}` → `json.loads`. `chat()` |
  | `api/chat.py` | `generate_suggestions` | 연관 질문 3개 생성 | **JSON 배열** → `json.loads`, 실패 시 `[]`. `chat()`, `select_faq()` |
  | `api/chat.py` | `generate_combined_answer` | FAQ+매뉴얼+DB 여러 출처 종합(문장 그대로 조합, 출처 표시 안 함) | 평문. `chat()`, `select_faq()` |
  | `core/rag.py` | `rag_chat` | 매뉴얼 발췌 문장만으로 답변. 근거 없으면 "매뉴얼에서 관련 내용을 찾지 못했습니다." | 평문. `rag_chat_or_clarify`, `rag_chat_with_pages`, `chat.py` `select_faq()`, `db_query.py` `get_alarm_detail`·`check_repeated_alarm_manual`(알람 원인·조치) |
  | `core/rag.py` | `rag_chat_or_clarify` | 확신(HIGH 이상) 문서가 없을 때 답변 대신 "혹시 OOO를 물어보신 건가요?" 되묻기 1~2문장 | 평문. `chat()` |
  | `core/rag.py` | `rag_chat_with_pages` | 별도 프롬프트 없음 — `rag_chat` 결과에 참고 페이지·OCR/이미지 주의 문구를 붙임 | `files.py` `get_manual_answer`(부품매뉴얼 모드) |
  | `core/rag.py` | `rag_chat_batch_alarms` | ⚠️ **미사용**(참고용으로 남김). 알람 여러 개 일괄 요약, `@@알람명@@` 마커 + 중립 system 프롬프트 | 마커 파싱. 호출하는 곳 없음 |
  | `core/plc_symptom_cache.py` | `build_prompt` (+ `SYSTEM_PROMPT`) | 래더 판정 결과(불성립 원인)를 한두 문장으로 요약. 해석·추측 금지. 중립 system 프롬프트로 기본 페르소나 대체 | 평문 → `validate_answer` 통과해야 DB 저장. `plc_diagnosis_service.diagnose_device` (요청당 LLM 3회 상한) |
  | `core/db_query.py` | `generate_db_answer` | DB 조회 결과 정리(수치 그대로, 종료시간에 "예상/추정" 금지, 여러 건이면 최근 1건 기준) | 평문. `db_chat()` 여러 분기, `get_lot_detail()` |

  - LLM 프롬프트 없음(확인함): `scada_status.py`, `ladder_eval.py`, `ladder_diagnosis.py`(템플릿 답변 — 설명문은 `plc_symptom_cache`), `files.py`·`faq.py`(임베딩만)
  - `api/chat_문맥기억 적용 후.py`는 `chat.py`의 이전 사본(라우터 미등록) — 프롬프트를 고칠 때 이 파일은 대상 아님
  - ⚠️ 원칙과 어긋나는 부분(현재 코드 기준, 고치지 않았음): `chat_with_ollama` 기본 system 프롬프트와 `refine_answer`는
    **"마크다운 형식으로 작성", "네, 질문 주신 내용에 대한 답변입니다."로 시작**하라고 지시함 → 6번 규칙의 "마크다운 기호 금지"와 반대.
    user 프롬프트에서 "마크다운 금지"를 따로 쓰는 곳(`rag_chat`, `generate_combined_answer`, `generate_db_answer`)은 system과 user 지시가 충돌하는 상태.
    JSON만 받는 `classify_context_needs`/`generate_suggestions`도 이 페르소나가 붙어서, 인사말이 섞이면 `json.loads`가 실패하고 기본값으로 떨어질 수 있음
    (`rag_chat_batch_alarms` 주석에 같은 충돌이 실제로 있었다고 기록돼 있음)
  - ✅ 2026-10-23 정리(계약서 §7 5단계): `generate_suggestions`·`classify_context_needs` → `JSON_ONLY_SYSTEM`, `rewrite_question_with_context` → `ONE_LINE_SYSTEM`
    (`chat.py`). 같은 입력 54회 비교: 재작성은 기존 9/9가 "네, 질문 주신…"+마크다운 → 변경 후 0/9, 연관 질문의 `**` 섞임 2/9 → 0/9.
    재작성은 첫 줄만 쓰고 인사말·마크다운이 남으면 원본 질문을 쓴다. ⚠️ 문맥 재작성은 관리 설정 `CONTEXT_REWRITE_ENABLED=N`으로 꺼져 있다(켜는 것은 사용자 결정).
    일반 답변의 기본 페르소나(마크다운 지시)는 그대로 — 답변 문체가 바뀌는 큰 변경이라 따로 정한다.
- 수정 규칙
  - JSON만 반환하는 프롬프트는 **출력 형식을 깨지 않는다**(코드가 `json.loads` 한다). 형식을 바꾸면 파싱 코드도 같이 바꾸고 테스트한다.
  - 프롬프트를 바꾸면 **대표 질문 몇 개로 변경 전/후 답변을 나란히** 보여 준다(정상 질문, 모호한 질문, 데이터 없는 질문 포함).
  - "제공된 내용만 사용 / 추측·창작 금지 / 마크다운 기호 금지 / 한국어" 원칙은 유지한다.
  - LLM 호출은 느려진다(질문마다 추가 호출이 생기면 응답 지연). 호출을 늘리는 변경은 이유와 영향을 적는다.

## 10. 다음 작업 (사용자가 정한 과제 — 시작 전에 계획부터 보여줄 것)

1. **매뉴얼 분류코드**: 매뉴얼 관리의 분류코드와 부품매뉴얼 분류코드를 하나로 연동한다(관리에서 추가하면 질문영역에도 추가).
   두 버튼은 항상 같이 보이고, 각 버튼 옆에 목적 설명을 둔다. 질문영역은 선택한 분류에 업로드된 파일 안에서만 검색해 답한다.
   (현재 분류는 파일에 붙은 글자 `UploadedFile.category` 이고 검색은 파일 하나만 지정 가능 → 분류 목록(마스터)과 "여러 파일로 검색 범위 좁히기"가 필요)
   **→ 구현(2026-10-24, 결정 M1~M5 모두 A)**: 분류 마스터는 공통코드 `bot_mst_comm_code_comment`(DOC_TYPE = 문서종류, PROD_MANUAL_CAT = 부품매뉴얼 분류).
   - 위젯 분류 목록 `/api/files/categories` = 분류코드 기준(순서·사용여부, 파일 수 `items`, 파일 0개는 흐리게). 2단계 분류는 부품매뉴얼만(`files.CATEGORY_GROUP_BY_DOC_TYPE`).
   - 질문영역 칩 `/api/quick-chips` = 칩 테이블 + 사용 중인 문서종류마다 자동 칩(`doc_<종류>`, 부품매뉴얼·보전이력 제외, 같은 doc_type 칩이 테이블에 있으면 그것).
   - 검색: 분류가 없는 문서종류는 이름이 안 맞으면 그 종류 안에서 내용 검색(`manual-answer` `strict` = 확신 기준점 0.55 이상만).
     ⚠️ 부품매뉴얼은 예전처럼 "분류를 골라 주세요" — 전체(40여 개)를 넓게 찾으면 무관한 질문도 0.55 안팎이 나와 LLM이 지어낸 답이 나왔다("김치찌개 레시피").
   - 관리 화면: 두 분류코드 버튼 항상 같이 + 목적 설명. 자바: 코드값 이름 변경 시 파일·칩도 같이 변경, 파일이 있는 코드는 삭제 막음.
   - ~~남은 위험: 분류를 고정한 검색도 기준점 0.25라 무관한 질문에 지어낸 답~~ → **해결(2026-10-25)**: 검색 점수로는 못 거른다
     (실측 "오늘 날씨 어때"가 온도조절계 매뉴얼에 0.554). 대신 매뉴얼 모드(`rag_chat_with_pages`)만
     ① 전용 system `MANUAL_ANSWER_SYSTEM`(인사말·마크다운 페르소나 제거) ② 답을 만든 뒤 근거 검사 `answer_grounding`
     (한글 2글자 묶음 / 영문·숫자 토큰 중 발췌 문맥에 있는 비율의 큰 값, 기준 `RAG_MANUAL_GROUNDING_MIN`=0.5)으로
     미달이면 `not_found` 응답 → 위젯 "OO 매뉴얼에서 찾지 못했어요. 아래 파일을 직접 열람…". 실측 17건(관련 10/무관 7) 모두 맞게 갈림
     (관련 0.83↑, 무관 0.26↓). 시험: `app/core/test_manual_grounding.py`. 일반 RAG·반복알람 경로의 페르소나는 그대로.
2. **PLC 값 요청 방식**(신규 래더 진단용). **기준 문서: `ez_bot_master/md/plc-flow-contract.md`** (2026-10-22, 실제 응답 확인됨). 상세는 그 문서를 따르고 여기는 요약만 둔다.
   - 요청: **`POST {PLC_API_URL}/api/ezat_bot/read`**, 본문 `{"plcId": "<bot_adm_plc.plc_code>", "addresses": [...]}` (2026-10-22 확인. GET 쿼리도 같은 응답 — 시험용).
   - **구현됨(2026-10-23): `app/core/plc_gateway.py`** — 결정 D1~D12(계약서 §2·§3)대로. C#을 부르는 곳은 이 파일 하나뿐이다.
     주소 정리·상수 직접 해석, 카나리 SM400/SM401, 주소 오류 차단(1시간), PLC별 5초 최소 간격·캐시·동시 요청 합치기, 호출 간 3초,
     오류 뒤 복구(정리 호출 → 대기 3초 → 카나리 확인, 실패 시 2배·최대 60초). 상태는 프로세스 메모리 — **uvicorn `--workers` 여러 개 금지**.
     테스트: `python -m unittest app.core.test_plc_gateway` (실제 C#·DB 없이, 가짜 시계).
   - **자바 관리 백엔드 연결(2026-10-23)**: `ez_bot_web/backend`의 `BotPlcPythonClient` → `POST /bot/adm/plc/ladder/read/Q_S`
     (로그인 + `sidebar.plc_ladder` 읽기 권한 확인 후 전달, 100개 상한). 토큰은 `ez_bot_web/run-backend.bat`의 `PLC_INTERNAL_TOKEN`(이 `.env`와 같은 값).
     ⚠️ 자바에서 HTTP/2(기본값)로 보내면 `Upgrade: h2c` 헤더 때문에 uvicorn이 본문을 잃는다 — HTTP/1.1로 고정해 둠.
   - 응답 최상위: `success`, `plcId`, `readAt`(+09:00), `count`(**성공한 주소 수**, 요청 수 아님), `values`, `errors`. (`data` 래퍼 없음 — `values`가 최상위)
   - `values[주소]`(키 = 요청한 주소 문자열, 대문자): BIT `{type, device, address, value, on}` / COUNTER·TIMER `{…, on(접점), current(현재값)}` / WORD `{…, value, raw}` / CONST `{type, value}`
   - **실패한 주소는 `values`에서 빠지고 `errors: [{address, error(한글)}]`** 에 나온다. 0으로 채워지지 않는다 → 래더 엔진에는 "모름"으로 넘긴다.
   - ⚠️ **C#이 X/Y 주소를 8진수로 잘못 읽는 문제**(`X10`→8, `X40`→32 등, 엑셀 입출력 기준 152/528개). 틀려도 오류 없이 **다른 주소의 값**이 온다.
     당장 고칠 수 없으므로 Python이 응답의 `address`를 검증한다: X/Y/B/W/SB/SW = 16진수, 그 외 10진수. 불일치 처리는 `.env`의 `PLC_ADDRESS_CHECK`
     (`block` = 코드 기본값, `ok:false` / `warn` = 내부 테스트용, 값은 쓰되 경고 표시). 운영 전에는 C#을 고치거나 `block`으로 돌린다.
   - 아직 모르는 것(계약서 2-0b): WORD `value`/`raw` 차이, 32비트·음수·실수, `readAt` 의미, 쿨다운 길이. 주소 상한은 임시 100.
   - 참고(2026-10-22 확인): 이 저장소의 C# 사본 `ez_bot_web/C#/PlcApiServer`에는 `/api/ezat_bot/read`가 **없다**(실제 실행 중인 서버보다 오래된 사본으로 보임).
     따라서 위 미확인 항목은 이 사본으로 확인할 수 없다.
   - 현재 `ladder_diagnosis.py`의 `JavaApiSource`는 자바 API(`/bot/adm/plc/…/Q_S`, 응답 `{success, data, message|code}`)를 쓴다.
     계약서상 **PLC 값은 Python이 C#에서 직접 읽고, 래더·코멘트는 Python이 DB(`bot_adm_plc_*`)를 읽기 전용으로 직접 조회**하므로 이 어댑터는 교체 대상이다.
3. **MES ↔ 챗봇 실시간 재점검**: ez_scada의 PLC·알람 등 모든 정보 연동을 점검·테스트한다. 범위/환경: 어느 서버(19/45/101)에서 할지는 **사용자가 정할 것**.
   코드상 점검 대상(2026-10-19 확인):
   - ez_scada 직접 조회(`scada_status.py`): `folders`, `folders_tags`, `tb_alarm_tag`(알람정의), `tb_test_plc_folders` / `_tags` / `tb_test_plc_tag_value`(테스트 모드)
   - SCADA HTTP(`poll_base_url`, 타임아웃 `SCADA_POLL_TIMEOUT`): `GET /api/foldertag/values`(값 읽기), `GET /api/foldertag/write/by-name`(값 쓰기)
   - ez_bot_mes 쪽 실시간성 데이터(`db_query.py`): `bot_prc_work`, `bot_prc_temp`, `bot_prc_alarm`, `bot_prc_out` + 마스터 `bot_mst_*`
   - 시드/보정 스크립트(`redistribute_all_days.py` 등)는 `ez_scada.tb_alarm_folder`/`tb_alarm_tag`도 건드림 — 점검 중 실행 주의
4. **MariaDB 외 DB 연동 테스트**: MSSQL / Oracle / PostgreSQL. 먼저 MariaDB 전용 문법(`ON DUPLICATE KEY UPDATE`, `schema.table` 고정 참조 등) 목록을 뽑는다.
   **→ 1단계 완료(2026-10-25): `ez_bot_master/md/db-portability-inventory-2026-10-25.md`.** 요점: 고객사 MES(원천) DB 연동은 관리 백엔드
   `BotAdmSysServiceImpl`에 MSSQL·Oracle 접속이 이미 있고 원천 쿼리 6곳(`information_schema` 코멘트, `LIMIT`)만 MariaDB 전용, PostgreSQL 미지원.
   EZ BOT 자체 DB 교체는 세 저장소 전반(스키마 고정 참조 약 250곳, upsert 18곳 …)이라 큰 작업. Oracle은 `''`=NULL 주의(매뉴얼 "미분류").
   **→ 2단계 완료(2026-10-25, 결정 N1=A: 원천 DB만):** `SourceDbDialect`(자바, 같은 패키지)가 원천 쿼리의 DB별 차이를 맡는다 —
   드라이버/URL/기본포트, 테이블·컬럼 목록(코멘트 포함), `updated_at` 유무, 건수 제한(LIMIT / MSSQL `TOP (n)` / Oracle `FETCH FIRST`).
   지원: MariaDB, MSSQL 2008+, Oracle 12c+(서비스명 접속, db_name `SID:ORCL`이면 SID 접속), PostgreSQL(`db_type=POSTGRES`, 드라이버 추가).
   같은 서버(챗봇 DB와 같은 MariaDB) 경로와 MariaDB SQL은 기존과 동일. 미리보기 테이블명은 허용 문자만 통과(SQL 주입 방지).
   실제 MSSQL/Oracle/PG 접속 검증은 접속 정보를 받은 뒤. PG 드라이버는 자바 백엔드를 완전히 재시작해야 실린다(devtools 재시작으로는 안 됨).
5. **PLC 래더 기반 답변**: `ladder_eval.py`/`ladder_diagnosis.py` 엔진을 `chat.py`에 연결(질문에서 주소 인식 → 후보 선택 → 진단). 2번이 선행된다.
   계약서(`md/plc-flow-contract.md` 5·6·7번)의 순서: ① Python 읽기 모듈(C# 호출, PLC별 5초 최소 간격·캐시, 동시 요청 합치기, 타임아웃, 접근 제어, `POST /api/plc/read`)
   → ② 관리 화면 새로고침 → ③ 챗봇 칩·주소/코멘트 입력·래더 모달 → ④ 판정 결과를 LLM이 설명.
   판정은 코드(`ladder_eval.py`, 3값 논리)가 하고 LLM은 계산된 결과를 문장으로만 설명한다. 이 흐름은 **읽기 전용**(PLC에 값을 쓰지 않음).
   ⑤(병행 가능) 프롬프트 정리: JSON 전용 호출에서 기본 페르소나 분리 — 9번의 "원칙과 어긋나는 부분" 참고.
6. **운영 전 보안 정리(E, 1차 2026-10-25)** — `/bot/test/login`은 사용자 요청으로 **유지**(운영 배포 전 제거 여부 다시 확인).
   - 자바 `/bot/**` 서버 권한 검사: `common/session/BotAuthInterceptor` + 규칙 `BotAccessRules`(URL 접두사 → 화면 권한 키, URL 끝 Q_S/Q_I/Q_U/Q_D 등 → read/create/update/delete).
     비로그인 401, 메인관리자 통과, 관리 메뉴 권한이 하나도 없으면 403, 규칙 없는 URL은 메인관리자만. 드롭다운용 목록(설비·공통코드 등)은 관리 화면 사용자에게 조회 개방.
     새 자바 API를 만들면 `BotAccessRules.RULES`에 접두사를 등록해야 메인관리자 외에도 열린다.
   - SQL 주입: 원천 미리보기 테이블명, 매핑 저장(소스 스키마/테이블/컬럼, 대상 테이블/컬럼), 동기화 실행 직전, 소스 등록(srcDb)에서 이름 문자만 허용. 스키마 관리 DDL은 기존 검증(이름 정규식·타입 허용 목록·따옴표 이스케이프) 확인.
   - 알람 매뉴얼 캐시: 관리 화면은 자바 `/bot/adm/config/alarm/manualCache/{list/Q_S, delete/Q_D}`(권한 sys_settings.notify)로 바꿈. Python `DELETE /api/adm/alarm-manual-cache(/all)`은 내부 토큰 필요.
   - 남은 것: Python의 다른 관리성 API(FAQ·키워드·파일 업로드/삭제·로고 업로드·알람 마스터·질문 칩·데모 스크립트·설정·SCADA 태그 쓰기)는 여전히 `user_id` 파라미터를 믿거나 인증이 없다.
     MES 로그인 연동 때 위젯/관리 화면이 Python에 신원을 증명하는 방식(자바 경유 또는 서명 토큰)을 정해서 같이 막는다.
