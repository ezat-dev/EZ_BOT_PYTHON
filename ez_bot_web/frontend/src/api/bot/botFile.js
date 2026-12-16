import axiosInstance from '../axiosInstance';
import { BotApiError } from './botApi';

/* ===========================================================================
   EZ BOT 파일 내려받기/올리기 공통.

   ez_bot(JSP)은 엑셀 내려받기를 location.href = url 로 했다. 리액트는 백엔드와 오리진이
   달라서(5051 ↔ 8081) 그렇게 하면 화면이 백엔드 주소로 넘어가 버리고, 실패해도 알 수가 없다.
   그래서 axios로 받아 브라우저 다운로드로 넘긴다. 파일명은 서버의 Content-Disposition을 쓴다
   (CorsConfig에서 이 헤더를 노출해 두었다).
   =========================================================================== */

function filenameFrom(disposition, fallback) {
  if (!disposition) return fallback;
  const star = disposition.match(/filename\*\s*=\s*(?:UTF-8'')?([^;]+)/i);
  if (star) {
    try { return decodeURIComponent(star[1].trim().replace(/^"|"$/g, '')); } catch { /* 아래로 */ }
  }
  const plain = disposition.match(/filename\s*=\s*"?([^";]+)"?/i);
  if (plain) {
    try { return decodeURIComponent(plain[1].trim()); } catch { return plain[1].trim(); }
  }
  return fallback;
}

/** 오류일 때 서버는 JSON(ApiResponse)을 보내는데, blob으로 받았으니 다시 읽어 문구를 꺼낸다. */
async function errorFromBlob(err) {
  const data = err?.response?.data;
  if (data instanceof Blob) {
    try {
      const body = JSON.parse(await data.text());
      if (body?.message) return new BotApiError(body.message, body.code);
    } catch { /* JSON이 아니면 아래로 */ }
  }
  if (!err?.response) return new BotApiError('서버에 연결할 수 없습니다.', 'NETWORK');
  return new BotApiError(`내려받기 실패 (HTTP ${err.response.status})`, String(err.response.status));
}

/**
 * GET으로 파일을 받아 브라우저 다운로드를 띄운다.
 * @param fallbackName 서버가 파일명을 안 주면 쓸 이름
 */
export async function botDownload(url, params, fallbackName = 'download') {
  let res;
  try {
    res = await axiosInstance.get(url, { params, responseType: 'blob', timeout: 120000 });
  } catch (err) {
    throw await errorFromBlob(err);
  }
  // 200인데 JSON이 왔다면 서버가 success:false로 답한 것이다
  if (res.data?.type?.includes('application/json')) {
    const body = JSON.parse(await res.data.text());
    if (body?.success === false) throw new BotApiError(body.message || '내려받기 실패', body.code);
  }
  const name = filenameFrom(res.headers['content-disposition'], fallbackName);
  const href = URL.createObjectURL(res.data);
  const a = document.createElement('a');
  a.href = href;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

/**
 * multipart로 파일을 올린다. 응답은 botPost와 같이 ApiResponse의 data만 돌려준다.
 * @param formData new FormData()에 파일·필드를 담아서 넘긴다(필드명은 서버 @RequestParam과 같아야 한다)
 */
export async function botUpload(url, formData) {
  try {
    const res = await axiosInstance.post(url, formData, { timeout: 120000 });
    const body = res.data;
    if (body && body.success === false) throw new BotApiError(body.message || '업로드 실패', body.code);
    return body?.data;
  } catch (err) {
    if (err instanceof BotApiError) throw err;
    const body = err?.response?.data;
    if (body?.message) throw new BotApiError(body.message, body.code);
    if (!err?.response) throw new BotApiError('서버에 연결할 수 없습니다.', 'NETWORK');
    throw new BotApiError(`업로드 실패 (HTTP ${err.response.status})`, String(err.response.status));
  }
}
