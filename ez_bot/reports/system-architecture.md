# EZ BOT 시스템 구조와 연결 설명서

작성일: 2026-12-21
대상: EZ BOT을 유지보수하거나 기능을 추가할 개발자

이 문서는 EZ BOT이 어떤 프로그램으로 나뉘어 있는지 설명합니다. 그 프로그램들이 서로, 그리고 DB와 어떻게 연결되는지도 설명합니다. 프로그램은 자바(관리 백엔드), 리액트(관리 화면·챗봇 위젯), 파이썬(챗봇 서버)으로 나뉩니다.
비밀번호와 토큰은 이 문서에 적지 않습니다. 어디에 넣는지만 적습니다.

---

## 1. 한눈에 보는 구조도

```mermaid
flowchart LR
  subgraph 브라우저
    W[챗봇 위젯<br/>ez_bot_front · 5173<br/>widget.js 삽입]
    A[관리 화면<br/>ez_bot_web/frontend · 5051]
  end

  subgraph 서버 PC
    J[관리 백엔드 · 자바<br/>Spring Boot · 8081]
    P[챗봇 서버 · 파이썬<br/>FastAPI · 8082]
    O[Ollama · 11434<br/>exaone3.5]
    C[(chroma_db<br/>문서 검색)]
    CS[C# PlcApiServer · 5050<br/>PLC 시뮬레이터 통신]
  end

  subgraph DB 서버
    D1[(ez_bot_mes<br/>챗봇·관리 DB)]
    D2[(ez_mate<br/>기존 SCADA 화면 DB)]
    D3[(샘플 MES DB<br/>설비별 공정 기록)]
  end

  BD[BigData 수집기 · 8090<br/>실시간값·이력·래더·I/O도면]

  W -- "/api (vite 프록시)" --> P
  A -- "axios · 세션 쿠키" --> J
  A -- "/sim (vite 프록시)" --> BD
  J -- "MyBatis" --> D1
  J -- "MyBatis" --> D2
  J -- "전달(relay)<br/>내부 토큰 + 사용자 ID" --> P
  P -- "SQLAlchemy" --> D1
  P -- "SQLAlchemy" --> D3
  P --> O
  P --> C
  P -- "REST · API 키" --> BD
  P --> CS
```

글자로 줄이면 다음과 같습니다.

```
[챗봇 위젯 5173] ──/api──▶ [파이썬 8082] ──▶ ez_bot_mes, 샘플 MES DB
                                   ├──▶ Ollama(답변 문장), chroma_db(문서 검색)
                                   ├──▶ BigData 수집기 8090(값·이력·래더·도면)
                                   └──▶ C# 5050(PLC 시뮬레이터)

[관리 화면 5051] ──쿠키──▶ [자바 8081] ──MyBatis──▶ ez_bot_mes, ez_mate
                                  └──전달──▶ [파이썬 8082]  (PLC·알람·추론모델 등)
```

### 포트와 실행 방법

| 프로그램 | 폴더 | 포트 | 실행 |
|---|---|---|---|
| 챗봇 서버(파이썬) | `ez_bot` | 8082 | 작업 폴더 `ez_bot`에서 `venv\Scripts\python.exe -X utf8 -m uvicorn app.main:app --host 0.0.0.0 --port 8082` |
| 관리 백엔드(자바) | `ez_bot_web/backend` | 8081 | `ez_bot_web/run-backend.bat` |
| 관리 화면(리액트) | `ez_bot_web/frontend` | 5051 | `ez_bot_web/run-frontend.bat` |
| 챗봇 위젯(리액트) | `ez_bot_front` | 5173 | `npm run dev` |
| PLC 통신(C#) | `C#/PlcApiServer` | 5050 | 별도 실행 |
| 언어모델 | Ollama | 11434 | Ollama 서비스 |
| BigData 수집기 | 다른 PC(102) | 8090 | 수집기 PC에서 관리 |

---

## 2. 연결 규칙

### 2-1. 관리 화면 → 자바
- 관리 화면은 `axiosInstance.js`로 8081을 부릅니다. 백엔드 주소의 호스트는 브라우저가 접속한 주소를 그대로 씁니다. 그래서 다른 PC에서 접속해도 동작합니다.
- 로그인은 세션 쿠키(`withCredentials`)로 유지합니다. 지금은 시험용 `/bot/test/login?id=`로 세션을 만듭니다. MES 로그인은 나중에 붙일 예정입니다.
- 응답 모양은 언제나 `{ success, code, message, data }`(`ApiResponse.java`)입니다. 화면 쪽 `botApi.js`가 `data`만 꺼내 줍니다. 실패하면 `BotApiError`를 던지는데, 칸별 오류는 `error.data.fields`에 들어 있습니다.

### 2-2. 자바 안에서의 권한 확인
- `BotAuthInterceptor`가 `/bot/**` 요청마다 세션을 확인합니다. 세션이 없으면 401을 돌려줍니다.
- 어떤 URL에 어떤 메뉴 권한이 필요한지는 `BotAccessRules.java`에 등록합니다. 메인관리자(등급 3)는 모두 통과합니다.
- URL 끝은 동작을 나타냅니다.
  - `/Q_S`: 조회
  - `/Q_U`: 저장(등록·수정)
  - `/Q_D`: 삭제
  - 컨트롤러가 이 구분으로 조회·등록·수정·삭제 권한(`bot_adm_permission`)을 다시 확인합니다.

### 2-3. 자바 → 파이썬 전달(relay)
PLC, 알람, 수집기 값, 추론모델처럼 계산이 파이썬에 있는 기능에서는 자바가 직접 처리하지 않습니다. 자바는 로그인과 권한을 확인한 뒤 요청을 파이썬으로 넘기기만 합니다.

```
관리 화면 ─▶ 자바 컨트롤러
              ① 세션·권한 확인 (deny)
              ② PlcPythonClient.getJson / postJson
                   헤더 X-EZBOT-Internal-Token : 내부 토큰
                   헤더 X-EZBOT-User           : 로그인 ID
           ─▶ 파이썬 /api/...
              ③ 토큰이 맞지 않으면 403 (_deny)
              ④ 처리 후 {ok, ...} 또는 {ok:false, error, message, fields}
           ◀─ 자바가 ApiResponse로 감싸 돌려줌
```

- 내부 토큰은 두 곳에 **같은 값**으로 넣습니다. 레포에는 넣지 않습니다.
  - 파이썬: `ez_bot/.env`의 `PLC_INTERNAL_TOKEN`
  - 자바: `run-backend.bat`의 `PLC_INTERNAL_TOKEN`
- 파이썬 주소는 `application.yml`의 `ezbot-python.base-url`이며, 기본값은 `http://localhost:8082`입니다.

### 2-4. 챗봇 위젯 → 파이썬
- 위젯은 `/api/...`로만 요청합니다. vite 개발 서버가 그 요청을 8082로 대신 보냅니다(`VITE_API_PROXY_TARGET`).
- 다른 화면(포털 등)에는 `public/widget.js`를 넣어서 위젯을 띄웁니다.

### 2-5. 파이썬 → 외부
| 대상 | 쓰는 곳 | 설정 키(.env) |
|---|---|---|
| ez_bot_mes | 모든 챗봇·관리 데이터 | `DATABASE_URL` |
| 샘플 MES DB | 설비별 공정 기록 조회 | `bot_adm_source`·`bot_adm_fac_source`에 출처를 등록하고, 계정은 .env 키로 둡니다 |
| BigData 수집기 | 실시간값, 이력(5분 간격), 래더, I/O 도면 | `BIGDATA_BASE_URL`, `BIGDATA_API_KEY` |
| C# PlcApiServer | PLC 시뮬레이터 값 읽기 | `PLC_API_URL` |
| Ollama | 답변 문장 만들기 | 코드의 모델명(exaone3.5) |

- 래더와 I/O 도면은 **수집기에만** 올립니다. 챗봇은 읽기만 합니다.
- PLC에 값을 쓰는 기능은 시뮬레이터에만 있습니다. 그것도 관리자만 쓸 수 있습니다.

---

## 3. 자바 관리 백엔드 (ez_bot_web/backend)

```
com.mes
 ├─ MesApplication.java
 ├─ common
 │   ├─ config     BotDataSourceConfig(ez_bot_mes 연결), MyBatisConfig, CorsConfig, SecretEnv
 │   ├─ session    BotAuthInterceptor, BotAccessRules, BotLoginSession, BotScope*(설비 범위 제한)
 │   ├─ response   ApiResponse
 │   └─ exception  GlobalExceptionHandler, BotExceptionHandler, ErrorCode
 ├─ controller/bot BotMst*(기준정보), BotAdm*(관리), BotSys*(시스템)
 ├─ service / dao  컨트롤러 → 서비스 → DAO
 ├─ scheduler      BotSyncScheduler(MES↔챗봇 동기화, 1분)
resources
 ├─ application.yml
 └─ mapper/bot/*.xml   MyBatis SQL
```

- **DB 두 개**
  - `spring.datasource`는 ez_mate(기존 SCADA 화면)에 연결합니다.
  - `bot.datasource`는 ez_bot_mes(EZ BOT 관리 화면)에 연결합니다.
  - 계정은 환경변수(`DB_*`, `BOT_DB_*`)로 넣습니다.
- **두 가지 처리 방식**
  - 자바가 DB를 직접 읽고 쓰는 화면(MyBatis): 기준정보(설비, 패턴, 사용자, 공통코드 등), 권한, 대화 기록, 점검 보고서.
  - 파이썬으로 전달만 하는 화면: PLC·도면, 알람 규칙·달력·배너, 온도 포인트, 시뮬레이터 패널, 추론모델.
- **새 화면을 추가하는 순서**
  1. 컨트롤러를 만듭니다.
  2. `BotAccessRules`에 URL과 메뉴 권한을 등록합니다.
  3. 권한 자원(`sidebar.xxx`)을 DB에 등록합니다.
  4. 컴파일합니다: `JAVA_HOME`을 프로젝트 JDK(`file/jdk-17`)로 두고 `gradlew.bat compileJava`.

---

## 4. 리액트 관리 화면 (ez_bot_web/frontend)

```
src
 ├─ api
 │   ├─ axiosInstance.js, accessHost.js   백엔드 주소
 │   └─ bot/*Api.js                       화면별 호출 (botGet / botPost)
 ├─ constants/botMenu.js                  왼쪽 메뉴: 그룹, 경로, 필요 권한
 ├─ router/botRoutes.js                   메뉴 키 → 페이지 연결
 ├─ pages/bot/*.jsx, *.css                화면
 ├─ components/common                     Modal(오른쪽 아래 닫기 자동), 표, 입력칸
 ├─ components/bot                        위젯 미리보기, PLC 패널, 알람 통합 등
 └─ layouts, context, hooks, styles
```

- 메뉴 하나를 추가하려면 세 곳을 고칩니다: `botMenu.js`(메뉴), `botRoutes.js`(경로), `api/bot/새Api.js`(호출).
- 화면 규칙:
  - 표 머리글은 차콜 바탕에 흰 글씨입니다.
  - 버튼은 흰 바탕, 검정 글씨, 입체감입니다.
  - 모든 모달은 오른쪽 아래에 [닫기]가 있습니다.
  - 저장과 삭제는 확인창을 띄웁니다.
  - 입력 오류는 해당 칸 옆에 보여 줍니다.
- `/sim` 경로는 vite가 수집기 시뮬레이터 화면으로 넘겨 줍니다. 그래서 외부에서 접속해도 내부 IP가 필요 없습니다.

### 챗봇 위젯 (ez_bot_front)
- `src/components/ChatWidget.jsx`: 대화창, 칩, 표, PLC 진단 결과.
- `src/components/plc/*`: 래더 그림, I/O 목록, 점검 목록.
- `public/widget.js`: 다른 웹 화면에 위젯을 넣는 스크립트입니다.

---

## 5. 파이썬 챗봇 서버 (ez_bot)

```
ez_bot
 ├─ app
 │   ├─ main.py          FastAPI 앱, CORS, 라우터 등록(/api)
 │   ├─ api/*.py         요청 받는 곳(라우터) — 검증 후 core 호출
 │   ├─ core/*.py        실제 처리(진단, 알람, 수집기, 추론모델 …)
 │   ├─ core/test_*.py   단위 테스트
 │   └─ db/database.py   SQLAlchemy 엔진(ez_bot_mes)
 ├─ chroma_db            문서 검색용 벡터 저장소
 ├─ experiments/gb       부스팅 오프라인 실험(경도·온도) — 서버와 별개, 읽기 전용 (8장)
 ├─ reports              보고서·설명서(이 문서)
 ├─ requirements.txt     scikit-learn 포함 (실험용 pandas·pyarrow 는 experiments/gb/requirements_experiment.txt)
 └─ .env                 비밀 설정(레포 제외)
```

### 주요 기능별 파일
| 기능 | api | core |
|---|---|---|
| 대화·FAQ·문서 검색 | chat.py, faq.py, files.py | rag.py, ollama.py, suggest.py |
| PLC 진단·래더·I/O | plc.py, plc_chat.py, plc_files.py | ladder_diagnosis.py, ladder_eval.py, plc_active.py, plc_io_doc.py, plc_io_master.py |
| 수집기 연결 | (여러 곳에서 사용) | bigdata_client.py, bigdata_status.py |
| 알람 규칙·달력·배너 | alarm_master.py, alarm_test.py | alarm_plan.py, alarm_series.py, banner.py, notice.py |
| 온도·경도 추세알람(운영) | — | notice.py `range_conditions`(온도·CP·속도: 기준 밖=발생, 최근 15분 기울기로 withinMin 분 안 도달=예상), banner.py `hardness_items`(경도: 기준 밖=발생, 최근 5회 중 4회 끝 25%=예상) |
| 온도 포인트 | temp_points.py | temp_points.py |
| 추론모델 | ai_models.py | ai_model_store.py(등록·검증), ai_model_engine.py(계산) |

### 실행·테스트
- 단위 테스트: 작업 폴더 `ez_bot`에서 `PYTHONPATH=.` 를 두고 `../venv/Scripts/python.exe -X utf8 -m unittest discover -s app/core -p "test_*.py" -t .` (2026-12-21 기준 476개).
- `api/`의 관리용 경로는 모두 내부 토큰을 확인합니다. 그래서 브라우저에서 바로 부르면 403이 납니다. 반드시 자바를 거쳐야 합니다.

---

## 6. DB (ez_bot_mes)

| 묶음 | 수 | 내용 |
|---|---|---|
| `bot_mst_*` | 17 | 기준정보: 설비, 패턴(규격·허용범위), 알람 마스터, 공통코드, 사용자, 거래처, 제품 |
| `bot_adm_*` | 51 | 관리 설정·기록: 권한, 설정, FAQ·키워드, 파일, 대화방·기록, PLC(설비, 분류, I/O, 증상 캐시), 알람 규칙·달력·배너, 공지 |
| `bot_prc_*` | 10 | 공정 기록: 알람(`bot_prc_alarm`), 온도, 경도(`bot_prc_spc`), 작업, 입·출고 |
| `bot_ai_*` | 6 | 추론모델: 모델, 지표 마스터, 모델별 지표, 알림 기준, 버전, 변경 이력 |
| 기타 | 3 | chat_logs, feedback, uploaded_files |

- 추론모델 테이블을 만드는 스크립트는 `ez_bot_web/docs/sql/bot_ai_model.sql`입니다.
- 이름이 `*_bak_YYYYMMDD`인 테이블은 백업본입니다.
- 화면을 실행하는 데는 필요 없는 테이블입니다.

### 누가 어느 테이블에 쓰는가
- **자바만**: 기준정보(`bot_mst_*`), 권한, 대화 기록 조회 화면.
- **파이썬만**: 공정 알람 기록, PLC 진단 캐시, 추론모델(`bot_ai_*`).
- **둘 다 읽음**: 설정(`bot_adm_config`), 설비, 사용자.
- 같은 테이블에 두 쪽이 동시에 쓰는 일은 피합니다. 쓰는 쪽을 한 곳으로 정해 둡니다.

---

## 7. 예시 흐름 — 추론모델 테스트 실행

```
관리 화면 [테스트 실행]
  → POST 8081 /bot/adm/ai/model/test/Q_S          (자바: 로그인·조회 권한 확인)
  → POST 8082 /api/ai-models/test                  (파이썬: 토큰 확인)
       ai_model_engine.run_test
         ① 수집기 이력(5분) → 1시간 단위 지표 계산
         ② bot_prc_alarm → 사건 정답 붙이기(랜덤·부스팅)
         ③ scikit-learn 학습 → 테스트 기간 점수·확률
         ④ 지표별 영향·단독 예상값 계산
  ← 결과(그래프·지표별 표). 저장하지 않습니다.
```

---

## 8. 부스팅 오프라인 실험 — 온도·경도 추세알람 비교 (2026-12-21)

요청서 `ez_bot/fererence/claude-code-prompt-gb-experiment.md`. 운영 추세알람(위 5장 표)은 **바꾸지 않고**, 같은 데이터로
부스팅(HistGradientBoosting)과 기존 방식을 숫자로 비교합니다. 결과: `ez_bot/experiments/gb/report_gb_experiment.md`.

```mermaid
flowchart LR
  DB[(ez_bot_mes<br/>bot_prc_temp · bot_prc_spc<br/>bot_prc_work · bot_mst_pattern)]
  X[extract_mes.py<br/>SELECT만]
  D[data/*.parquet<br/>git 제외]
  FH[build_features_hardness.py<br/>배치 1개 = 1행]
  FT[build_features_temp.py<br/>존 × 10분 = 1행<br/>+ 기존 규칙 재생]
  RH[run_hardness_gb.py<br/>평균·품목평균·Ridge·부스팅]
  RT[run_temp_alarm_gb.py<br/>항상정상·기존규칙·격리·부스팅]
  R[results/*.json · csv<br/>models/*.joblib+json]
  REP[make_report.py →<br/>report_gb_experiment.md]
  N[notice.range_specs<br/>notice 상수·banner 설정]
  DB --> X --> D
  N -. 같은 기준·상수 .-> X
  D --> FH --> RH --> R
  D --> FT --> RT --> R
  R --> REP
```

| 파일 | 하는 일 |
|---|---|
| `gb_experiment_config.yaml` | 설정값. 부스팅 키 이름은 추론모델관리 화면(`ai_model_store.PARAMS["BOOSTING"]`)과 같음 |
| `gbx.py` | 공용 — SELECT 아닌 SQL 거부, 시간순 분할, 저장·읽기 |
| `extract_mes.py` | 읽기 전용 추출. 기준 범위는 운영 알람과 같은 함수(`notice.range_specs`)로 만듦 |
| `build_features_hardness.py` | 배치별 단계 평균온도·유지 시간·강온 속도·CP 적분·유조온도·중량·품목 → 정답 최종검사 표면경도 |
| `build_features_temp.py` | 존별 10분 행. 정지·재가동·승강온·이탈 중·복구 구간 제외. 정답 = 6/24/72시간 안 기준 이탈 시작. 기존 기울기 규칙을 같은 시각에 재생 |
| `run_hardness_gb.py` / `run_temp_alarm_gb.py` | 시간순 학습/검증/테스트, 검증으로 반복 횟수 결정, 테스트 한 번. 온도는 참고용 시간순 확장 분할도 함께 |
| `make_report.py` | 결과 파일의 숫자를 그대로 보고서로 옮김 |

- 실행: `ez_bot` 폴더에서 `..\venv\Scripts\python -X utf8 -m experiments.gb.<스크립트>` (보고서 끝에 순서).
- 서버(8082)·관리 백엔드·위젯과 연결되어 있지 않습니다. 화면 연동·운영 반영·DB 저장은 하지 않습니다.
- 2026-12-21 결과 요약: 경도는 설비별 학습 건수가 200배치 미만이라 **평가 불가(참고용)**이고 참고 숫자도 이점이 없었습니다.
  온도는 테스트 구간 사건이 0~2건이라 **본 평가 불가**였습니다. 참고 평가에서는 메쉬 6시간 예측의 부스팅 AP가 기존 규칙보다 높았지만, 시뮬레이터 데이터라 운영 성능으로 볼 수 없습니다.

---

## 9. 비밀 설정 위치 (값은 적지 않음)

| 위치 | 들어 있는 것 |
|---|---|
| `ez_bot/.env` | DB 주소·계정, 수집기 API 키, 내부 토큰, 외부 DB 계정 |
| `ez_bot_web/run-backend.bat` (레포 제외) | 자바 DB 계정, 내부 토큰 |
| `ez_bot_front/.env` (만들면 사용) | 위젯의 파이썬 주소(`VITE_API_PROXY_TARGET`, 없으면 vite.config.js 기본값) |

레포는 공개 저장소입니다. 위 파일과 회사 PLC 래더·도면은 커밋하지 않습니다.
