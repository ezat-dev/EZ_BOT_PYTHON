# 화면 구조도 다시 만들기

`../system-screens.html`은 코드를 따라가서 자동으로 만든 파일입니다. 화면·API·테이블이 바뀌면 다시 만드세요.

```
cd ez_bot_master
venv/Scripts/python.exe -X utf8 ez_bot/reports/tools/screen_map.py . screens.json ez_bot/reports/tools/db_tables.json
venv/Scripts/python.exe -X utf8 ez_bot/reports/tools/make_html.py screens.json ez_bot/reports/system-screens.html
```

- `screen_map.py`: React 메뉴·import → Java 컨트롤러·서비스·Mapper → Python 라우터·함수 → 테이블을 따라가 JSON으로 저장합니다.
- `make_html.py`: JSON을 외부 파일 없는 HTML 한 장으로 만듭니다.
- `db_tables.json`: 챗봇 DB 테이블 이름과 주석. 테이블이 새로 생기면 이 파일에도 추가해야 구조도에 나옵니다.
- 변수로 조립하는 SQL이나 동적 호출은 빠질 수 있습니다.
