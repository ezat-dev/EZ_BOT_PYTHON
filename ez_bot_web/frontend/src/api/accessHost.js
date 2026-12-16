/* ===========================================================================
   접속한 주소(내부/외부)에 따라 서버 주소를 고른다.

   내부(localhost, 127.x, 10.x, 172.16~31.x, 192.168.x)로 들어오면 원래 포트를,
   그 밖(ezat.iptime.org 등)으로 들어오면 공유기 포트포워딩의 외부 포트를 쓴다.

     서버                 내부 포트   외부 포트   공유기 규칙
     ez_mate 프론트       5051        1051        EZ_MATE_WEB_FRONT
     ez_mate 백엔드       8081        1058        EZ_MATE_WEB_BACK
     C# PLC API           5050        1050        EZ_MATE_WEB_API
     EZ BOT Python API    8082        1038        (ez_bot ezbot.properties)
     EZ BOT 챗봇 UI       5173        1035        (ez_bot ezbot.properties)

   각 서버는 .env로 통째로 정할 수도 있다(내부용 / *_EXTERNAL 외부용). 비워 두면 위 표대로
   "접속한 호스트 + 포트"를 쓴다.
   =========================================================================== */

export const ACCESS_HOST = window.location.hostname;

/** 내부망 주소로 접속했는지 — 아니면 공유기 포트포워딩을 거친 외부 접속으로 본다 */
export function isInternalHost(h) {
  if (h === 'localhost' || h === '::1' || h === '[::1]') return true;
  const m = /^(\d+)\.(\d+)\.\d+\.\d+$/.exec(h);
  if (!m) return false;
  const [a, b] = [Number(m[1]), Number(m[2])];
  return a === 127 || a === 10 || (a === 192 && b === 168) || (a === 172 && b >= 16 && b <= 31);
}

export const IS_EXTERNAL_ACCESS = !isInternalHost(ACCESS_HOST);

/**
 * @param internal  내부 접속일 때 쓸 .env 값(비면 접속한 호스트 + internalPort)
 * @param external  외부 접속일 때 쓸 .env 값(비면 접속한 호스트 + externalPort)
 * @param suffix    기본 주소 뒤에 붙일 경로(예: '/api')
 */
export function serverUrl({ internal, external, internalPort, externalPort, suffix = '' }) {
  if (IS_EXTERNAL_ACCESS) return external || `http://${ACCESS_HOST}:${externalPort}${suffix}`;
  return internal || `http://${ACCESS_HOST}:${internalPort}${suffix}`;
}
