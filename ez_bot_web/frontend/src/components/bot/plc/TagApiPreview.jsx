import { useEffect, useMemo, useState } from 'react';
import { IconCopy, IconExternalLink, IconSend } from '@tabler/icons-react';
import plcApiInstance from '../../../api/plcApiInstance';
import Modal, { FormField } from '../../common/Modal';
import DataGrid from '../../common/DataGrid';
import { useToast } from '../../common/Toast';

/**
 * 태그 요약 → C#(PlcApiServer) 값 읽기 API 요청 미리보기.
 *
 *   POST {VITE_PLC_API_URL}/api/ezat_bot/read  { plcId, addresses: [...] }
 *   → { success, plcId, readAt, count, values: { 주소: { type, value, on?, current? } }, errors }
 *
 *  - 주소창용 URL(GET ?plcId=&addresses=a,b,c) — 복사해서 브라우저 주소창에 붙여 넣는 용도. 미리보기 주소는 localhost로 보여 준다.
 *    ※ C# 서버가 같은 경로의 GET(쿼리스트링)도 받아야 한다.
 *  - fetch 코드(POST) — 챗봇·다른 화면에서 그대로 쓰는 용도.
 *  - [요청 보내기] — 이 화면에서 POST를 바로 보내 응답을 표·JSON으로 보여 준다.
 *
 * plcId는 C# 쪽 PLC 이름 — 기본은 ez_mate PLC 코드(bot_adm_plc.plc_code, 예: MISSSSSSSSS). 고치면 PLC별로 기억한다.
 */

const READ_PATH = '/api/ezat_bot/read';
const baseUrl = () => String(plcApiInstance.defaults.baseURL || '').replace(/\/+$/, '');
/**
 * 미리보기(복사용) 주소 — C#이 도는 PC에서 붙여 넣어 쓰는 용도라 localhost + 내부 포트(5050).
 * 외부로 접속해 실제 요청이 1050으로 가더라도 미리보기는 localhost:5050. 실제 [요청 보내기]는 baseUrl() 그대로.
 */
const previewBaseUrl = () => {
  try {
    const u = new URL(import.meta.env.VITE_PLC_API_URL || 'http://localhost:5050');
    u.hostname = 'localhost';
    return u.toString().replace(/\/+$/, '');
  } catch {
    return 'http://localhost:5050';
  }
};
const prefKey = (plcKey) => `bot_plc_api_cplc_${plcKey}`;

function readPref(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}
function writePref(key, v) {
  try { localStorage.setItem(key, v); } catch { /* 무시 */ }
}

/** http(보안 아님) 주소에서도 되도록 clipboard API가 없으면 textarea로 복사 */
async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.style.position = 'fixed';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.select();
  const ok = document.execCommand('copy');
  ta.remove();
  if (!ok) throw new Error('복사 실패');
}

function fetchCode(url, plcId, addresses) {
  // 예시처럼 한 줄에 10개씩
  const lines = [];
  for (let i = 0; i < addresses.length; i += 10) {
    lines.push(addresses.slice(i, i + 10).map((a) => `'${a}'`).join(','));
  }
  // 예시 주석 — 이 목록에 있는 주소로(비트 .on / 타이머·카운터 .current / 상수 .value)
  const bit = addresses.find((a) => /^(X|Y|M|L|B|SM|F)[0-9A-F]+$/i.test(a));
  const tc = addresses.find((a) => /^[TC]\d+$/i.test(a));
  const k = addresses.find((a) => /^K-?\d+$/i.test(a));
  const examples = [
    bit && `data.values['${bit}'].on`,
    tc && k ? `data.values['${tc}'].current >= data.values['${k}'].value` : tc && `data.values['${tc}'].current`,
  ].filter(Boolean);
  return `const res = await fetch('${url}', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    plcId: '${plcId}',
    addresses: [${lines.join(',\n                ')}]
  })
});
const data = await res.json();${examples.length ? `\n// 예: ${examples.join(', ')}` : ''}`;
}

const fmtVal = (v) => (v == null ? '' : typeof v === 'boolean' ? (v ? 'ON' : 'OFF') : String(v));

const RESULT_COLUMNS = [
  { title: '주소', field: 'addr', width: 110, cssClass: 'pl-tags-mono' },
  { title: '종류', field: 'type', width: 100, hozAlign: 'center' },
  { title: '디바이스', field: 'device', width: 90, hozAlign: 'center' },
  { title: '값', field: 'value', width: 80, hozAlign: 'right' },
  { title: 'ON', field: 'on', width: 70, hozAlign: 'center', formatter: (c) => fmtVal(c.getValue()) },
  { title: '현재값(T/C)', field: 'current', minWidth: 100, hozAlign: 'right' },
];

export default function TagApiPreview({ open, onClose, plcKey, defaultPlcId, addresses }) {
  const toast = useToast();
  const [plcId, setPlcId] = useState('');
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState(null); // { status, ms, body } | { error }

  useEffect(() => {
    if (!open) return;
    setPlcId(readPref(prefKey(plcKey)) || defaultPlcId || '');
    setResult(null);
  }, [open, plcKey, defaultPlcId]);

  const changePlcId = (v) => {
    setPlcId(v);
    writePref(prefKey(plcKey), v);
  };

  const postUrl = `${baseUrl()}${READ_PATH}`;
  const previewUrl = `${previewBaseUrl()}${READ_PATH}`;
  const getUrl = useMemo(() => {
    const q = new URLSearchParams({ plcId: plcId.trim() });
    // 쉼표는 그대로 두어 사람이 읽기 쉽게
    return `${previewUrl}?${q.toString()}&addresses=${addresses.map(encodeURIComponent).join(',')}`;
  }, [previewUrl, plcId, addresses]);
  const code = useMemo(() => fetchCode(previewUrl, plcId.trim(), addresses), [previewUrl, plcId, addresses]);

  const copy = async (text, what) => {
    try {
      await copyText(text);
      toast.success(`${what}를 복사했습니다.`);
    } catch {
      toast.error('복사하지 못했습니다. 직접 선택해서 복사해 주세요.');
    }
  };

  const send = async () => {
    if (!plcId.trim()) return toast.info('plcId를 입력해주세요.');
    setSending(true);
    setResult(null);
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 10000);
    const t0 = performance.now();
    try {
      const res = await fetch(postUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ plcId: plcId.trim(), addresses }),
        signal: ctrl.signal,
      });
      const text = await res.text();
      let body;
      try { body = JSON.parse(text); } catch { body = text; }
      setResult({ status: res.status, ms: Math.round(performance.now() - t0), body });
    } catch (e) {
      setResult({
        error: e.name === 'AbortError'
          ? '10초 안에 응답이 없습니다.'
          : `요청을 보내지 못했습니다(${e.message}). C# 서버(${baseUrl()})가 켜져 있는지, CORS가 허용되는지 확인해 주세요.`,
      });
    } finally {
      clearTimeout(timer);
      setSending(false);
    }
  };

  const resultRows = useMemo(() => {
    const values = result?.body?.values;
    if (!values || typeof values !== 'object') return [];
    return Object.entries(values).map(([addr, v], i) => ({ id: i + 1, addr, ...v }));
  }, [result]);
  const resultJson = result?.body !== undefined
    ? (typeof result.body === 'string' ? result.body : JSON.stringify(result.body, null, 2))
    : '';

  return (
    <Modal
      open={open}
      title="API 요청 URL 미리보기 — PLC 값 읽기"
      width={860}
      onClose={onClose}
      footer={<button type="button" className="ui-btn" onClick={onClose}>닫기</button>}
    >
      <div className="pl-api">
        <div className="pl-api-row">
          <FormField label="plcId" hint="C# PLC API 쪽 PLC 이름 — 기본은 이 PLC의 코드, 고치면 PLC별로 기억">
            <input type="text" value={plcId} onChange={(e) => changePlcId(e.target.value)} placeholder="예: MISSSSSSSSS" />
          </FormField>
          <div className="pl-api-meta">주소 {addresses.length}개 · 요청 보내기: {baseUrl()}</div>
        </div>

        <div className="pl-api-section">
          <div className="pl-api-head">
            <b>주소창용 URL</b><span className="pl-api-sub">GET — 복사해서 브라우저 주소창에 붙여 넣으면 응답(JSON)이 보입니다</span>
            <span className="pl-api-actions">
              <button type="button" className="pl-tool-btn" onClick={() => copy(getUrl, '주소창용 URL')}><IconCopy size={13} />복사</button>
              <a className="pl-tool-btn" href={getUrl} target="_blank" rel="noreferrer"><IconExternalLink size={13} />새 탭에서 열기</a>
            </span>
          </div>
          <textarea className="pl-api-code" readOnly rows={3} value={getUrl} onFocus={(e) => e.target.select()} />
          <div className="pl-api-note">※ 주소창은 GET만 보냅니다. C# 서버가 이 경로의 GET(?plcId=&amp;addresses=a,b,c)도 받아야 합니다 — 안 되면 아래 [요청 보내기]로 확인하세요.</div>
        </div>

        <div className="pl-api-section">
          <div className="pl-api-head">
            <b>fetch 코드</b><span className="pl-api-sub">POST — 챗봇·다른 화면에서 그대로 사용</span>
            <span className="pl-api-actions">
              <button type="button" className="pl-tool-btn" onClick={() => copy(code, 'fetch 코드')}><IconCopy size={13} />복사</button>
              <button type="button" className="pl-tool-btn is-primary" onClick={send} disabled={sending || !addresses.length}>
                <IconSend size={13} />{sending ? '보내는 중…' : '요청 보내기'}
              </button>
            </span>
          </div>
          <pre className="pl-api-code">{code}</pre>
        </div>

        {result && (
          <div className="pl-api-section">
            <div className="pl-api-head">
              <b>응답</b>
              {result.error
                ? <span className="pl-error">{result.error}</span>
                : (
                  <span className="pl-api-sub">
                    HTTP {result.status} · {result.ms}ms
                    {typeof result.body === 'object' && result.body && ` · success=${String(result.body.success)} · count=${result.body.count ?? '-'} · readAt=${result.body.readAt ?? '-'}`}
                  </span>
                )}
              {resultJson && (
                <span className="pl-api-actions">
                  <button type="button" className="pl-tool-btn" onClick={() => copy(resultJson, '응답 JSON')}><IconCopy size={13} />JSON 복사</button>
                </span>
              )}
            </div>
            {Array.isArray(result.body?.errors) && result.body.errors.length > 0 && (
              <div className="pl-error">errors: {JSON.stringify(result.body.errors)}</div>
            )}
            {resultRows.length > 0 && (
              <div className="pl-api-grid">
                <DataGrid columns={RESULT_COLUMNS} data={resultRows} placeholder="values가 비어 있습니다" />
              </div>
            )}
            {resultJson && <pre className="pl-api-code pl-api-json">{resultJson}</pre>}
          </div>
        )}
      </div>
    </Modal>
  );
}
