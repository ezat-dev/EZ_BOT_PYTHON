import { useCallback, useEffect, useState } from 'react';
import { IconRefresh } from '@tabler/icons-react';
import plcTempPointApi from '../../../api/bot/plcTempPointApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import { fmtSv } from './SetpointWrite';

/**
 * 설비 파라미터 › 설정값 쓰기 이력 (2026-12-07) — 수집기 param_write_log (GET /api/v1/params/writes) 최근 것부터.
 *   결과: OK 정상 · MISMATCH 다시 읽은 값이 다름 · FAIL 통신·거부·시간 초과(메시지에 이유).
 *   검사(dryRun)와 검사에서 거절된 요청은 이력에 남지 않는다(수집기 감사 로그에만).
 */
const LIMIT = 100;
const RESULT_TEXT = { OK: '정상', MISMATCH: '값 다름', FAIL: '실패' };

export default function SetpointWriteLog({ facCode, reloadKey }) {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState('');

  const load = useCallback(async () => {
    try {
      const d = await plcTempPointApi.writes({ facCode: facCode || undefined, limit: LIMIT });
      setRows(d?.writes ?? []);
      setErr('');
    } catch (e) {
      setErr(getErrorMessage(e));
      setRows((r) => r ?? []);
    }
  }, [facCode]);

  useEffect(() => { setRows(null); load(); }, [load, reloadKey]);

  return (
    <>
      <div className="tp-body">
        <table className="tp-table tp-log">
          <colgroup>
            <col style={{ width: 136 }} /><col style={{ width: 120 }} /><col style={{ width: 70 }} />
            <col style={{ width: 130 }} /><col style={{ width: 70 }} /><col style={{ width: 84 }} />
            <col style={{ width: 96 }} /><col style={{ width: 150 }} /><col />
          </colgroup>
          <thead>
            <tr>
              <th>시각</th><th>파라미터</th><th>주소</th><th className="is-r">이전 → 새 값</th><th className="is-r">원시값</th>
              <th className="is-r">다시 읽은 값</th><th>결과</th><th>사용자</th><th>메시지</th>
            </tr>
          </thead>
          <tbody>
            {(rows ?? []).map((w) => (
              <tr key={w.logId} title={`PLC ${w.equipId ?? '-'} · pointId ${w.pointId}`}>
                <td>{w.ts}</td>
                <td>{w.code ? `${w.code} ${w.name ?? ''}` : <span className="tp-muted">#{w.pointId} (표에 없음)</span>}</td>
                <td className="is-mono">{w.address}</td>
                <td className="is-r">{fmtSv(w.oldValue)} → <b>{fmtSv(w.newValue)}</b> {w.unitLabel ?? ''}</td>
                <td className="is-r">{fmtSv(w.raw)}</td>
                <td className="is-r">{fmtSv(w.readBack)}</td>
                <td>{w.result} {RESULT_TEXT[w.result] ?? ''}</td>
                <td className="tp-muted" title={w.user}>{w.user}</td>
                <td title={w.message || ''}>{w.message || ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows === null && <div className="tp-empty">{err || '불러오는 중…'}</div>}
        {rows !== null && !rows.length && <div className="tp-empty">{err || '이 설비의 설정값 쓰기 이력이 없습니다.'}</div>}
      </div>
      <div className="tp-foot tp-foot-row">
        <span>최근 {LIMIT}건 · 검사(확인 창 전 단계)와 검사에서 거절된 요청은 남지 않습니다.{err && rows?.length ? ` 갱신 실패 — ${err}` : ''}</span>
        <button type="button" className="ui-btn ui-btn-sm" onClick={load}><IconRefresh size={14} />새로고침</button>
      </div>
    </>
  );
}
