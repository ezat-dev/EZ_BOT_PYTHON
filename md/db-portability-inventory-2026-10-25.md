# MariaDB 외 DB 연동 — MariaDB 전용 문법 점검표 (2026-10-25)

> CLAUDE.md 10-4번 "MSSQL / Oracle / PostgreSQL 연동 테스트 — 먼저 MariaDB 전용 문법 목록을 뽑는다"의 1단계 결과.
> 코드는 고치지 않았다. 범위: Python(`ez_bot`), 관리 백엔드 자바(`ez_bot_web/backend`, MyBatis 매퍼 포함), C#(`ez_bot_web/C#/PlcApiServer`), DDL(`ez_bot_web/docs/sql`).
> 방법: 정규식 스캔(SQL 함수는 대문자 기준, 자바는 문자열 줄만, MyBatis `test=` 속성 제외) + 핵심 부분은 코드를 직접 읽음.
> ⚠️ 문자열을 이어 붙여 만드는 동적 SQL은 정규식으로 다 못 잡을 수 있다 — 실제 DB로 돌려 보는 시험이 꼭 필요하다.

## 1. 결론

"MariaDB 외 DB 연동"은 두 가지로 나뉜다. 둘은 일의 크기가 전혀 다르다.

| 시나리오 | 뜻 | 지금 상태 | 일의 크기 |
|---|---|---|---|
| **A. 고객사 MES(원천) DB가 MSSQL/Oracle/PostgreSQL** | EZ BOT 자체 DB(`ez_bot_mes`, `ez_scada`)는 MariaDB 그대로, 원천 데이터만 다른 DB에서 읽어 동기화 | 관리 백엔드 동기화 서비스(`BotAdmSysServiceImpl`)에 **이미 MSSQL·Oracle 접속 구조가 있다.** 다만 원천에 보내는 쿼리 6곳이 MariaDB 전용이고, PostgreSQL은 미지원 | **작음~중간** (자바 한 파일 중심) |
| **B. EZ BOT 자체 DB를 다른 DB로** | `ez_bot_mes`/`ez_scada`까지 MSSQL/Oracle/PostgreSQL로 | Python·자바·C# 모두 MariaDB 전제. 스키마 고정 참조만 250곳 가까이 | **큼** (세 저장소 전반, DDL 전부) |

**추천:** A부터. 고객사 MES 연동이 실제 요구일 가능성이 높고, 구조가 이미 반쯤 있다. B는 고객 요구가 확인될 때 따로 계획한다.

## 2. 시나리오 A — 원천 DB에 보내는 쿼리 (자바 `BotAdmSysServiceImpl`)

### 2-1. 접속(드라이버·주소)

| 항목 | 지금 | 문제 |
|---|---|---|
| MSSQL | `mssql-jdbc`, `jdbc:sqlserver://host:port;databaseName=…` | `MSSQL_2000` 선택지가 있지만 MS 공식 드라이버는 SQL Server 2000을 지원하지 않는 것으로 안다(jTDS 등 필요) — **확인 필요** |
| Oracle | `ojdbc11`, `jdbc:oracle:thin:@host:port:SID` | **SID 형식만** — 서비스 이름(`@//host:port/서비스`)으로만 열리는 DB는 접속 실패 |
| PostgreSQL | 없음 | 드라이버·분기 없음 → `dbType`이 무엇이든 MariaDB 주소로 접속 시도 |
| 연결 검사 쿼리 | Oracle `SELECT 1 FROM DUAL`, 그 외 `SELECT 1` | 문제 없음 |

### 2-2. 원천으로 보내는 SQL

| 위치(줄) | 하는 일 | MariaDB 전용 부분 | MSSQL | Oracle | PostgreSQL |
|---|---|---|---|---|---|
| `getMappingTables` (≈258) | 원천 테이블 목록 | `information_schema.TABLES` + **`TABLE_COMMENT`**, `TABLE_SCHEMA = ?` | INFORMATION_SCHEMA 있음, 코멘트는 `sys.extended_properties` | `ALL_TABLES` + `ALL_TAB_COMMENTS` (OWNER) | information_schema 있음, 코멘트는 `obj_description()` |
| `getMappingColumns` (≈275) | 원천 컬럼 목록 | **`COLUMN_COMMENT`**, `ORDINAL_POSITION` | 코멘트는 `sys.extended_properties` | `ALL_TAB_COLUMNS` + `ALL_COL_COMMENTS` | `col_description()` |
| 온도 동기화 (≈587) | 증분 읽기 | **`ORDER BY … LIMIT ?`** | `TOP (?)` 또는 `OFFSET 0 ROWS FETCH NEXT ? ROWS ONLY` | `FETCH FIRST ? ROWS ONLY`(12c+) / `ROWNUM`(11g 이하) | `LIMIT ?` 그대로 |
| 온도 동기화 (≈626) | 마지막 번호 계산 | 서브쿼리 안 `LIMIT ?`, `srcDb.srcTable` | 서브쿼리 `TOP` | 위와 같음 | 그대로 |
| 일반 동기화 (≈732, ≈881) | 원천 SELECT | `SELECT … FROM srcTable` 자체는 표준. 대신 **같은 서버일 때 `srcDb.table`** 표기 | `db.schema.table` 3단 | 스키마=사용자 | `schema.table` |
| `previewMesTable` (≈1024) | 미리보기 | `LIMIT n` | `TOP n` | `FETCH FIRST n` | 그대로 |

- 동기화 결과를 **EZ BOT DB(MariaDB)에 넣는 쪽**(`ON DUPLICATE KEY UPDATE`, `information_schema` 컬럼 길이 조회)은 시나리오 A에서는 바꿀 필요 없다.
- 날짜·숫자 형식: 원천에서 읽은 값을 그대로 MariaDB에 넣는다. Oracle `DATE`(시각 포함), MSSQL `datetime2`, PostgreSQL `timestamptz`의 변환은 실제 데이터로 확인 필요.

### 2-3. 고칠 방향 (제안)

`dbType`별 방언(dialect) 함수를 하나 두고 위 6곳이 그것을 쓰게 한다 — 목록 쿼리, 행 수 제한(LIMIT/TOP/FETCH), 테이블 이름 표기. PostgreSQL 드라이버(`org.postgresql:postgresql`)와 분기를 추가하고, Oracle은 서비스 이름 형식을 고를 수 있게 한다.

**→ 반영됨(2026-10-25):** `ez_bot_web/backend/.../service/bot/impl/SourceDbDialect.java` + `SourceDbDialectTest`(6개 통과). 관리 화면 DB 종류에 PostgreSQL 추가, 종류를 바꾸면 기본 포트 자동 변경.
MariaDB 원천(같은 서버 ez_scada, 별도 서버 htms)의 테이블·컬럼 목록·미리보기는 실서버에서 기존과 같게 동작 확인. MSSQL/Oracle/PG 실접속은 미검증.

## 3. 시나리오 B — EZ BOT 자체 DB를 바꿀 때의 전체 목록

건수는 스캔 기준(자바는 문자열 줄만). "주요 위치"는 건수가 많은 곳.

| 분류 | Python | 자바 | C# | DDL | 주요 위치 | MSSQL / Oracle / PostgreSQL 대안 |
|---|---|---|---|---|---|---|
| **스키마 고정 참조** `ez_bot_mes.` | 162 | 33 | 0 | 11 | `db_query.py`(43), `BotAdmSysMapper.xml`(25), 시드 스크립트들 | 연결의 기본 스키마로 빼거나 설정값으로. MSSQL은 `db.dbo.`, Oracle은 사용자(스키마), PG는 `search_path` |
| 스키마 고정 참조 `ez_scada.` | 12 | 12 | 3 | 1 | `scada_status.py`(9), `ScadaAlarmMapper.xml`, C# `Program.cs` | 위와 같음 — **다른 DB를 한 연결에서 같이 읽는 구조**라 특히 어려움(MSSQL은 같은 인스턴스면 가능, Oracle은 DB 링크, PG는 불가 → 연결 분리 필요) |
| **UPSERT** `ON DUPLICATE KEY UPDATE` + `VALUES(col)` | 5 | 11 | 2 | — | `rooms.py`, `db_query.py`(알람 캐시), `plc_symptom_cache.py`, `scada_status.py`, `BotAdmSysServiceImpl`(동적 4곳), 매퍼 4곳, C# `PlcRepository` | MSSQL·Oracle `MERGE`, PG `INSERT … ON CONFLICT … DO UPDATE SET x = EXCLUDED.x` |
| `IF(cond,a,b)` (upsert 안) | 1 | — | — | — | `plc_symptom_cache.py` | `CASE WHEN` (모든 DB) |
| **`LIMIT n`** | 29 | 8 | 1 | — | `db_query.py` 다수, 매퍼 | MSSQL `TOP`/`OFFSET FETCH`, Oracle `FETCH FIRST`/`ROWNUM`, PG 그대로 |
| `NOW()` / `CURDATE()` | 12 | 25 | 4 | — | `db_query.py`, 매퍼(`updated_at = NOW()`), C# 모니터 | `CURRENT_TIMESTAMP`(표준), `CAST(CURRENT_TIMESTAMP AS DATE)` / Oracle `SYSDATE`, `TRUNC(SYSDATE)` |
| `DATE(col)` | 15 | 2 | — | — | `db_query.py`(오늘 로트·알람), 재배치 스크립트 | MSSQL `CAST(col AS date)`, Oracle `TRUNC(col)`, PG `col::date` |
| `DATE_ADD`/`DATE_SUB`/`INTERVAL n HOUR` | 14 | 0 | 0 | — | `db_query.py`(온도 최근 N시간), 시드·재배치 스크립트 | MSSQL `DATEADD(hour,-n,…)`, Oracle `- INTERVAL 'n' HOUR`/`- n/24`, PG `- (n * INTERVAL '1 hour')` |
| `DATE_FORMAT` | 2 | 4 | — | — | `lot.py`, 매퍼(채팅 로그·PLC·동기화) | MSSQL `FORMAT`/`CONVERT`, Oracle·PG `TO_CHAR` — 가능하면 앱에서 포맷 |
| `GROUP_CONCAT` | — | 4 | — | — | `BotAdmPlcMapper.xml`(설비 목록, 래더 목록) | MSSQL `STRING_AGG`(2017+), Oracle `LISTAGG`, PG `STRING_AGG` |
| `IFNULL` | — | 3 | — | — | 매퍼·동기화 | `COALESCE` (모든 DB) |
| `CONCAT('%', x, '%')` (인자 3개) | — | 31 | — | — | 매퍼 검색 조건 거의 전부 | Oracle `CONCAT`은 인자 2개 → `'%' \|\| x \|\| '%'`. MSSQL·PG는 3개 가능 |
| `LOCATE` (SQLAlchemy `func.locate`) | 2 | — | — | — | `files.py` 매뉴얼 검색 | MSSQL `CHARINDEX`, Oracle `INSTR`, PG `POSITION`/`STRPOS` |
| `CAST(… AS UNSIGNED)` | — | 1 | — | — | 동기화 temp_code | `CAST(… AS INT/NUMBER/BIGINT)` |
| `ORDER BY (col = :x) DESC` | 2 | — | — | — | `plc_ladder_db.py` 검색 | `ORDER BY CASE WHEN col = :x THEN 0 ELSE 1 END` |
| LIKE 이스케이프(백슬래시 기본) | 1 | — | — | — | `plc_ladder_db.py` | `LIKE … ESCAPE '\'` 를 명시 |
| 자동 번호 `useGeneratedKeys` / `AUTO_INCREMENT` | — | 16 | — | 다수 | 매퍼 insert 다수 | MSSQL `IDENTITY`, Oracle 12c+ `IDENTITY`(11g 이하 시퀀스), PG `IDENTITY`/`SERIAL` — MyBatis `keyProperty`는 대부분 동작, Oracle은 `keyColumn` 필요 |
| `information_schema` (EZ BOT DB 쪽) | — | 11 | 2 | — | 동기화 컬럼 길이, 시스템 스키마 화면(`BotSysSchemaMapper`), C# 온도 스냅샷 | Oracle은 `ALL_TAB_COLUMNS`, 코멘트는 DB마다 다름 |
| DDL 전용 (`ENGINE=`, `AUTO_INCREMENT`, `ON UPDATE CURRENT_TIMESTAMP`, `COMMENT '…'`) | 6 | 2 | 1 | 106 | `docs/sql/*.sql`, `daily_rollover.py`, C# `CREATE TABLE IF NOT EXISTS` | DB별 DDL 따로. `ON UPDATE CURRENT_TIMESTAMP`는 트리거나 앱에서 |
| `INSERT IGNORE`, `REGEXP` | — | — | — | 1 / 6 | DDL 데이터 보정문 | `MERGE`·`NOT EXISTS` / `REGEXP_LIKE`(Oracle), `~`(PG), MSSQL은 없음 |
| **드라이버·연결** | `mysql+pymysql`(.env, requirements) | `mariadb-java-client`, `jdbc:mariadb` | `MySqlConnector` 18곳 | — | | 각 DB 드라이버로 교체 |

### 3-1. 문법은 같아도 결과가 달라지는 것 (가장 찾기 어려움)

| 항목 | MariaDB(지금) | 다른 DB에서 | 영향받는 곳 |
|---|---|---|---|
| **빈 문자열** | `''`과 `NULL`이 다름 | **Oracle은 `''`을 `NULL`로 저장** → `category = ''` 조건이 항상 거짓 | 매뉴얼 "미분류"(`files.py` `category == ""`), 코드 곳곳의 `''` 기본값 |
| **대소문자** | `utf8mb4_general_ci` — 비교·LIKE가 대소문자 무시 | PG·Oracle은 기본 구분, MSSQL은 데이터정렬에 따름 | 주소 검색(`M302` vs `m302` — Python은 대문자로 바꿔 넣어 대부분 안전), 사용자 ID, 코드값 비교 |
| 한글 정렬·비교 | utf8mb4 general | DB·데이터정렬마다 다름 | 목록 정렬 순서 |
| 자동 커밋·트랜잭션 격리 | InnoDB 기본(REPEATABLE READ) | MSSQL·Oracle·PG 기본 READ COMMITTED | 동시 동기화 |
| 시간대 | DB 서버 시간(`NOW()`) | DB별 시간대 설정 | 로트·알람 "오늘" 판정 (`CURDATE()`) |

### 3-2. 도구 쪽 사정

- Python: 대부분이 SQLAlchemy `text()` 원문 SQL이라 방언이 자동 변환되지 않는다. `Base.metadata.create_all()`(서버 시작 시 ORM 테이블 생성)은 타입이 이식 가능해서 문제 적음.
- 자바: MyBatis `databaseId`로 매퍼 SQL을 DB별로 나눌 수 있다. `BotAdmSysServiceImpl`은 자바 코드에서 SQL을 조립해서 별도 처리 필요.
- C#: `MySqlConnector`를 직접 쓴다. ADO.NET 공통 인터페이스로 바꾸고 DB별 SQL 분리 필요.

## 4. 결정할 것

| # | 질문 | 선택지 |
|---|---|---|
| N1 | 이번 목표 | **A: 고객사 MES(원천) DB가 MSSQL/Oracle/PostgreSQL일 때 동기화가 되게** (추천) / B: EZ BOT 자체 DB까지 바꾸기 / A 먼저, B는 나중 |
| N2 | 시험 환경 | 이 PC(103)에는 MSSQL·Oracle·PostgreSQL 시험 DB가 없다. 어디서 시험할지 — 고객 시험 DB 접속 정보를 받을지, 이 PC에 시험용 DB를 설치할지(설치는 사용자 결정) |
| N3 | 지원할 버전 | 특히 **MSSQL 2000**(공식 드라이버 미지원 추정)과 **Oracle 11g 이하**(`FETCH FIRST` 없음)를 지원해야 하는지 |
| N4 | PostgreSQL | 원천 DB로 실제 필요한지 (드라이버·분기 추가 필요) |

## 5. 같이 발견한 보안 문제 (E 보안 정리로)

- `/bot/**` 관리 경로에 서버 쪽 로그인 검사가 없는데, `previewMesTable`·`getMappingColumns`는 **화면에서 받은 테이블 이름을 그대로 SQL에 붙인다** → SQL 주입 가능성(시험하지 않음).
- 공통코드 경로(`/bot/mst/commCode/*`)도 로그인 검사가 없어 누구나 분류코드를 추가·삭제할 수 있다.
