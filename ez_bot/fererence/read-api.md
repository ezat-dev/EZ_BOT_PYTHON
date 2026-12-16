# 읽기 전용 API (/api/v1) — 챗봇 · 외부 프로그램 연동

수집기가 **무엇을 수집하는지(그룹 → 설비 → PLC → 태그)**와 **현재값 / 과거값**을 JSON으로 돌려줍니다.
PLC에 쓰거나 마스터를 바꾸는 기능은 없습니다.

- 주소: `http://<수집기 PC>:8090/api/v1/...` (개발 PC 기준. `http.bind=0.0.0.0`, 방화벽 8090은 `deploy/windows/lan_access.ps1`)
- 인증: 모든 요청에 API 키 — `Authorization: Bearer <키>` (또는 `X-API-Key: <키>`)
- GET만 됩니다. 응답은 UTF-8 JSON, 시각은 epoch 밀리초(UTC 기준 숫자, 화면에서 KST로 표시)입니다.
- **브라우저(React)에서 직접 부르지 마세요.** 키가 사용자에게 노출됩니다. React → 챗봇 백엔드(Java) → 이 API 순서로 부릅니다.
  그래서 CORS 헤더도 일부러 넣지 않았습니다.

## 1. API 키

```bat
jre\bin\java -jar collector.jar --config config\collector.properties --new-api-key chatbot --out D:\Dev\DB\secrets\read-api-chatbot.key
```

- 키 원문은 `--out` 파일에만 쓰이고(없으면 화면에 한 번 표시), 수집기에는 해시만 남습니다: `<secrets>\read-api.keys`.
- 재시작 없이 바로 쓸 수 있습니다. **키 폐기**: `read-api.keys`에서 그 줄을 지우면 즉시 막힙니다.
- 시스템마다 다른 이름으로 따로 발급하세요(chatbot, mes ...). 키 파일은 챗봇 백엔드 설정(환경 변수 등)으로 옮기고 원본 파일은 지워도 됩니다.
- 개발 PC에는 `chatbot` 키가 `D:\Dev\DB\secrets\read-api-chatbot.key`에 만들어져 있습니다.

## 2. 엔드포인트

(아래 JSON의 ID·코드·값은 형식을 보여 주는 예시입니다.)

공통 범위 파라미터(쉼표로 여러 개): `group=1`, `unit=1`, `equip=3` — 없으면 수집 중인 PLC 전체.
태그 고르기: `address=X0,D100`(대소문자 무시), `tagId=300001,300002`, `q=버킷`(이름·주소 부분 일치).

### GET /api/v1/hierarchy
그룹, 설비(units), PLC(plcs: 역할, 소속, 연결 상태, 수집 태그 수). 30초 캐시.
```json
{"groups":[{"groupId":1,"code":"MESH","name":"메시벨트로"}],
 "units":[{"unitId":1,"groupId":1,"code":"MESH-01","name":"메시벨트로 1호기"}],
 "plcs":[{"equipId":3,"role":"메인 PLC","unitId":1,"groupId":1,"plcType":"MELSEC","connected":true,"lastOk":1795754863009,"tagCount":2356}]}
```

### GET /api/v1/tags
수집 중인 태그 목록(수집 제외 태그는 빠짐). 래더의 디바이스 번호 = `address`, 코멘트 = `name`.
```json
{"count":2,"tags":[{"equipId":3,"tagId":300009,"address":"X8","name":"X8","unit":null,"description":"메인_1호기 / MAIN",
                    "dataType":"BOOL","storeMode":"ON_CHANGE","periodMs":1000}]}
```

### GET /api/v1/values  — 현재값 (DB를 거치지 않음)
수집기가 PLC에서 **마지막으로 읽은 값**을 메모리에서 바로 돌려줍니다(태그 주기만큼 최신, 보통 1초 이내).
```
GET /api/v1/values?equip=3&address=X8,D100
```
```json
{"now":1795754863500,
 "plcs":[{"equipId":3,"connected":true,"lastOk":1795754863009}],
 "count":2,
 "values":[{"equipId":3,"tagId":300009,"address":"X8","name":"X8","dataType":"BOOL","value":0.0,"quality":0,"ts":1795754863009},
           {"equipId":3,"tagId":300517,"address":"D100","name":"D100","dataType":"INT16","value":384.0,"quality":0,"ts":1795754863009}],
 "notCollected":["X0"]}
```
- `value`: 공학값(scale/offset 적용). BOOL은 0/1. ALARM 태그는 1 = 알람 중.
- `quality`: 0 정상, 1 통신 끊김(값은 마지막 정상값 유지), 2 범위 밖, 3 지연. `ts`가 null이면 아직 한 번도 못 읽음.
- `notCollected`: 요청했지만 수집 대상이 아닌 주소/ID(등록 안 됨, 수집 제외, 다른 PLC). 관리 화면 태그 탭에서 "수집 사용"으로 바꾸면 들어옵니다.
- `group=1`처럼 범위만 주면 그 범위의 모든 태그(수천 개)를 한 번에 받습니다. 래더 한 화면이면 `address=`로 필요한 것만 받으세요.

### GET /api/v1/history  — 과거값 (InfluxDB)
```
GET /api/v1/history?equip=3&address=D100,X8&from=-6h&every=1m
```
- `equip` 하나 + `address`/`tagId` 최대 50개.
- `from`/`to`: `now`, `-15m`, `-2h`, `-7d`, `2026-11-27T09:00`(KST), `2026-11-27`, ISO-8601(+09:00), epoch ms. 기본 from=-1h, to=now. 최대 31일.
- `every`(선택): `10s`, `1m`, `1h` ... 주기 태그는 평균, 변화 태그는 구간 마지막 값. 알람은 묶지 않음(event_type 1 발생, 2 해제, 3 시작 시 활성).
- 한 번에 최대 100,000점. 넘으면 400 — 범위를 줄이거나 `every`를 주세요.
```json
{"equipId":3,"from":1795732000000,"to":1795753600000,"every":"1m","count":360,
 "series":[{"tagId":300517,"address":"D100","name":"D100","storeMode":"PERIODIC","field":"value",
            "points":[[1795732060000,421.5],[1795732120000,418.0]]}]}
```
- 변화 저장(ON_CHANGE) 태그는 바뀐 시점만 점이 있습니다(그 사이는 직전 값이 유지된 것).

### GET · POST · DELETE /api/v1/temp-points  — 설비별 온도 주소 표
설비마다 어떤 PLC 주소가 어떤 온도(소입1존 …)인지와 현재값, 시뮬레이터 샘플데이터 범위. **이 API에서 유일하게 변경이 되는 곳**이며
(MariaDB `temp_point` 표와 수집 태그 목록만 바뀜, PLC 쓰기 없음), 변경은 수집기 설정 `api.write.keys`에 키 이름이 있어야 합니다.
```
GET  /api/v1/temp-points?unit=1
POST /api/v1/temp-points   {"pointId":3,"pvAddress":"D2303","user":"홍길동"}
```
자세한 내용: `temp-points.md` (챗봇 패키지: `온도-주소.md`).

### PLC 파일: 프로그램 원본 · I/O·판넬 도면 · I/O 표 (2026-12-14)

수집기 관리화면(태그 탭 → **도면·파일**)과 이지봇 'PLC/도면 관리'가 **같은 보관소**를 씁니다. 보관 위치는 `paths.plcFiles`입니다(비우면 `paths.buffer` 옆 `plc-files`). 목록은 그 폴더의 `index.json`에 있습니다.

| kind | 내용 | 확장자 |
|---|---|---|
| `PROGRAM` | PLC 프로그램 원본. 관리화면 'PLC 프로그램으로 등록'을 적용하면 함께 보관됩니다. 새로 올리면 이전 것은 이력이 됩니다 | gxw, csv |
| `IO_PDF` | I/O·판넬 도면 PDF. CAD에서 내보낸 PDF여야 글자를 읽을 수 있습니다 | pdf |
| `IO_CAD` | CAD 원본 (내려받기용) | dwg, dxf, dwf, zip |
| `IO_TABLE` | I/O 표. PLC당 하나입니다 | csv |

같은 이름의 도면을 다시 올리면 새 판이 되고 이전 판은 이력(`active:false`)으로 남습니다. 삭제해도 목록에서만 빠지고 파일은 디스크에 남습니다. 파일당 최대 60 MB입니다.

```
GET  /api/v1/files?equip=3&kind=PROGRAM&all=1     목록 (all=1: 이력 포함). sha256으로 바뀐 것만 다시 받으면 됩니다
GET  /api/v1/files/{id}                           파일 원본. 헤더 X-Content-SHA256
GET  /api/v1/comments?equip=3                     프로그램의 디바이스 코멘트 전부 (수집 제외 주소 포함)
GET  /api/v1/io-points?equip=3                    현재 I/O 표의 줄: address, name, terminal, wire, common, power, page, note
POST /api/v1/files                                올리기 (api.write.keys 에 있는 키만)
     {"equip":3, "kind":"IO_PDF", "note":"개정", "user":"홍길동", "files":[{"name":"IO.pdf", "data":"<base64>"}]}
POST /api/v1/files/{id}/delete                    목록에서 빼기 (api.write.keys 에 있는 키만)
```

- API로 올린 `PROGRAM`은 보관만 합니다. 수집 태그 등록은 관리화면 'PLC 프로그램으로 등록'에서 합니다.
- I/O 표 CSV의 머리글은 한글 또는 영문으로 씁니다(주소/address만 필수). 엑셀에서 CSV로 저장한 파일(CP949 또는 UTF-8)을 그대로 올리면 됩니다.

### 오류
`401` 키 없음/틀림 · `400` 파라미터 오류(`{"error":"..."}`) · `403` 이 키는 변경 불가(temp-points) · `405` GET 아님 · `503` 수집기에 키가 하나도 없음.

## 3. Java 백엔드 예제 (JDK 11+ HttpClient, Jackson)

```java
public final class BigDataClient {
    private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build();
    private final ObjectMapper om = new ObjectMapper();
    private final String base;   // http://192.168.x.x:8090
    private final String key;    // 환경 변수 등에서 읽기 (코드/깃에 넣지 말 것)

    public BigDataClient(String base, String key) { this.base = base; this.key = key; }

    private JsonNode get(String pathAndQuery) throws IOException, InterruptedException {
        HttpRequest req = HttpRequest.newBuilder(URI.create(base + pathAndQuery))
                .timeout(Duration.ofSeconds(10))
                .header("Authorization", "Bearer " + key)
                .GET().build();
        HttpResponse<String> r = http.send(req, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
        if (r.statusCode() != 200) throw new IOException("bigdata api " + r.statusCode() + ": " + r.body());
        return om.readTree(r.body());
    }

    /** 래더 화면에 표시할 현재값: 주소 -> 값 */
    public Map<String, JsonNode> current(int equipId, List<String> addresses) throws Exception {
        String q = URLEncoder.encode(String.join(",", addresses), StandardCharsets.UTF_8);
        Map<String, JsonNode> out = new LinkedHashMap<>();
        for (JsonNode v : get("/api/v1/values?equip=" + equipId + "&address=" + q).get("values")) out.put(v.get("address").asText(), v);
        return out;
    }

    /** 예지보전용 추세: 최근 7일, 10분 평균 */
    public JsonNode trend(int equipId, String address) throws Exception {
        return get("/api/v1/history?equip=" + equipId + "&address=" + URLEncoder.encode(address, StandardCharsets.UTF_8)
                + "&from=-7d&every=10m");
    }
}
```

React 쪽은 챗봇 백엔드에 만든 엔드포인트(예: `/chatbot/plc/3/values?address=X8,D100`)를 1~2초 간격으로 부르거나
백엔드에서 SSE/WebSocket으로 밀어 주면 됩니다. 래더 접점/코일 표시는 `address`로 매칭하고, `quality != 0`이면 회색(신뢰 불가)으로 그리는 것을 권장합니다.

## 4. 운영 메모

- 현재값은 수집기 메모리 값이라 수집 중지/재시작 직후에는 `ts`가 null일 수 있습니다(첫 읽기 후 채워짐).
- 요청 부하: values는 메모리 조회라 가볍습니다. history는 InfluxDB 조회라 넓은 범위·많은 태그는 `every`를 꼭 주세요.
- 키 거부는 수집기 로그에 IP별 1분 1회 경고로 남습니다.
