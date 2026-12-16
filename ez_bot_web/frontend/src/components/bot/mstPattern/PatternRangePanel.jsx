import { useCallback, useEffect, useRef, useState } from 'react';
import mstPatternApi from '../../../api/bot/mstPatternApi';
import { getErrorMessage } from '../../../api/bot/botApi';

/**
 * 패턴 관리 › 선택한 패턴의 [기준 범위] — 읽기 전용 (2026-12-07)
 *
 * 온도·CP·속도 알람(ez_bot/app/core/notice.py)은 생산 중인 작업의 패턴에 들어 있는 "절대 하한·상한"으로 판정한다.
 *   범위 밖 → 발생, 추세로 곧 벗어나면 → 예상.
 * 항목·칸 짝 = bot_mst_pattern_range (현재값 temp_val_NNN ↔ 하한·상한 ptrn_val_NNN, 칸 이름으로 자동)
 * 값 = 이 패턴 줄의 하한·상한 칸. 범위는 MES 기준데이터관리에서 넣고 MES↔챗봇 동기화로 들어온다 — 여기서는 고치지 않는다.
 * (예전 기준값·편차 표 bot_mst_pattern_tol 은 판정에 쓰지 않는다)
 */

const CAT_NAME = { TEMP: '온도', CP: 'CP', SPEED: '속도' };
const str = (v) => (v == null ? '' : String(v).trim());

export default function PatternRangePanel({ pattern }) {
  const facCode = pattern?.fac_code;
  const [values, setValues] = useState(null); // ptrn_val_NNN → 값
  const [ranges, setRanges] = useState([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const seq = useRef(0); // 패턴을 빨리 바꿔 고를 때 늦게 온 응답은 버린다

  const load = useCallback(async () => {
    if (!pattern?.id || !facCode) return;
    const my = ++seq.current;
    setLoading(true);
    setError('');
    try {
      const detail = await mstPatternApi.detail(pattern.id);
      if (my !== seq.current) return;
      setValues(detail || {});
      let list = [];
      try {
        list = (await mstPatternApi.rangeList(facCode)) || [];
      } catch (e) {
        setError(`기준 범위 항목을 읽지 못했습니다 — ${getErrorMessage(e)} (bot_mst_pattern_range 표를 만들었는지 확인해 주세요)`);
      }
      if (my !== seq.current) return;
      setRanges(list);
    } catch (e) {
      setValues({});
      setRanges([]);
      setError(getErrorMessage(e));
    } finally {
      if (my === seq.current) setLoading(false);
    }
  }, [pattern?.id, facCode]);

  useEffect(() => { load(); }, [load]);

  if (!pattern) return <div className="ptol-empty">왼쪽에서 패턴을 고르면 그 패턴의 기준 범위(하한·상한)를 보여 줍니다.</div>;
  if (!facCode) return <div className="ptol-empty">설비가 지정되지 않은 패턴입니다.</div>;

  const val = (col) => (col && values ? str(values[col]) : '');

  return (
    <div className="ptol-root">
      <div className="ptol-scroll">
        <table className="ptol-table">
          <colgroup>
            <col style={{ minWidth: 90 }} /><col style={{ width: 52 }} /><col style={{ width: 150 }} />
            <col style={{ width: 80 }} /><col style={{ width: 80 }} /><col style={{ width: 62 }} />
          </colgroup>
          <thead>
            <tr>
              <th>항목</th><th className="is-c">구분</th><th>현재값 항목</th>
              <th className="is-r">하한</th><th className="is-r">상한</th><th className="is-c">단위</th>
            </tr>
          </thead>
          <tbody>
            {loading && <tr><td colSpan={6} className="ptol-empty">불러오는 중…</td></tr>}
            {!loading && !error && ranges.length === 0 && (
              <tr><td colSpan={6} className="ptol-empty">이 설비에 기준 범위 항목이 없습니다. (bot_mst_pattern_range — 칸 이름으로 자동 채움)</td></tr>
            )}
            {!loading && ranges.map((r) => {
              const lo = val(r.lo_col);
              const hi = val(r.hi_col);
              const off = r.use_yn === 'N' || (!lo && !hi);
              const unit = r.lo_unit || r.hi_unit || r.temp_unit || '';
              return (
                <tr key={r.item} className={off ? 'is-off' : ''}>
                  <td className="ptol-ell" title={r.use_yn === 'N' ? `${r.item} (판정 안 함)` : r.item}>
                    {r.item}{r.use_yn === 'N' ? ' (사용 안 함)' : ''}
                  </td>
                  <td className="is-c">{CAT_NAME[r.category] || r.category}</td>
                  <td className="ptol-ell" title={`${r.temp_item || ''} (${r.temp_col || '-'})`}>{r.temp_item || r.temp_col || '-'}</td>
                  <td className="is-r" title={`${r.lo_label || ''} (${r.lo_col || '-'})`}>{lo || '-'}</td>
                  <td className="is-r" title={`${r.hi_label || ''} (${r.hi_col || '-'})`}>{hi || '-'}</td>
                  <td className="is-c">{unit}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="ptol-foot">
        <span className="ptol-help">
          {error || '범위는 기준데이터관리(MES)에서 입력 → 동기화. 생산 중(작업 종료 전)인 작업의 패턴으로 하한~상한 밖이면 발생, 곧 벗어나면 예상으로 알립니다.'}
        </span>
        <button type="button" className="ui-btn" onClick={load} disabled={loading}>다시 읽기</button>
      </div>
    </div>
  );
}
