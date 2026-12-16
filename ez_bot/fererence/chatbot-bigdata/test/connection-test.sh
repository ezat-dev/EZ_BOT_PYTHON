#!/bin/sh
# 챗봇 서버(Linux)에서 수집기 API 접속 확인. 키는 출력하지 않습니다.
#   BIGDATA_API_KEY=... ./connection-test.sh [http://192.168.1.102:8090]
#   (환경 변수가 없으면 ../secret/read-api-chatbot.key 를 읽음)
BASE="${1:-http://192.168.1.102:8090}"
DIR="$(cd "$(dirname "$0")" && pwd)"
KEY="${BIGDATA_API_KEY:-$(head -n1 "$DIR/../secret/read-api-chatbot.key" 2>/dev/null | tr -d '\r\n ')}"
[ -n "$KEY" ] || { echo "키가 없습니다 (BIGDATA_API_KEY 또는 secret/read-api-chatbot.key)"; exit 1; }

echo "1) /api/v1/hierarchy"
code=$(curl -s -o /tmp/bigdata_h.json -w '%{http_code}' -H "Authorization: Bearer $KEY" "$BASE/api/v1/hierarchy") || { echo "연결 실패: 방화벽(8090)/네트워크 확인"; exit 1; }
echo "   HTTP $code"; [ "$code" = 200 ] || { cat /tmp/bigdata_h.json; echo; exit 1; }
head -c 600 /tmp/bigdata_h.json; echo; echo
echo "2) /api/v1/values?equip=3&address=X8,D100"
curl -s -H "Authorization: Bearer $KEY" "$BASE/api/v1/values?equip=3&address=X8,D100"; echo
rm -f /tmp/bigdata_h.json
echo "완료"
