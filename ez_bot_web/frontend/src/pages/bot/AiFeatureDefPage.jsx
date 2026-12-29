import { useEffect, useMemo, useState } from 'react';
import { IconRefresh } from '@tabler/icons-react';
import aiModelApi from '../../api/bot/aiModelApi';
import { getErrorMessage } from '../../api/bot/botApi';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import useStableCallback from '../../hooks/useStableCallback';
import './AiModelPage.css';

/**
 * 추론모델관리 › 지표 정의 (2026-12-29 후속 F4 — 사용자 승인 "추천대로")
 *   부스팅 등록 창의 "사용 지표" 목록(이름·설명·추천 표시·순서)을 여기서 고친다.
 *   · 고칠 수 있는 칸: 이름, 설명, 추천 여부, 순서 / 읽기 전용: 코드, 수집 여부, 출처, 집계 — 계산 코드와 묶여 있음
 *   · [저장]은 바뀐 행만 보낸다. 서버(Python app/core/ai_feature_def.py)가 다시 검사하고 바뀐 칸마다 변경 이력을 남긴다.
 * ⚠️ 그라데이션·그림자·애니메이션·장식 아이콘 없음(요청서 8번).
 */

const FIELD_NAME = { name: '이름', description: '설명', recommendYn: '추천 여부', sortNo: '순서' };
const KEYS = ['name', 'description', 'recommendYn', 'sortNo'];

export default function AiFeatureDefPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const [data, setData] = useState({ items: [], audits: [] });
  const [edit, setEdit] = useState({});           // {code: {name, description, recommendYn, sortNo}} — 바꾼 행만
  const [errors, setErrors] = useState({});
  const [kind, setKind] = useState('');
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  const load = useStableCallback(async () => {
    setLoading(true);
    try {
      const r = await aiModelApi.featureDefs();
      setData({ items: r?.defs?.items ?? [], audits: r?.defs?.audits ?? [] });
      setEdit({});
      setErrors({});
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setLoading(false);
    }
  });
  useEffect(() => { load(); }, [load]);

  const byCode = useMemo(() => Object.fromEntries(data.items.map((r) => [r.code, r])), [data.items]);
  const rows = useMemo(() => data.items.filter((r) => !kind || r.kind === kind), [data.items, kind]);
  const val = (r, k) => (edit[r.code]?.[k] ?? r[k]);
  const changedCodes = Object.keys(edit).filter((c) => KEYS.some((k) => edit[c][k] !== undefined && String(edit[c][k]) !== String(byCode[c]?.[k])));

  const setCell = (code, k, v) => {
    setEdit((e) => ({ ...e, [code]: { ...(e[code] ?? {}), [k]: v } }));
    setErrors((er) => { const n = { ...er }; delete n[`${code}.${k}`]; return n; });
  };

  const save = async () => {
    if (!changedCodes.length) { toast.error('바꾼 지표가 없습니다.'); return; }
    const local = {};
    changedCodes.forEach((c) => {
      const name = String(val(byCode[c], 'name')).trim();
      if (!name) local[`${c}.name`] = '이름을 입력하십시오.';
      const so = Number(val(byCode[c], 'sortNo'));
      if (!Number.isInteger(so) || so < 0 || so > 9999) local[`${c}.sortNo`] = '0~9999 정수';
    });
    if (Object.keys(local).length) { setErrors(local); toast.error('입력값을 확인하십시오.'); return; }
    if (!(await confirm(`바뀐 지표 ${changedCodes.length}개를 저장하시겠습니까?\n부스팅 등록 창의 지표 목록에 바로 반영됩니다.`))) return;
    setSaving(true);
    try {
      const items = changedCodes.map((c) => ({ code: c, ...Object.fromEntries(KEYS.map((k) => [k, val(byCode[c], k)])) }));
      const r = await aiModelApi.featureDefSave(items);
      toast.success(`${r?.save?.changed ?? 0}개 지표 저장(${r?.save?.fields ?? 0}칸)`);
      await load();
    } catch (e) {
      const f = e?.data?.fields;
      if (f) setErrors(f);
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const undo = async () => {
    if (changedCodes.length && !(await confirm('바꾼 내용을 모두 되돌리시겠습니까?'))) return;
    setEdit({});
    setErrors({});
  };

  return (
    <Page>
      <PageHeader
        desc={(
          <>
            추론모델(부스팅)이 쓰는 지표의 <b>이름·설명·추천 여부·순서</b>를 고칩니다. 추천으로 정한 지표는 등록 창의 [추천 지표 선택]이 고릅니다.
            코드·수집 여부·출처·집계는 계산과 묶여 있어 여기서 바꾸지 않습니다.
          </>
        )}
        actions={<button type="button" className="ui-btn" onClick={load} disabled={loading}><IconRefresh size={15} />새로고침</button>}
      />
      <div className="ui-filter-bar">
        <label htmlFor="fd-kind">예측 종류</label>
        <select id="fd-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">전체</option>
          <option value="EVENT">문제 발생 예측</option>
          <option value="VALUE">값 예측</option>
        </select>
        <span className="aim-fd-count">지표 {rows.length}개 · 추천 {rows.filter((r) => val(r, 'recommendYn') === 'Y').length}개</span>
      </div>
      <Panel
        title="지표 정의"
        count={rows.length}
        actions={(
          <span className="aim-fd-acts">
            <span>바꾼 지표 {changedCodes.length}개</span>
            <button type="button" className="ui-btn" onClick={undo} disabled={!changedCodes.length || saving}>되돌리기</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={!changedCodes.length || saving}>{saving ? '저장 중…' : '저장'}</button>
          </span>
        )}
      >
        <div className="det-scroll aim-fd-box">
          <table className="ui-grid-table aim-table aim-fd">
            <thead><tr>
              <th style={{ width: 110 }}>예측 종류</th><th style={{ width: 130 }}>코드</th><th style={{ width: 190 }}>이름</th><th>설명</th>
              <th style={{ width: 60 }}>추천</th><th style={{ width: 80 }}>순서</th><th style={{ width: 70 }}>수집</th><th style={{ width: 90 }}>출처</th><th style={{ width: 110 }}>집계</th>
            </tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={9} className="c">{loading ? '불러오는 중…' : '지표가 없습니다.'}</td></tr>}
              {rows.map((r) => {
                const changed = changedCodes.includes(r.code);
                return (
                  <tr key={r.code} className={changed ? 'is-sel' : ''}>
                    <td>{r.kindName}</td>
                    <td>{r.code}</td>
                    <td>
                      <input type="text" value={val(r, 'name')} maxLength={100} onChange={(e) => setCell(r.code, 'name', e.target.value)} aria-label={`${r.code} 이름`} />
                      {errors[`${r.code}.name`] && <div className="ui-form-error">{errors[`${r.code}.name`]}</div>}
                    </td>
                    <td>
                      <input type="text" value={val(r, 'description')} maxLength={300} onChange={(e) => setCell(r.code, 'description', e.target.value)} aria-label={`${r.code} 설명`} />
                      {errors[`${r.code}.description`] && <div className="ui-form-error">{errors[`${r.code}.description`]}</div>}
                    </td>
                    <td className="c">
                      <input type="checkbox" checked={val(r, 'recommendYn') === 'Y'} onChange={(e) => setCell(r.code, 'recommendYn', e.target.checked ? 'Y' : 'N')} aria-label={`${r.code} 추천`} />
                    </td>
                    <td>
                      <input type="number" step="1" min="0" max="9999" value={val(r, 'sortNo')} onChange={(e) => setCell(r.code, 'sortNo', e.target.value)} aria-label={`${r.code} 순서`} />
                      {errors[`${r.code}.sortNo`] && <div className="ui-form-error">{errors[`${r.code}.sortNo`]}</div>}
                    </td>
                    <td className="c">{r.collected ? '수집 중' : '미수집'}</td>
                    <td>{r.sourceName}</td>
                    <td>{r.aggText}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Panel>
      <Panel title="변경 이력 (최근 100건)" count={data.audits.length} fill={false}>
        <div className="det-scroll aim-fd-hist">
          <table className="ui-grid-table aim-table">
            <thead><tr><th style={{ width: 150 }}>일시</th><th style={{ width: 200 }}>지표</th><th style={{ width: 90 }}>칸</th><th>바꾸기 전</th><th>바꾼 뒤</th><th style={{ width: 100 }}>사용자</th></tr></thead>
            <tbody>
              {data.audits.length === 0 && <tr><td colSpan={6} className="c">변경 이력이 없습니다.</td></tr>}
              {data.audits.map((a, i) => (
                <tr key={i}>
                  <td>{a.changedAt}</td><td>{byCode[a.code]?.name ? `${byCode[a.code].name} (${a.code})` : a.code}</td>
                  <td>{FIELD_NAME[a.field] ?? a.field}</td><td className="aim-audit">{a.before ?? ''}</td><td className="aim-audit">{a.after ?? ''}</td><td>{a.changedBy ?? ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </Page>
  );
}
