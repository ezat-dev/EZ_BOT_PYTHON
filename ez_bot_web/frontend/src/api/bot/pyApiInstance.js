import axios from 'axios';
import { serverUrl } from '../accessHost';

/* ===========================================================================
   EZ BOT Python API 서버 직통 인스턴스.

   ez_bot(JSP)에서는 화면마다 PY_API = "${EZBOT_PYTHON_URL}/api"를 박아 두고
   $.ajax로 바로 불렀다. 리액트에서도 자바를 거치지 않고 바로 부른다 —
   그래서 Python 서버 쪽에 이 프론트 오리진(5051)에 대한 CORS 허용이 있어야 한다.

   주소는 접속한 곳에 따라 고른다(판정은 ../accessHost.js).
     - 내부(localhost, 127.x, 10.x, 172.16~31.x, 192.168.x)로 들어오면
       VITE_EZBOT_PY_API_URL / VITE_EZBOT_CHAT_URL (예: 192.168.1.103:8082, :5173)
     - 그 밖(ezat.iptime.org 등 외부 도메인)으로 들어오면
       VITE_EZBOT_PY_API_URL_EXTERNAL / VITE_EZBOT_CHAT_URL_EXTERNAL
       — 비워 두면 접속한 도메인 그대로에 외부 포트(Python 1038, 챗봇 1035 — ez_bot ezbot.properties와 같음)
   내부용 값이 비어 있으면 프론트와 같은 호스트의 8082/api, 5173을 본다.

   세션 쿠키는 보내지 않는다 — Python 쪽은 user_id를 파라미터로 받는 방식이라 쿠키를 보지 않는다.
   =========================================================================== */

const env = import.meta.env;
const pyApiUrl = serverUrl({
  internal: env.VITE_EZBOT_PY_API_URL, external: env.VITE_EZBOT_PY_API_URL_EXTERNAL,
  internalPort: 8082, externalPort: 1038, suffix: '/api',
});
const chatUrl = serverUrl({
  internal: env.VITE_EZBOT_CHAT_URL, external: env.VITE_EZBOT_CHAT_URL_EXTERNAL,
  internalPort: 5173, externalPort: 1035,
});

/** Python 서버 루트(뒤의 /api 뺀 것) — 원본 EZBOT_PYTHON_URL과 같다. */
export const PY_SERVER_URL = String(pyApiUrl).replace(/\/+$/, '').replace(/\/api$/, '');

/**
 * 챗봇 UI(Vite, ez_bot의 EZBOT_VITE_URL) — 플로팅 챗봇 창이 iframe으로 띄운다.
 * 원본은 /ez_bot/chatbot(JSP)이 이 주소를 한 번 더 감쌌지만, 챗봇 UI는 window.top으로만 메시지를
 * 보내므로 감싸지 않고 바로 띄운다.
 */
export const CHAT_UI_URL = String(chatUrl).replace(/\/+$/, '');

const pyApiInstance = axios.create({
  baseURL: pyApiUrl,
  timeout: 30000,
});

export default pyApiInstance;
