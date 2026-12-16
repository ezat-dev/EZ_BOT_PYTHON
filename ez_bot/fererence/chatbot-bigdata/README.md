# 챗봇 ↔ EZ BigData 수집기 연동 패키지

챗봇(백엔드 Java/Spring Boot, 프런트 React)에서 PLC 수집 데이터(현재값·과거값)를 읽어
래더 신호 표시, 예지보전 답변 등에 쓰기 위한 파일 모음입니다.

```
React (브라우저) ──► 챗봇 백엔드 /api/bigdata/**  ──►  수집기 http://192.168.1.102:8090/api/v1/**
                     (로그인·권한은 챗봇 것 사용)        (API 키 인증, 조회만 가능, PLC 쓰기 없음)
```
**API 키는 백엔드에만 둡니다.** React에서 수집기를 직접 부르지 마세요(키가 노출되고, 수집기도 CORS를 허용하지 않습니다).

## 폴더 구성

| 경로 | 내용 | 어디에 |
|---|---|---|
| `secret/read-api-chatbot.key` | **API 키 (비밀)** | 챗봇 서버 환경 변수 `BIGDATA_API_KEY` 로 옮긴 뒤 이 파일은 삭제 |
| `config/application-bigdata.yml` | 수집기 주소·키 설정 | 백엔드 `application.yml` 에 병합 |
| `config/bigdata.env.example` | 환경 변수 설정 예 (Windows/Linux/Docker) | 참고 |
| `backend/src/main/java/com/chatbot/bigdata/` | `BigDataClient`(API 클라이언트), `BigDataConfig`(빈 등록), `BigDataController`(React용 엔드포인트) | 백엔드 소스에 복사, **패키지명은 챗봇 프로젝트에 맞게 변경** |
| `frontend/src/bigdata/` | `bigdataApi.js`, `useLadderValues.js`(현재값 폴링 훅), `LadderSignal.jsx`(신호 표시), `LadderPanelExample.jsx`(사용 예) | 프런트 소스에 복사 |
| `test/connection-test.ps1` / `.sh` | 챗봇 서버에서 수집기 접속 확인 | 적용 전에 먼저 실행 |
| `API-명세.md` | 수집기 API 전체 설명 (파라미터, 응답, 오류) | 참고 |
| `온도-주소.md` | **설비 파라미터 주소표 (온도·속도·CP 현재값/설정값, 2026-12-07 지정 30개)**: 조회·변경 API, 근거(코멘트/임의지정), 샘플데이터 범위 | 값 표시·주소 지정할 때 |
| `시뮬레이터-패널.md` | **시험용** 시뮬레이터 값 변경 화면(iframe): 알람 배너·온도 추세 알림 시험 방법 | 시험할 때 |
| `secret/sim-panel-chatbot.key` | 시뮬레이터 패널 키 (비밀, 시험용) | 챗봇 서버 환경 변수 `BIGDATA_SIM_PANEL_KEY` — 운영에서는 넣지 않음 |
| `backend/.../SimPanelController.java`, `frontend/.../SimPanelFrame.jsx` | 시험용: iframe 주소 전달 + 수집기 화면 중계(내부·외부 접속 모두 가능) | 시험 환경에만 |

## 적용 순서

1. **접속 확인** (챗봇 서버에서)
   - Windows: `powershell -ExecutionPolicy Bypass -File test\connection-test.ps1`
   - Linux: `sh test/connection-test.sh`
   - "포트 연결 안 됨"이면 수집기 PC(192.168.1.102)의 방화벽 TCP 8090 인바운드에 챗봇 서버 IP를 허용해야 합니다(수집기 담당자에게 요청).
2. **키 등록**: `secret/read-api-chatbot.key` 의 한 줄을 챗봇 서버 환경 변수 `BIGDATA_API_KEY` 로 설정 → 키 파일 삭제.
3. **백엔드**
   - `backend/.../*.java` 3개 복사 (패키지명 변경). 필요 라이브러리: Spring Boot Web (Jackson 포함) — 추가 의존성 없음.
   - `application.yml` 에 `config/application-bigdata.yml` 내용 추가.
   - 챗봇의 기존 인증(Spring Security 등)을 `/api/bigdata/**` 에도 적용.
   - 확인: `GET http://<챗봇서버>/api/bigdata/hierarchy`
4. **프런트**
   - `frontend/src/bigdata/` 복사. 백엔드가 다른 도메인이면 `bigdataApi.js` 의 `BASE` 수정.
   - 사용: `const { byAddress, plc } = useLadderValues(3, ["X8", "D100"]);` → `<LadderSignal address="X8" v={byAddress["X8"]} />`

## 챗봇에서 자주 쓸 호출 (백엔드 BigDataClient)

| 용도 | 코드 |
|---|---|
| 설비 구조 (그룹→설비→PLC, 연결 상태) | `client.hierarchy()` |
| 코멘트로 태그 찾기 ("버킷 하강") | `client.tags(Scope.group(1), "버킷")` |
| 래더 신호 현재값 | `client.valuesByAddress(3, List.of("X8", "D100"))` |
| 설비 전체 현재값 | `client.values(Scope.unit(1), List.of())` |
| 예지보전 추세 (7일, 10분 평균) | `client.history(3, List.of("D100"), "-7d", "now", "10m")` |
| 설비별 온도·속도·CP 현재값/설정값 | `client.params(Scope.unit(1), "CP", true)` (kind null = 전체, `GET /api/bigdata/params?unit=1&kind=CP`) |
| 설비별 온도 (예전 이름, 전체 구분) | `client.tempPoints(Scope.unit(1), true)` |
| **설정값 쓰기 (PLC에 씀, 관리자만)** | `client.writeSetpoint(1, 850, 사용자, true)` 로 확인 → `client.writeSetpoint(1, 850, 사용자, false)` (`온도-주소.md` 6장) |
| 설정값 쓰기 이력 | `client.setpointWrites(null, 1, 50)` |
| 온도 주소 지정/변경 (관리자) | `client.saveTempPoint(Map.of("pointId", 1, "pvAddress", "D2301", "user", 사용자))` |

- 래더 매칭 키: `address` (PLC 디바이스 번호, 예: X8, M100, D100). `name` 은 PLC 코멘트.
- `quality`: 0 정상 / 1 통신 끊김 / 2 범위 밖 / 3 지연 — 0이 아니면 "신뢰 불가"로 표시.
- `notCollected`: 요청했지만 수집하지 않는 주소 → 수집기 관리 화면(태그 탭)에서 "수집 사용"으로 바꾸면 들어옵니다.
- PLC 번호(equipId) 현재 구성: 메시벨트로 1호기 = 3 메인 / 6 서브, 배치로 1호기 = 4 TF#1 / 7 침탄로#1, 공통연속로 1호기 = 5 CCF / 8 CM.
  (번호는 `hierarchy()` 로 항상 조회 가능하니 코드에 고정하지 않는 것을 권장)

## 주의
- 알람은 지금처럼 PLC 알람 비트로 판단하고, **온도·속도·CP는 `params()`(= `tempPoints()`)의 주소표**를 기준으로 하세요. 코드에 주소를 고정하지 마세요 (`온도-주소.md` 4장).
- 온도 주소 변경(POST/DELETE `/api/bigdata/temp-points`)은 챗봇 관리자 권한으로 막으세요. 수집기 쪽 허용은 `api.write.keys=chatbot`.
- 지금 수집기는 **개발 PC + PLC 시뮬레이터**입니다. 값은 실제 설비 값이 아니며, 운영 수집기로 옮기면 `base-url` 과 키만 바꾸면 됩니다.
- 키가 유출되면 수집기 PC에서 `D:\Dev\DB\secrets\read-api.keys` 의 `chatbot` 줄을 지우고 새 키를 발급받으세요.
- 백엔드 컨트롤러는 주소 형식(영문·숫자·`. \ : _`)만 통과시킵니다. OPC UA 노드 주소(`ns=2;s=...`)를 쓰게 되면 `ADDRESS` 패턴을 넓히세요.
