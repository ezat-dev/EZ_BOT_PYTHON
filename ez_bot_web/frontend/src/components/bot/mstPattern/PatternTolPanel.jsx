import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import mstPatternApi from '../../../api/bot/mstPatternApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import { useToast } from '../../common/Toast';

/**
 * 패턴 관리 › 선택한 패턴의 [기준값·편차] (bot_mst_pattern_tol)
 *
 * 기준정보알람(ez_bot/app/core/notice.py)은 생산 중인 작업의 패턴 값을 기준으로
 *   허용 범위 = [패턴 값 − 하한 편차, 패턴 값 + 상한 편차] 를 벗어나면 "범위 밖", 추세로 곧 벗어나면 "예상"으로 올린다.
 * 여기서 패턴 값마다 비교할 현재값 칸(그 설비의 bot_prc_temp temp_val_NNN)과 편차를 정한다.
 * 편차 칸을 비우면 그쪽은 보지 않는다. 현재값·편차를 모두 비우고 저장하면 그 줄은 지운다(판정 안 함).
 * 저장된 줄이 없는 항목은 이름이 같은 "OO 현재값" 칸을 미리 골라 둔다(추정 — 저장해야 반영).
 */

const str = (v) => (v == null ? '' : String(v));
const norm = (s) => str(s).replace(/\s+/g, '').replace(/(현재값|설정값|온도)$/, '');
const unitOk = (a, b) => !a || !b || a === b || (a.startsWith('%') && b.startsWith('%'));

/** 패턴 항목 이름·단위 → 같은 뜻의 "OO 현재값" 칸 (뚜렷할 때만) */
function guessTempCol(label, unit, tempCols) {
  const p = norm(label);
  if (!p) return '';
  const cands = tempCols.filter((t) => str(t.col_comment).includes('현재값') && unitOk(str(unit), str(t.col_unit)));
  const exact = cands.filter((t) => norm(t.col_comment) === p);
  if (exact.length === 1) return exact[0].col_name;
  if (exact.length > 1) return '';
  const suffix = cands.filter((t) => norm(t.col_comment) && p.endsWith(norm(t.col_comment)));
  return suffix.length === 1 ? suffix[0].col_name : '';
}

export default function PatternTolPanel({ pattern, comments }) {
  const toast = useToast();
  const facCode = pattern?.fac_code;
  const ptrnCode = pattern?.ptrn_code;
  const [values, setValues] = useState(null); // ptrn_val_NNN → 값
  const [tempCols, setTempCols] = useState([]);
  const [edit, setEdit] = useState({}); // col_name → { temp_col, tol_lower, tol_upper, use_yn, saved, guessed }
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const seq = useRef(0); // 패턴을 빨리 바꿔 고를 때 늦게 온 응답은 버린다

  const load = useCallback(async () => {
    if (!pattern?.id || !facCode) return;
    const my = ++seq.current;
    setLoading(true);
    setError('');
    try {
      const [detail, temps] = await Promise.all([
        mstPatternApi.detail(pattern.id),
        mstPatternApi.tempCols(facCode),
      ]);
      if (my !== seq.current) return;
      setValues(detail || {});
      setTempCols(temps || []);
      let tols = [];
      try {
        tols = (await mstPatternApi.tolList({ facCode, ptrnCode })) || [];
      } catch (e) {
        setError(`편차를 읽지 못했습니다 — ${getErrorMessage(e)} (bot_mst_pattern_tol 표를 만들었는지 확인해 주세요)`);
      }
      if (my !== seq.current) return;
      const byCol = Object.fromEntries(tols.map((t) => [t.col_name, t]));
      setEdit(Object.fromEntries((comments || []).map((c) => {
        const t = byCol[c.col_name];
        if (t) {
          return [c.col_name, {
            temp_col: str(t.temp_col), tol_lower: str(t.tol_lower), tol_upper: str(t.tol_upper),
            use_yn: t.use_yn === 'N' ? 'N' : 'Y', saved: true, guessed: false,
          }];
        }
        const g = guessTempCol(c.col_comment, c.col_unit, temps || []);
        return [c.col_name, { temp_col: g, tol_lower: '', tol_upper: '', use_yn: 'Y', saved: false, guessed: !!g }];
      })));
      setDirty(false);
    } catch (e) {
      setValues({});
      setError(getErrorMessage(e));
    } finally {
      if (my === seq.current) setLoading(false);
    }
  }, [pattern?.id, facCode, ptrnCode, comments]);

  useEffect(() => { load(); }, [load]);

  const set = (col, patch) => {
    setEdit((x) => ({ ...x, [col]: { ...x[col], ...patch, guessed: false } }));
    setDirty(true);
  };

  const rows = useMemo(() => (comments || []).map((c) => ({
    ...c, value: values ? str(values[c.col_name]).trim() : '', e: edit[c.col_name] || {},
  })), [comments, values, edit]);

  const save = async () => {
    const body = [];
    for (const r of rows) {
      if (!r.value) continue;
      const { e } = r;
      for (const [k, label] of [['tol_lower', '하한 편차'], ['tol_upper', '상한 편차']]) {
        const s = str(e[k]).trim();
        if (s && (!Number.isFinite(Number(s)) || Number(s) < 0)) {
          toast.error(`${r.col_comment || r.col_name}: ${label}는 0 이상 숫자로 넣어 주세요.`);
          return;
        }
      }
      const empty = !e.temp_col && !str(e.tol_lower).trim() && !str(e.tol_upper).trim();
      if (empty && !e.saved) continue; // 저장된 적 없고 비어 있으면 보낼 것 없음
      body.push({
        col_name: r.col_name, temp_col: e.temp_col || '', tol_lower: str(e.tol_lower).trim(),
        tol_upper: str(e.tol_upper).trim(), use_yn: e.use_yn === 'N' ? 'N' : 'Y',
      });
    }
    if (!body.length) { toast.info('저장할 편차가 없습니다.'); return; }
    setSaving(true);
    try {
      const msg = await mstPatternApi.tolSave({ facCode, ptrnCode, rows: body });
      toast.success(msg || '저장했습니다.');
      await load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  if (!pattern) return <div className="ptol-empty">왼쪽에서 패턴을 고르면 패턴 값과 편차를 보여 줍니다.</div>;
  if (!facCode) return <div className="ptol-empty">설비가 지정되지 않은 패턴입니다.</div>;

  return (
    <div className="ptol-root">
      <div className="ptol-scroll">
        <table className="ptol-table">
          <colgroup>
            <col style={{ minWidth: 100 }} /><col style={{ width: 66 }} /><col style={{ width: 48 }} /><col style={{ width: 160 }} />
            <col style={{ width: 76 }} /><col style={{ width: 76 }} /><col style={{ width: 42 }} />
          </colgroup>
          <thead>
            <tr>
              <th>항목</th><th className="is-r">패턴 값</th><th className="is-c">단위</th><th>비교할 현재값</th>
              <th>하한 편차(−)</th><th>상한 편차(+)</th><th className="is-c">사용</th>
            </tr>
          </thead>
          <tbody>
            {loading && <tr><td colSpan={7} className="ptol-empty">불러오는 중…</td></tr>}
            {!loading && rows.length === 0 && (
              <tr><td colSpan={7} className="ptol-empty">이 설비에 패턴 코멘트(칸 정의)가 없습니다. [패턴 코멘트] 탭에서 먼저 정해 주세요.</td></tr>
            )}
            {!loading && rows.map((r) => {
              const off = !r.value;
              return (
                <tr key={r.col_name} className={off ? 'is-off' : ''}>
                  <td className="ptol-ell" title={`${r.col_comment || ''} (${r.col_name})`}>
                    {r.col_comment || r.col_name}
                  </td>
                  <td className="is-r">{r.value || '-'}</td>
                  <td className="is-c">{r.col_unit || ''}</td>
                  <td>
                    <span className="ptol-sel">
                      <select value={r.e.temp_col || ''} disabled={off} onChange={(e) => set(r.col_name, { temp_col: e.target.value })}>
                        <option value="">비교 안 함</option>
                        {tempCols.map((t) => (
                          <option key={t.col_name} value={t.col_name}>{t.col_comment || t.col_name}</option>
                        ))}
                      </select>
                      {r.e.guessed && <span className="ptol-guess" title="이름으로 추정 — 저장해야 반영됩니다">추정</span>}
                    </span>
                  </td>
                  <td>
                    <input type="number" min={0} step="any" value={r.e.tol_lower ?? ''} disabled={off} placeholder="안 봄"
                      onChange={(e) => set(r.col_name, { tol_lower: e.target.value })} />
                  </td>
                  <td>
                    <input type="number" min={0} step="any" value={r.e.tol_upper ?? ''} disabled={off} placeholder="안 봄"
                      onChange={(e) => set(r.col_name, { tol_upper: e.target.value })} />
                  </td>
                  <td className="is-c">
                    <input type="checkbox" checked={r.e.use_yn !== 'N'} disabled={off}
                      onChange={(e) => set(r.col_name, { use_yn: e.target.checked ? 'Y' : 'N' })} aria-label={`${r.col_comment} 사용`} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="ptol-foot">
        <span className="ptol-help">
          {error || '허용 범위 = 패턴 값 − 하한 편차 ~ 패턴 값 + 상한 편차. 빈칸이면 그쪽은 보지 않습니다. 생산 중(작업 종료 전)일 때만 판정합니다.'}
        </span>
        {dirty && <span className="ptol-dirty">저장 안 됨</span>}
        <button type="button" className="ui-btn" onClick={load} disabled={loading || saving}>다시 읽기</button>
        <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={loading || saving || !!error}>
          {saving ? '저장 중…' : '편차 저장'}
        </button>
      </div>
    </div>
  );
}
