# EZ BOT 관리 화면 UI 정리 작업 (Claude Code 지시문)

아래 내용을 그대로 Claude Code에 붙여넣어 사용하세요.
(테마는 딥 틸을 기본으로 적용하고, 기존 색(변경 전)으로 되돌릴 수 있게 테마 선택을 남깁니다.)

---

EZ BOT 관리 화면(사이드메뉴 + 메인 + 우측 챗봇 패널) 전체 UI를 아래 1~9번 기준으로 정리해줘.
기능 로직·API·DB 쿼리는 건드리지 말고 화면 표현만 바꿔줘.

## 작업 전 먼저 할 것
1. 프로젝트 전체에서 아래 항목을 검색해서 사용 위치 목록을 먼저 보여줘. 목록 확인 후 진행할게.
   - 이모지 (유니코드 이모지, 📌📋💬🔧 같은 아이콘 문자, 이모지를 넣는 JS 문자열 포함)
   - `Tabulator` / `tabulator` 사용 파일
   - `Highcharts` / `highcharts` 사용 파일
   - 폴더 아이콘으로 그리는 트리 컴포넌트 (보전이력 관리 등)
   - `font-family` 선언 위치
2. 공통 CSS 파일(없으면 새로 생성)에 변수와 공통 클래스를 모아서 각 화면이 그걸 쓰도록 해줘.
   색상은 하드코딩하지 말고 전부 변수(`--point`, `--sel`, `--grp` 등, 8번 참고)로 써서, 테마는 변수 값만 바꾸면 되게 해줘.

## 1. 이모지 제거
- 화면, 버튼, 메뉴, 카드, 챗봇 답변 템플릿, 안내 문구에 있는 이모지를 전부 제거.
- 아이콘이 꼭 필요한 자리(메뉴 아이콘 등)는 이모지 대신 텍스트만 남기거나, 이미 쓰는 아이콘 폰트/SVG가 있으면 그걸 유지.
- 파이썬 쪽 챗봇 답변 문자열(▶, 📌 등)도 이모지는 제거. 단, 답변 로직은 변경하지 말 것.

## 2. 트리 → 리스트 형태
- 폴더 아이콘 트리를 한 줄짜리 리스트 행으로 변경.
- 행 구성: `[펼침표시 +/-] 이름 ........ [하위건수] [+ 버튼]`
- 하위 항목은 왼쪽 들여쓰기(약 20~26px)로만 구분, 폴더 아이콘 없음.
- 행 높이 30px, 행 사이 얇은 구분선, 마우스오버 시 연한 배경, 선택된 행은 왼쪽 3px 강조선 + 굵게.
- "+" 버튼은 각 행 오른쪽 끝에 작은 버튼으로 (기존 "하위 항목 추가" 기능 연결).
- 기존 위/아래 순서변경 화살표(▲▼)는 유지하되 행 오른쪽, + 버튼 앞에 작게 배치.
- "MES 외 설비" 같은 구분선은 회색 배경의 구분 행으로.

## 3. Tabulator / Highcharts 제거 → 기본 테이블·차트
- Tabulator → 일반 `<table>`로 변경.
  - 정렬, 페이징, 행 클릭, 편집 등 현재 쓰고 있는 기능은 목록으로 먼저 정리해서 보여주고, 필요한 것만 간단한 JS로 구현.
  - 테이블 스타일: border-collapse, 1px 테두리, 헤더 회색 배경 + 굵게, 셀 padding 6px 8px, 숫자/코드는 가운데·텍스트는 왼쪽 정렬.
- Highcharts → 라이브러리 없이 구현(폐쇄망 배포 고려).
  - 막대: div/CSS 막대, 꺾은선(온도 추이 등): 인라인 SVG `<polyline>`.
  - 축·눈금·값 라벨·범례만 표시, 애니메이션·그라데이션 없음.
  - 기존 Y축 단위 분리, 스케일 보정 로직은 데이터 처리부에서 그대로 유지.
- 교체 후 Tabulator/Highcharts의 script/css 참조와 라이브러리 파일은 사용처가 0개인 것을 확인한 다음 제거.

## 4. 폰트
- 전역: `font-family: Arial, "Malgun Gothic", "맑은 고딕", sans-serif;`
  (영문·숫자는 Arial, 한글은 맑은고딕으로 자동 적용)
- 웹폰트(Pretendard, Noto Sans KR 등) import가 있으면 제거.
- input, button, select, textarea, table에도 `font-family: inherit` 적용.
- 기본 글자 크기 13px, 표 12px, 제목 16px 기준.

## 5. 카드 그림자 (입체감)
- 카드/패널/박스 성격의 div(설비현황 카드, 카테고리 카드, 트리 영역, 본문 패널, 챗봇 창, 모달)에 공통 클래스 `.card` 적용:
  ```css
  .card{
    background:#fff;
    border:1px solid var(--line);
    box-shadow:0 1px 2px rgba(0,0,0,.06), 0 3px 8px rgba(0,0,0,.08);
  }
  .card-h{ padding:9px 12px; border-bottom:1px solid var(--line); font-weight:bold; }
  ```
- 둥근 모서리는 0~3px로 최소화 (현재의 큰 radius 제거).
- 그림자는 위 한 가지로 통일, hover 시 그림자 커지는 효과 같은 것은 넣지 않음.

## 6. 사이드바 구조
- 좌측 상단 로고: 회사 로고색 빨강(#d7282f) 사각 마크 + "EZ BOT"(BOT만 빨강). 로고 영역 아래는 일반 회색 1px 구분선(빨간 굵은 선 없음). 로고색은 테마와 무관하게 고정.
- 사이드바는 흰 배경 + 진한 글씨(#222, 14px)로 가독성 우선.
- 분류(대메뉴)와 하위 메뉴를 확실히 구분:
  - 분류 행: 높이 36px, 14px 굵게, 테마색의 연한 띠 배경(`--grp`) + 테마색 글자(`--grp-t`), 오른쪽에 `+`/`-` 표시, 클릭하면 하위 메뉴 접기/펼치기.
  - 하위 메뉴: 높이 32px, 왼쪽 들여쓰기 26px, 14px 진한 글씨, 선택 시 연한 배경 + 굵게.
- 우측 하단 챗봇 버튼: 이모지/이미지 대신 인라인 SVG 로봇 아이콘(흰 선), 원형 테마색 버튼, 열리면 X 아이콘으로 바뀜.
- 사이드바 너비를 사용자가 직접 조절:
  - 사이드바 오른쪽 경계에 6px 드래그 핸들, 최소 160px ~ 최대 400px, 더블클릭하면 기본 220px로 복귀.
  - 너비는 CSS 변수 `--side-w`로 관리하고, 조절한 값은 사용자별로 유지(localStorage 또는 사용자 설정 테이블 중 기존 방식에 맞춰서).
- 사이드바 열기/닫기:
  - 로고 옆 "접기" 버튼으로 사이드바를 완전히 닫고, 닫힌 상태에서는 상단 헤더 왼쪽에 "메뉴 열기" 버튼 표시.
  - 기존 하단 "메뉴 접기" 버튼은 이 방식으로 대체.
  - 열림/닫힘 상태와 분류별 접힘 상태도 함께 유지.

## 7. 선택·알람 표시 방식
- 왼쪽 세로줄(border-left, inset box-shadow 등)로 강조하는 방식은 전부 제거.
- 선택된 항목(사이드 메뉴, 리스트 트리, 테이블 행, 설비 카드): 연한 배경 `var(--sel)` + 글자 굵게.
  - 어두운 사이드바의 선택 메뉴는 `rgba(255,255,255,.13)` 배경 + 흰 글자.
- 알람 항목(설비 카드, 트리 행, 챗봇 답변의 불일치 행): 연한 빨강 배경 `var(--alarm-bg)` (#fdecea) + 알람 숫자/값만 빨강 글자 `var(--alarm)`.
- 선택과 알람이 동시에 해당되면 알람 배경을 우선.

## 8. 테마 (기본: 딥 틸)
- 공통 CSS에 아래 변수를 정의하고, `<body>`(또는 `<html>`)의 `data-theme` 값으로 전환.
- 기본값은 `teal`(딥 틸). 테마 선택 드롭다운이 있다면 순서는 보라 → 자주 → 딥 틸 → 올리브 → 먹색+테라코타 → **변경 전(기존)** 으로, "변경 전"은 맨 마지막.
- 선택한 테마는 사용자별로 유지(localStorage 또는 사용자 설정 테이블, 기존 방식에 맞춰서).

```css
:root, [data-theme="teal"]{   /* 딥 틸 (기본) */
  --point:#2c6e74; --point-hover:#245b60; --point-rgb:44,110,116;
  --grp:#e2eeef; --grp-t:#1d5257; --sel:#e7f1f1; --th:#f2f6f6;
}
[data-theme="purple"]{ --point:#5b4b8a; --point-hover:#4b3e73; --point-rgb:91,75,138;  --grp:#ebe8f3; --grp-t:#3f3366; --sel:#efecf6; --th:#f4f3f8; }
[data-theme="wine"]  { --point:#8a3a63; --point-hover:#733052; --point-rgb:138,58,99;  --grp:#f3e6ed; --grp-t:#6a2549; --sel:#f6ebf1; --th:#f8f3f6; }
[data-theme="olive"] { --point:#5f6b3a; --point-hover:#4e5830; --point-rgb:95,107,58;  --grp:#eaeddf; --grp-t:#454e28; --sel:#eef0e4; --th:#f5f6f0; }
[data-theme="terra"] { --point:#a4553a; --point-hover:#8a4630; --point-rgb:164,85,58;  --grp:#f2e7e2; --grp-t:#7a3d27; --sel:#f6ece7; --th:#f6f3f1; }
[data-theme="legacy"]{ --point:#3b82f6; --point-hover:#2563eb; --point-rgb:59,130,246; --grp:#eef4fe; --grp-t:#1d4ed8; --sel:#e8f0fe; --th:#f5f8fc; } /* 변경 전 */

:root{ /* 테마와 무관한 공통값 */
  --brand:#d7282f; --bg:#f1f2f4; --line:#d6d9de; --text:#222; --sub:#666;
  --alarm-bg:#fdecea; --alarm:#c0392b; --ok-bg:#eaf5ec; --ok:#2e7d32;
}
```

## 9. 부트스트랩 컴포넌트에 테마 반영
부트스트랩 기본 파랑(#0d6efd / #007bff)이 화면에 남지 않도록, 부트스트랩 CSS **다음에** 불러오는 `theme-bootstrap.css`를 만들어 덮어써줘.
먼저 프로젝트의 부트스트랩 버전(4 / 5)을 확인하고 해당 버전 방식으로 작성.

반영 대상과 기준:
| 대상 | 적용 |
|---|---|
| `.btn-primary` | 배경·테두리 `--point`, hover/active `--point-hover`, 글자 흰색 |
| `.btn-outline-primary` | 테두리·글자 `--point`, hover 시 배경 `--point` + 흰 글자 |
| `.btn-secondary`, `.btn-light`, `.btn-outline-secondary` | 흰 배경 + `--line` 테두리 + `#222` 글자 (일반 버튼) |
| `.btn-danger` | `--alarm` 계열 유지 (삭제 버튼 전용) |
| `.btn` 공통 | `border-radius:2px`, 그림자·그라데이션 없음, `font-family:inherit` |
| `:focus` / `.form-control:focus`, `.form-select:focus` | 테두리 `--point`, 포커스 링 `rgba(var(--point-rgb), .25)` |
| `.form-check-input:checked` | 배경·테두리 `--point` |
| `.nav-tabs .nav-link.active` | 글자 `--text` 굵게, 비활성 탭 글자 `--sub`, 링크 hover `--point` |
| `.nav-pills .nav-link.active`, `.list-group-item.active`, `.dropdown-item.active/:active` | 배경 `--sel`, 글자 `--grp-t` 굵게 (진한 색 채우기 대신 연한 배경) |
| `.page-link` | 글자 `--point`, `.page-item.active .page-link` 배경·테두리 `--point` |
| `.badge.bg-primary` / `.badge-primary` | `--point` |
| `.table` 헤더(`thead th`) | 배경 `--th`, 테두리 `--line` / `.table-active`, 선택 행 배경 `--sel` |
| `.modal-header` | 배경 `--point`, 흰 글자, `.btn-close`는 흰색(`filter:invert(1)`) |
| `.progress-bar`, `.spinner-border.text-primary` | `--point` |
| `.text-primary`, `.bg-primary`, `.border-primary`, `a` 링크 | `--point` |
| `.alert-danger` 등 알람 표시 | 연한 빨강 `--alarm-bg` + `--alarm` 글자 |

부트스트랩 5 예시:
```css
.btn-primary{
  --bs-btn-bg:var(--point); --bs-btn-border-color:var(--point);
  --bs-btn-hover-bg:var(--point-hover); --bs-btn-hover-border-color:var(--point-hover);
  --bs-btn-active-bg:var(--point-hover); --bs-btn-active-border-color:var(--point-hover);
  --bs-btn-disabled-bg:var(--point); --bs-btn-disabled-border-color:var(--point);
}
.btn-outline-primary{
  --bs-btn-color:var(--point); --bs-btn-border-color:var(--point);
  --bs-btn-hover-bg:var(--point); --bs-btn-hover-border-color:var(--point);
  --bs-btn-active-bg:var(--point-hover); --bs-btn-active-border-color:var(--point-hover);
}
:root{ --bs-primary:var(--point); --bs-primary-rgb:var(--point-rgb); --bs-link-color:var(--point); --bs-link-hover-color:var(--point-hover);
       --bs-font-sans-serif:Arial,"Malgun Gothic","맑은 고딕",sans-serif; --bs-border-radius:2px; }
.form-control:focus,.form-select:focus{ border-color:var(--point); box-shadow:0 0 0 .2rem rgba(var(--point-rgb),.25); }
.form-check-input:checked{ background-color:var(--point); border-color:var(--point); }
.page-link{ color:var(--point); }
.page-item.active .page-link{ background-color:var(--point); border-color:var(--point); }
```
부트스트랩 4는 CSS 변수가 없으므로 같은 대상에 `background-color`/`border-color`를 직접 `var(--point)`로 지정하고, `:hover`, `:active`, `:not(:disabled):not(.disabled):active`, `.show > .dropdown-toggle`, `:focus` 상태까지 모두 덮어써줘.

- 완료 후 프로젝트 전체에서 `#0d6efd`, `#007bff`, `#0b5ed7`, `#0056b3`, `#3b82f6`, `#2563eb`, `rgb(13, 110, 253)` 같은 파랑 하드코딩을 검색해서 남은 곳을 변수로 바꿔줘 (단, `legacy` 테마 변수 정의는 제외).
- 테마를 바꿔가며 버튼·입력창 포커스·탭·페이징·모달·체크박스에 파랑이 남아있지 않은지 확인.

## 마무리
- 변경한 파일 목록과 화면별 변경 요약을 표로 정리해줘.
- 메인, 보전이력 관리, 대화 이력, 매뉴얼 관리, 챗봇 패널 화면에서 깨진 곳이 없는지 확인해줘.
