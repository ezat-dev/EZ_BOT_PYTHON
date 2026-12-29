import { useEffect, useMemo, useRef, useState } from 'react';
import { IconRefresh } from '@tabler/icons-react';
import plcApi from '../../api/bot/plcApi';
import { getErrorMessage } from '../../api/bot/botApi';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import PlcSelect from '../../components/bot/plc/PlcSelect';
import useStableCallback from '../../hooks/useStableCallback';
import './PlcAlarmRulePage.css';

/**
 * PLC관리 > 알람 예상 규칙 (2026-12-02) — 알람 예상 ② 값 추세.
 *
 * 알람 신호마다 "어떤 값(감시 값)이 얼마(한계)가 되면 알람이 나는지"를 정한다. 확정(CONFIRMED)한 규칙만
 * 챗봇 위젯의 "알람 예상" 배너에 쓰인다(지금 추세로 약 N분 뒤 한계 도달 가능성). 한계를 추정해서 넣지 않는다.
 *
 * 추천: 래더 비교 조건(그대로 쓸 수 있음) · 이름이 비슷한 값 · 과거 알람 때 값(미리보기).
 * UI 지침(fererence/ezbot_ui_claude_code_prompt.md): 이모지 없음, 기본 표(table), 차트는 인라인 SVG, 색은 변수.
 */

const TYPES = [
  { v: 'UPPER', label: '상한 — 값이 한계를 넘으면 알람' },
  { v: 'LOWER', label: '하한 — 값이 한계 아래로 내려가면 알람' },
  { v: 'DEV_HIGH', label: '설정값 + 허용 편차를 넘으면 알람' },
  { v: 'DEV_LOW', label: '설정값 - 허용 편차 아래면 알람' },
];
const STATUS = { DRAFT: '초안', CONFIRMED: '확정', OFF: '사용 안 함' };
const STATE = { normal: '정상', watch: '주의', warning: '경고', unknown: '판단 불가' };
const EMPTY = { rule_type: 'UPPER', pv_tag: '', sp_tag: '', limit_value: '', dev_limit: '', unit: '', hold_sec: '', lead_min: '', note: '' };

const MAX_ONSET_MARKS = 60;
const fmt = (v) => (v == null || v === '' ? '-' : typeof v === 'number' ? (Number.isInteger(v) ? String(v) : v.toFixed(2)) : String(v));
const hhmm = (t) => { const d = new Date(t * 1000); return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`; };

/** 최근 24시간 추세 — 인라인 SVG 꺾은선 + 한계선 + 알람 발생 표시 (라이브러리 없음) */
function TrendChart({ series, onsets, limit, unit }) {
  const W = 640; const H = 180; const L = 48; const R = 10; const T = 10; const B = 24;
  const pts = (series || []).filter((p) => p && p[1] != null);
  if (!pts.length) return <div className="ar-empty">최근 24시간 값이 없습니다.</div>;
  const t0 = pts[0][0]; const t1 = pts[pts.length - 1][0] || t0 + 1;
  const vals = pts.map((p) => p[1]).concat(limit != null && limit !== '' ? [Number(limit)] : []);
  let lo = Math.min(...vals); let hi = Math.max(...vals);
  if (hi === lo) { hi += 1; lo -= 1; }
  const pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
  const x = (t) => L + ((t - t0) / Math.max(1, t1 - t0)) * (W - L - R);
  const y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => lo + (hi - lo) * f);
  const xt = [0, 0.25, 0.5, 0.75, 1].map((f) => t0 + (t1 - t0) * f);
  return (
    <svg className="ar-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="최근 24시간 값 변화">
      {ticks.map((v) => (
        <g key={v}>
          <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="ar-grid" />
          <text x={L - 4} y={y(v) + 3} textAnchor="end" className="ar-axis">{fmt(Math.round(v * 10) / 10)}</text>
        </g>
      ))}
      {xt.map((t) => <text key={t} x={x(t)} y={H - 6} textAnchor="middle" className="ar-axis">{hhmm(t)}</text>)}
      {/* 알람 발생 표시 — 너무 많으면(시뮬레이터처럼 수시로 켜졌다 꺼짐) 차트를 덮으니 그리지 않는다 */}
      {(onsets || []).length <= MAX_ONSET_MARKS && (onsets || []).filter((t) => t >= t0 && t <= t1).map((t) => (
        <line key={t} x1={x(t)} x2={x(t)} y1={T} y2={H - B} className="ar-onset" />
      ))}
      <polyline className="ar-line" points={pts.map((p) => `${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join(' ')} />
      {limit != null && limit !== '' && (
        <g>
          <line x1={L} x2={W - R} y1={y(Number(limit))} y2={y(Number(limit))} className="ar-limit" />
          <text x={W - R} y={y(Number(limit)) - 3} textAnchor="end" className="ar-limit-t">한계 {fmt(Number(limit))}{unit || ''}</text>
        </g>
      )}
    </svg>
  );
}

export default function PlcAlarmRulePage() {
  const toast = useToast();
  const [plcId, setPlcId] = useState(null);
  const [list, setList] = useState({ items: [], ruleCount: 0 });
  const [loading, setLoading] = useState(false);
  const [view, setView] = useState('all');
  const [search, setSearch] = useState('');
  const [sel, setSel] = useState(null);           // 고른 알람 device
  const [sug, setSug] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [pv, setPv] = useState(null);             // 미리보기 결과
  const [busy, setBusy] = useState(false);
  const [listErr, setListErr] = useState('');     // 수집기에 없는 PLC 등 — 목록 자리에 보여 준다(토스트 대신)
  const seq = useRef(0);

  const load = useStableCallback(async () => {
    if (!plcId) return;
    const s = ++seq.current;
    setLoading(true);
    try {
      const d = await plcApi.alarmRuleList(plcId);
      if (s === seq.current) { setList({ items: d?.items ?? [], ruleCount: d?.ruleCount ?? 0 }); setListErr(''); }
    } catch (e) {
      if (s === seq.current) { setList({ items: [], ruleCount: 0 }); setListErr(getErrorMessage(e)); }
    } finally {
      if (s === seq.current) setLoading(false);
    }
  });
  useEffect(() => { setSel(null); load(); }, [plcId, load]);

  const rows = useMemo(() => {
    const q = search.trim().toUpperCase();
    return list.items.filter((r) => {
      if (view === 'rule' && !r.rule) return false;
      if (view === 'confirmed' && r.rule?.status !== 'CONFIRMED') return false;
      if (q && !`${r.device} ${r.comment || ''}`.toUpperCase().includes(q)) return false;
      return true;
    });
  }, [list.items, view, search]);

  const current = list.items.find((r) => r.device === sel) || null;

  const choose = async (row) => {
    setSel(row.device);
    setSug(null);
    setPv(null);
    const r = row.rule;
    setForm(r ? {
      rule_type: r.rule_type || 'UPPER', pv_tag: r.pv_tag || '', sp_tag: r.sp_tag || '',
      limit_value: r.limit_value ?? '', dev_limit: r.dev_limit ?? '', unit: r.unit || '',
      hold_sec: r.hold_sec ?? '', lead_min: r.lead_min ?? '', note: r.note || '',
    } : EMPTY);
    try {
      const d = await plcApi.alarmRuleSuggest(plcId, row.device);
      setSug(d);
      if (!r && d?.direction) setForm((f) => ({ ...f, rule_type: d.direction }));
      if (r?.pv_tag) preview(row.device, r.pv_tag, r);
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  const preview = async (device, pvTag, rule) => {
    if (!pvTag) { toast.info('감시 값 주소를 먼저 넣어주세요.'); return; }
    setBusy(true);
    try {
      const r = rule || form;
      const hasLimit = (r.rule_type === 'UPPER' || r.rule_type === 'LOWER') ? r.limit_value !== '' && r.limit_value != null
        : r.sp_tag && r.dev_limit !== '' && r.dev_limit != null;
      setPv(await plcApi.alarmRulePreview(plcId, device || sel, pvTag, hasLimit ? { ...r, pv_tag: pvTag } : null));
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const useLadder = (c) => {
    const r = c.rule;
    setForm((f) => ({ ...f, source: 'LADDER', rule_type: r.rule_type, pv_tag: r.pv_tag, sp_tag: r.sp_tag || '',
      limit_value: r.limit_value ?? '', dev_limit: r.dev_limit ?? '' }));
    preview(sel, r.pv_tag, { ...form, ...r });
  };

  const useSimilar = (c) => {
    setForm((f) => ({ ...f, pv_tag: c.pv_tag, unit: f.unit || c.unit || '' }));
    preview(sel, c.pv_tag, { ...form, pv_tag: c.pv_tag });
  };

  const save = async (status) => {
    setBusy(true);
    try {
      await plcApi.alarmRuleSave({ plcId, device: sel, ...form, status, alarm_nm: current?.label,
        source: form.source || 'MANUAL' });
      toast.success(status === 'CONFIRMED' ? '확정했습니다. 챗봇 알람 예상에 바로 쓰입니다.' : status === 'OFF' ? '사용 안 함으로 바꿨습니다.' : '초안으로 저장했습니다.');
      await load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const isDev = form.rule_type === 'DEV_HIGH' || form.rule_type === 'DEV_LOW';
  const ev = pv?.evaluation;
  const st = pv?.onsetStats;

  return (
    <Page>
      <PageHeader
        desc={(
          <>
            알람마다 <b>어떤 값이 얼마가 되면</b> 알람이 나는지 정합니다. <b>확정</b>한 규칙만 챗봇의 알람 예상 알림에 쓰이고
            (지금 변화 속도로 몇 분 뒤 한계에 닿을 가능성), 초안은 쓰이지 않습니다. 래더 비교 조건은 그대로 쓸 수 있고,
            이름이 비슷한 값과 과거 알람 때 값은 참고용 추천입니다.
          </>
        )}
        actions={<button type="button" className="ui-btn" onClick={load} disabled={!plcId}><IconRefresh size={15} />새로고침</button>}
      />

      <div className="ui-filter-bar ar-bar">
        <label>PLC</label>
        <PlcSelect value={plcId} onChange={setPlcId} style={{ minWidth: 240 }} />
        <select value={view} onChange={(e) => setView(e.target.value)}>
          <option value="all">알람 전체</option>
          <option value="rule">규칙 있는 알람</option>
          <option value="confirmed">확정된 규칙</option>
        </select>
        <input type="text" placeholder="주소·이름" value={search} onChange={(e) => setSearch(e.target.value)} style={{ width: 180 }} />
        <span className="ar-count">알람 {list.items.length}개 · 규칙 {list.ruleCount}개</span>
      </div>

      <div className="ar-body">
        <div className="card ar-list">
          <div className="card-h">알람 신호 <span className="ar-sub">({rows.length})</span></div>
          <div className="ar-list-scroll">
            <table className="ar-table">
              <thead><tr><th style={{ width: 70 }}>주소</th><th>이름</th><th style={{ width: 64 }}>규칙</th></tr></thead>
              <tbody>
                {loading && <tr><td colSpan={3} className="ar-empty">불러오는 중…</td></tr>}
                {!loading && rows.length === 0 && <tr><td colSpan={3} className="ar-empty">{listErr || (plcId ? '알람 신호가 없습니다.' : 'PLC를 골라주세요.')}</td></tr>}
                {!loading && rows.map((r) => (
                  <tr key={r.device} className={r.device === sel ? 'is-sel' : ''} onClick={() => choose(r)}>
                    <td className="ar-addr">{r.device}</td>
                    <td className="ar-name" title={r.comment || ''}>{r.comment || '(코멘트 없음)'}</td>
                    <td className="ar-c">{r.rule ? <span className={`ar-st ar-st-${r.rule.status}`}>{STATUS[r.rule.status]}</span> : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card ar-detail">
          {!current && <div className="ar-empty ar-pad">왼쪽에서 알람을 고르면 추천과 규칙 입력이 나옵니다.</div>}
          {current && (
            <>
              <div className="card-h">
                {current.label}
                {current.rule && <span className={`ar-st ar-st-${current.rule.status}`} style={{ marginLeft: 8 }}>{STATUS[current.rule.status]}</span>}
                {sug?.direction && <span className="ar-sub"> · 이름으로 본 방향: {sug.direction === 'UPPER' ? '상한' : '하한'}</span>}
              </div>
              <div className="ar-pad">
                <div className="ar-sec">추천</div>
                {!sug && <div className="ar-empty">추천을 찾는 중…</div>}
                {sug && (
                  <table className="ar-table ar-sug">
                    <thead><tr><th style={{ width: 90 }}>근거</th><th style={{ width: 80 }}>감시 값</th><th>내용</th><th style={{ width: 74 }} /></tr></thead>
                    <tbody>
                      {sug.ladder.map((c, i) => (
                        <tr key={`l${i}`}>
                          <td>래더 비교</td>
                          <td className="ar-addr">{c.device}</td>
                          <td>
                            {c.device} {c.op} {c.const}{c.via ? ` (${c.via} 경유)` : ''}
                            {!c.rule && <span className="ar-sub"> · 한계로 쓸 수 없음</span>}
                            {c.rule && !c.collected && <span className="ar-sub"> · 수집 안 함</span>}
                          </td>
                          <td className="ar-c">{c.rule && c.collected && <button type="button" className="ui-btn ui-btn-sm" onClick={() => useLadder(c)}>이 값으로</button>}</td>
                        </tr>
                      ))}
                      {sug.similar.map((c) => (
                        <tr key={c.pv_tag}>
                          <td>이름 비슷</td>
                          <td className="ar-addr">{c.pv_tag}</td>
                          <td>{c.comment || '-'}</td>
                          <td className="ar-c"><button type="button" className="ui-btn ui-btn-sm" onClick={() => useSimilar(c)}>선택</button></td>
                        </tr>
                      ))}
                      {!sug.ladder.length && !sug.similar.length && (
                        <tr><td colSpan={4} className="ar-empty">추천할 값이 없습니다. 감시 값 주소를 직접 넣어주세요.</td></tr>
                      )}
                    </tbody>
                  </table>
                )}

                <div className="ar-sec">규칙</div>
                <div className="ar-form">
                  <label>종류
                    <select value={form.rule_type} onChange={set('rule_type')}>
                      {TYPES.map((t) => <option key={t.v} value={t.v}>{t.label}</option>)}
                    </select>
                  </label>
                  <label>감시 값 주소<input value={form.pv_tag} onChange={set('pv_tag')} placeholder="예: D100" /></label>
                  {!isDev && <label>한계값<input value={form.limit_value} onChange={set('limit_value')} placeholder="예: 850" /></label>}
                  {isDev && <label>설정값 주소<input value={form.sp_tag} onChange={set('sp_tag')} placeholder="예: D200" /></label>}
                  {isDev && <label>허용 편차<input value={form.dev_limit} onChange={set('dev_limit')} placeholder="예: 10" /></label>}
                  <label>단위<input value={form.unit} onChange={set('unit')} placeholder="예: ℃" /></label>
                  <label>미리 알림(분)<input value={form.lead_min} onChange={set('lead_min')} placeholder="기본 15" /></label>
                  <label>알람 지속(초)<input value={form.hold_sec} onChange={set('hold_sec')} placeholder="래더 타이머" /></label>
                  <label className="ar-wide">메모<input value={form.note} onChange={set('note')} placeholder="확인한 내용 등" /></label>
                </div>
                <div className="ar-actions">
                  <button type="button" className="ui-btn" onClick={() => preview(sel, form.pv_tag)} disabled={busy}>미리보기</button>
                  <span className="ar-spacer" />
                  {current.rule && <button type="button" className="ui-btn" onClick={() => save('OFF')} disabled={busy}>사용 안 함</button>}
                  <button type="button" className="ui-btn" onClick={() => save('DRAFT')} disabled={busy}>초안 저장</button>
                  <button type="button" className="ui-btn ui-btn-primary" onClick={() => save('CONFIRMED')} disabled={busy}>확정</button>
                </div>

                {pv && (
                  <>
                    <div className="ar-sec">미리보기 — {pv.pvTag} 최근 24시간</div>
                    <TrendChart series={pv.series} onsets={pv.onsets24h} limit={isDev ? null : form.limit_value} unit={form.unit} />
                    <div className="ar-legend">
                      <i className="ar-lg-line" />값 <i className="ar-lg-onset" />알람 발생 <i className="ar-lg-limit" />한계
                      {pv.onsets24h.length > MAX_ONSET_MARKS && <span>(최근 24시간 알람 {pv.onsets24h.length}번 — 너무 많아 표시 생략)</span>}
                    </div>
                    <table className="ar-table ar-facts">
                      <tbody>
                        <tr><th>지금 값</th><td>{fmt(pv.current)}{form.unit}</td></tr>
                        <tr>
                          <th>지난 7일 알람</th>
                          <td>
                            {pv.onsetCount7d}번
                            {st?.count > 0 && ` — 켜질 때 값 중앙값 ${fmt(st.median)} (범위 ${fmt(st.min)} ~ ${fmt(st.max)}, ${st.count}번 기준)`}
                            {pv.onsetCount7d > 0 && !st?.count && ' — 켜질 때 값을 찾지 못했습니다'}
                          </td>
                        </tr>
                        {ev && (
                          <tr className={ev.state === 'warning' ? 'is-alarm' : ''}>
                            <th>이 규칙이면 지금</th>
                            <td><b>{STATE[ev.state] || ev.state}</b> — {(ev.reasons || []).join(' ')}</td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                    {pv.onsetCount7d > 200 && <div className="ar-note">알람이 7일에 {pv.onsetCount7d}번 켜졌습니다. 시뮬레이터처럼 자주 켜졌다 꺼지는 신호면 과거 값 통계는 참고하기 어렵습니다.</div>}
                  </>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </Page>
  );
}
