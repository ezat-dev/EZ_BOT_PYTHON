import { useCallback, useEffect, useRef, useState } from 'react';
import { IconRefresh } from '@tabler/icons-react';
import plcApi from '../../../api/bot/plcApi';
import plcAlarmTestApi from '../../../api/bot/plcAlarmTestApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import { useToast } from '../../common/Toast';
import { useSetpointWrite } from './SetpointWrite';

/**
 * 알람 관리 › 알람테스트 › 패턴알람 (온도·CP·속도, 2026-12-07)
 *  생산 중 LOT(bot_prc_work 시작 있음·종료 없음) → 제품·패턴 → 기준 범위(bot_mst_pattern_range + 패턴 줄의 하한·상한)
 *  + 짝지은 수집기 온도 주소의 현재값(PV)·설정값(SV), 7초마다 갱신
 *  조작: 시뮬레이터로 PV 주소 값을 바꾼다(목표값 + 걸리는 시간 분·초, 0분 0초 = 바로). [원래대로] = 시뮬레이터 샘플 범위로.
 *        2026-12-08 사용자 요청: 목표 옆에 "변화값 [0] 적용시간 [0]분 [0]초"
 *          적용시간 0 → 바로 / 변화값 0 → 적용시간 동안 목표까지 / 변화값 있음 → 적용시간마다 변화값씩 목표까지 (예 CP 1분에 0.1씩)
 *          시뮬레이터는 분당 변화를 받으므로 그렇게 바꿔 보낸다(계단이 아니라 같은 빠르기로 고르게 움직인다).
 *  판정: 1분마다(또는 [지금 판정]) 짝지은 항목은 수집기 실시간 값으로 — 범위 밖이면 온도/CP/속도 알림.
 * 값 단위: 수집기가 읽는 값(배율 적용 후, 예 ℃·%C·Hz) 그대로 — 시뮬레이터가 PLC 원시값으로 바꾼다.
 * 설정값 열 [설정값 변경] (2026-12-07): 짝지은 파라미터의 SV 주소에 쓴다 — 메인관리자 · 시뮬레이터 PLC 만 (SetpointWrite.jsx)
 * 기준 열 [기준 변경] (2026-12-08): 생산 중 패턴의 하한·상한을 바꾼다 — 원본 MES 표(매핑) + bot_mst_pattern (시뮬레이터가 아니라 실제 기준값)
 * 테스트 열 [미달]/[초과] (2026-12-08 시연용): 지금 값 → 기준 밖까지 약 2분 반 동안 고르게 옮기고 그 항목만 10초마다 판정
 *   → "약 N초 뒤 기준 미달 예상"(예상) 알람 창 → 기준 밖 "기준 미달"(발생) 알람 창. [원래대로]면 완료도 빨리. ([조작] 열은 그대로 1분 판정)
 */
const REFRESH_MS = 7000;
const CAT_TEXT = { TEMP: '온도', CP: 'CP', SPEED: '속도' };
const STEP = { TEMP: 5, CP: 0.02, SPEED: 3 };          // [하한]/[상한] 가 범위 밖으로 벗어나는 정도
const JUDGE_TEXT = { in: '기준 안', low: '기준 미달', high: '기준 초과' };
const DEMO_TEXT = { low: '미달 테스트 중', high: '초과 테스트 중', release: '되돌리는 중' };

const digits = (cat) => (cat === 'CP' ? 3 : cat === 'SPEED' ? 2 : 1);
const fmt = (v, cat) => {
  if (v == null || v === '') return '';
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v);
  return String(Number(n.toFixed(digits(cat))));
};
const rangeText = (r) => {
  const u = r.unit || '';
  if (r.lo != null && r.hi != null) return `${fmt(r.lo, r.category)} ~ ${fmt(r.hi, r.category)} ${u}`;
  if (r.lo != null) return `${fmt(r.lo, r.category)} ${u} 이상`;
  if (r.hi != null) return `${fmt(r.hi, r.category)} ${u} 이하`;
  return '범위 없음';
};
const ovText = (ov, cat) => {
  if (!ov) return '';
  if (ov.kind !== 'word') return '변경 중';
  if (!(ov.ratePerMin > 0)) return `고정 ${fmt(ov.target, cat)}`;
  return ov.done ? `${fmt(ov.target, cat)} 도달` : `${fmt(ov.target, cat)}까지 서서히`;
};

export default function PatternAlarmTest({ facCode, onChanged }) {
  const toast = useToast();
  const [data, setData] = useState(null);
  const [err, setErr] = useState('');
  const [stamp, setStamp] = useState(null);
  const [inputs, setInputs] = useState({});     // 항목 → { target, step, min, sec }
  const [busy, setBusy] = useState('');         // 항목 또는 'judge'
  const [edit, setEdit] = useState(null);       // 기준 변경 중 { item, lo, hi }
  const inflight = useRef(false);
  const sv = useSetpointWrite({ onDone: () => load(true) });

  const load = useCallback(async (quiet) => {
    if (!facCode || inflight.current) return;
    inflight.current = true;
    try {
      const d = await plcAlarmTestApi.pattern(facCode);
      setData(d);
      setErr('');
      setStamp(new Date());
    } catch (e) {
      setErr(getErrorMessage(e));
      if (!quiet) toast.error(getErrorMessage(e));
    } finally {
      inflight.current = false;
    }
  }, [facCode, toast]);

  useEffect(() => {
    setData(null);
    setInputs({});
    setEdit(null);
    setErr('');
    load(false);
    const t = setInterval(() => { if (!document.hidden) load(true); }, REFRESH_MS);
    return () => clearInterval(t);
  }, [load]);

  const inp = (item) => inputs[item] || { target: '', step: '0', min: '0', sec: '0' };
  const secsOf = (x) => (Number(x.min || 0) * 60) + Number(x.sec || 0);
  const durText = (secs) => { const m = Math.floor(secs / 60), sc = Math.round(secs % 60); return `${m ? `${m}분` : ''}${m && sc ? ' ' : ''}${sc || !m ? `${sc}초` : ''}`; };
  const setInp = (item, patch) => setInputs((m) => ({ ...m, [item]: { ...inp(item), ...patch } }));

  const quick = (r, side) => {
    const step = STEP[r.category] ?? 5;
    const v = side === 'low' ? r.lo - step : r.hi + step;
    setInp(r.item, { target: fmt(v, r.category) });
  };

  const apply = async (r) => {
    const x = inp(r.item);
    const target = Number(x.target);
    const secs = secsOf(x);
    if (x.target === '' || !Number.isFinite(target)) { toast.info('목표값을 넣어 주세요.'); return; }
    const step = x.step === '' ? 0 : Number(x.step);
    if (!Number.isFinite(secs) || secs < 0 || Number(x.min || 0) < 0 || Number(x.sec || 0) < 0) { toast.info('적용시간 분·초는 0 이상입니다 (0분 0초 = 바로).'); return; }
    if (!Number.isFinite(step) || step < 0) { toast.info('변화값은 0 이상입니다 (0 = 적용시간 동안 목표까지).'); return; }
    if (secs > 0 && !(step > 0) && r.current == null) { toast.info('지금 값을 읽지 못해 빠르기를 계산할 수 없습니다. 변화값을 넣거나 0분 0초(바로)로 해 주세요.'); return; }
    // 시뮬레이터는 분당 변화를 받는다 — 변화값이 있으면 "적용시간마다 변화값", 없으면 "적용시간 동안 목표까지"
    const rate = secs > 0 ? (step > 0 ? step : Math.abs(target - r.current)) / (secs / 60) : 0;
    if (secs > 0 && !(rate > 0)) { toast.info('지금 값과 목표가 같습니다.'); return; }
    const how = secs <= 0 ? `바로 ${target}` : step > 0 ? `${durText(secs)}마다 ${step}씩 ${target}까지` : `${durText(secs)} 동안 ${target}까지`;
    setBusy(r.item);
    try {
      await plcAlarmTestApi.simPoint({ facCode, pointCode: r.pointCode, action: 'value', target, rate });
      toast.success(`${r.item}: ${how} — 수집기 반영까지 1~2초`);
      load(true);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy('');
    }
  };

  const release = async (r) => {
    setBusy(r.item);
    try {
      await plcAlarmTestApi.simPoint({ facCode, pointCode: r.pointCode, action: 'release' });
      toast.success(`${r.item}: 원래대로(시뮬레이터 샘플 범위) 돌렸습니다.`);
      load(true);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy('');
    }
  };

  const demo = async (r, side) => {
    const word = side === 'low' ? '미달' : '초과';
    setBusy(r.item);
    try {
      const d = await plcAlarmTestApi.simPoint({ facCode, item: r.item, action: 'demo', side });
      const reach = Math.max(10, Math.round((d?.reachSec ?? 0) / 10) * 10);
      toast.success(`${r.item}: 기준 ${word} 테스트 시작 — ${fmt(d?.target, r.category)}${r.unit ? ` ${r.unit}` : ''}까지 서서히. `
        + `약 1분 안에 '${word} 예상', 약 ${reach >= 60 ? `${Math.floor(reach / 60)}분${reach % 60 ? ` ${reach % 60}초` : ''}` : `${reach}초`} 뒤 '${word}' 발생. 끝나면 [원래대로]`);
      onChanged?.();
      window.dispatchEvent(new Event('bot-notice-refresh'));   // 알람 창이 곧바로 10초 간격으로
      load(true);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy('');
    }
  };

  const startEdit = (r) => setEdit({ item: r.item, lo: r.lo != null ? fmt(r.lo, r.category) : '', hi: r.hi != null ? fmt(r.hi, r.category) : '' });

  const saveRange = async (r) => {
    const lo = edit.lo === '' ? null : Number(edit.lo);
    const hi = edit.hi === '' ? null : Number(edit.hi);
    if ((r.loCol && lo == null) || (r.hiCol && hi == null)) { toast.info('하한·상한을 넣어 주세요.'); return; }
    if ((lo != null && !Number.isFinite(lo)) || (hi != null && !Number.isFinite(hi))) { toast.info('숫자를 넣어 주세요.'); return; }
    if (lo != null && hi != null && lo > hi) { toast.info('하한이 상한보다 큽니다.'); return; }
    if (lo === r.lo && hi === r.hi) { setEdit(null); return; }
    setBusy(`range:${r.item}`);
    try {
      const d = await plcAlarmTestApi.rangeSave({ facCode, item: r.item, lo, hi });
      toast.success(`${r.item} 기준: ${rangeText(r)} → ${rangeText({ ...r, lo: d?.lo ?? lo, hi: d?.hi ?? hi })}`
        + ` (패턴 ${d?.ptrnCode ?? ''}${d?.source ? ` · 원본 ${d.source}` : ''}) — [지금 판정]으로 바로 확인`);
      setEdit(null);
      load(true);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy('');
    }
  };

  const judgeNow = async () => {
    setBusy('judge');
    try {
      const r = await plcApi.noticeRun(facCode);
      const errs = r?.errors ?? [];
      toast.success(`지금 판정했습니다. 조건 ${r?.conditions ?? 0}건${errs.length ? ` · 오류 ${errs.length}건` : ''}`);
      if (errs.length) toast.error(errs.join('\n'));
      onChanged?.();
      load(true);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy('');
    }
  };

  const prod = data?.prod;
  const items = data?.items ?? [];
  const unsaved = items.some((r) => r.pointCode && !r.pointSaved);
  const demoSide = data?.demo ?? {};

  return (
    <>
      <div className="au-strip">
        {prod ? (
          <>
            <span>생산 중 LOT <b>{prod.lotNo}</b></span>
            <span>제품 <b>{prod.prodName || prod.prodCode}</b> <span className="au-sub">{prod.prodCode}</span></span>
            <span>패턴 <b>{prod.ptrnCode || '없음'}</b></span>
            <span className="au-sub">시작 {String(prod.workStrt || '').replace('T', ' ').slice(0, 16)}</span>
          </>
        ) : <span>{data ? '생산 중인 작업이 없습니다.' : '불러오는 중…'}</span>}
        <span className="au-fill" />
        {stamp && <span className="au-sub">값 {stamp.toLocaleTimeString('ko-KR', { hour12: false })} 기준 · 7초마다</span>}
        <button type="button" className="ui-btn ui-btn-sm" onClick={() => load(false)}><IconRefresh size={14} />새로고침</button>
        <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" onClick={judgeNow} disabled={busy === 'judge'}>
          {busy === 'judge' ? '판정 중…' : '지금 판정'}
        </button>
      </div>
      {(err || data?.errors?.length || (data && !data.columnReady) || unsaved || (data && !data.simConfigured)) && (
        <div className="au-msgs">
          {err && <div className="au-msg">{err}</div>}
          {(data?.errors ?? []).map((m) => <div key={m} className="au-msg">{m}</div>)}
          {data && !data.columnReady && (
            <div className="au-msg">
              범위 ↔ 온도 주소 짝(point_code) 칸이 아직 없습니다. 아래 온도 주소는 이름으로 찾은 후보이고, 판정은 동기화된 온도 값(bot_prc_temp)으로 합니다.
              SQL(bot_mst_pattern_range_point.sql)을 적용하면 실시간 값으로 판정합니다.
            </div>
          )}
          {data?.columnReady && unsaved && (
            <div className="au-msg">'(후보)'로 표시된 항목은 짝이 저장되지 않아 판정에 실시간 값을 쓰지 않습니다. 기타설정 › 범위↔온도 주소에서 저장하세요.</div>
          )}
          {data && !data.simConfigured && <div className="au-msg">시뮬레이터 키(BIGDATA_SIM_PANEL_KEY)가 없어 값을 바꿀 수 없습니다.</div>}
        </div>
      )}
      <div className="au-scroll">
        <table className="au-table au-ptable">
          <colgroup>
            <col style={{ width: 112 }} /><col style={{ width: 42 }} /><col style={{ width: 150 }} />
            <col style={{ width: 92 }} /><col style={{ width: 104 }} /><col style={{ width: 72 }} /><col /><col style={{ width: 112 }} />
          </colgroup>
          <thead>
            <tr>
              <th>항목</th><th>구분</th><th>기준(하한~상한)</th><th className="is-r">현재값</th><th className="is-r">설정값</th>
              <th>판정</th><th>조작 (시뮬레이터 PV 값)</th><th>테스트</th>
            </tr>
          </thead>
          <tbody>
            {items.map((r) => {
              const out = r.judge === 'low' || r.judge === 'high';
              const p = r.point;
              const canSim = Boolean(r.simulator && p?.pvAddress && data?.simConfigured);
              const x = inp(r.item);
              const secs = secsOf(x);
              const why = !p ? '짝지은 온도 주소가 없습니다' : !p.pvAddress ? 'PV 주소가 없습니다' : !r.simulator ? '시뮬레이터 PLC 가 아닙니다' : '';
              const pointTitle = p ? `${p.code} ${p.name} · PLC ${p.plcName || p.equipId} · PV ${p.pvAddress || '-'}${p.svAddress ? ` · SV ${p.svAddress}` : ''} · 배율 ${p.scale ?? 1}` : '';
              return (
                <tr key={r.item} className={out ? 'is-alarm' : ''}>
                  <td title={pointTitle}>
                    {r.item}
                    <div className="au-sub">
                      {p ? `${p.code} · ${p.pvAddress || 'PV 없음'}${r.pointSaved ? '' : ' (후보)'}` : (r.pointMissing ? `${r.pointCode} 없음` : '짝 없음')}
                    </div>
                  </td>
                  <td>{CAT_TEXT[r.category] || r.category}</td>
                  <td title={`${r.loCol || '-'} ~ ${r.hiCol || '-'}`}>
                    {edit?.item === r.item ? (
                      <div className="au-range-edit">
                        <input type="number" step="any" className="au-num-s" value={edit.lo} disabled={!r.loCol}
                          onChange={(e) => setEdit({ ...edit, lo: e.target.value })} aria-label={`${r.item} 하한`} placeholder="하한" />
                        <span>~</span>
                        <input type="number" step="any" className="au-num-s" value={edit.hi} disabled={!r.hiCol}
                          onChange={(e) => setEdit({ ...edit, hi: e.target.value })} aria-label={`${r.item} 상한`} placeholder="상한" />
                        <span className="au-sub">{r.unit}</span>
                        <div className="au-range-btns">
                          <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" disabled={busy === `range:${r.item}`}
                            onClick={() => saveRange(r)}>{busy === `range:${r.item}` ? '저장 중…' : '저장'}</button>
                          <button type="button" className="ui-btn ui-btn-sm" onClick={() => setEdit(null)}>취소</button>
                        </div>
                      </div>
                    ) : (
                      <>
                        {rangeText(r)}
                        <div>
                          <button type="button" className="ui-btn ui-btn-sm au-sv-btn" disabled={!prod?.ptrnCode || !(r.loCol || r.hiCol)}
                            title={!prod?.ptrnCode ? '생산 중인 패턴이 없습니다' : `패턴 ${prod.ptrnCode} 의 ${r.item} 하한·상한 바꾸기 (원본 MES 표에도 저장)`}
                            onClick={() => startEdit(r)}>기준 변경</button>
                        </div>
                      </>
                    )}
                  </td>
                  <td className="is-r" title={r.override ? `시뮬레이터: ${ovText(r.override, r.category)}` : ''}>
                    {r.current != null ? `${fmt(r.current, r.category)} ${r.unit || ''}` : <span className="au-sub">값 없음</span>}
                    {r.override && <div className="au-sub">{ovText(r.override, r.category)}</div>}
                  </td>
                  <td className="is-r">
                    {r.setValue != null ? fmt(r.setValue, r.category) : <span className="au-sub">-</span>}
                    {p?.svAddress && (
                      <div>
                        <button type="button" className="ui-btn ui-btn-sm au-sv-btn" disabled={Boolean(sv.why(p)) || sv.busy}
                          title={sv.why(p) || `${p.svAddress} 설정값 변경 (허용 ${p.svMin ?? '-'} ~ ${p.svMax ?? '-'} ${p.unitLabel ?? ''})`}
                          onClick={() => sv.start(p)}>설정값 변경</button>
                      </div>
                    )}
                  </td>
                  <td className={out ? 'au-strong' : ''}>{JUDGE_TEXT[r.judge] || (r.active ? '-' : '비교 안 함')}</td>
                  <td className="au-ctl-td">
                    <div className="au-ctl" title={why}>
                      <span className="au-ctl-g">
                        <button type="button" className="ui-btn ui-btn-sm" disabled={!canSim || r.lo == null} onClick={() => quick(r, 'low')}>하한</button>
                        <button type="button" className="ui-btn ui-btn-sm" disabled={!canSim || r.hi == null} onClick={() => quick(r, 'high')}>상한</button>
                        <span className="au-ctl-lbl">목표</span>
                        <input type="number" step="any" className="au-num" value={x.target} disabled={!canSim}
                          placeholder={r.current != null ? fmt(r.current, r.category) : ''}
                          onChange={(e) => setInp(r.item, { target: e.target.value })} aria-label={`${r.item} 목표값`} />
                      </span>
                      <span className="au-ctl-g">
                        <span className="au-ctl-lbl">변화값</span>
                        <input type="number" step="any" min={0} className="au-num-s" value={x.step} disabled={!canSim}
                          onChange={(e) => setInp(r.item, { step: e.target.value })} aria-label={`${r.item} 변화값`}
                          title="적용시간마다 바뀌는 양 (예 CP 0.1). 0 = 적용시간 동안 목표까지" />
                      </span>
                      <span className="au-ctl-g">
                        <span className="au-ctl-lbl">적용시간</span>
                        <input type="number" step="1" min={0} className="au-num-t" value={x.min} disabled={!canSim}
                          onChange={(e) => setInp(r.item, { min: e.target.value })} aria-label={`${r.item} 걸리는 시간 분`} title="적용시간 (0분 0초 = 바로)" />
                        <span className="au-ctl-lbl">분</span>
                        <input type="number" step="1" min={0} max={59} className="au-num-t" value={x.sec} disabled={!canSim}
                          onChange={(e) => setInp(r.item, { sec: e.target.value })} aria-label={`${r.item} 걸리는 시간 초`} title="적용시간 (0분 0초 = 바로)" />
                        <span className="au-ctl-lbl">초</span>
                      </span>
                      <span className="au-ctl-g">
                        <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" disabled={!canSim || busy === r.item} onClick={() => apply(r)}
                          title={secs > 0 ? (Number(x.step) > 0 ? `${durText(secs)}마다 ${x.step}씩` : `${durText(secs)} 동안 서서히`) : '바로 적용'}>{secs > 0 ? '서서히 적용' : '적용'}</button>
                        <button type="button" className="ui-btn ui-btn-sm" disabled={!canSim || busy === r.item || !r.override} onClick={() => release(r)}>원래대로</button>
                      </span>
                    </div>
                  </td>
                  <td className="au-ctl-td">
                    <div className="au-ctl" title={why || '약 2분 반 동안 기준 밖까지 옮기며 10초마다 판정 — 예상 → 발생'}>
                      <span className="au-ctl-g">
                        <button type="button" className="ui-btn ui-btn-sm" disabled={!canSim || !r.pointSaved || !r.active || r.lo == null || busy === r.item}
                          onClick={() => demo(r, 'low')}>미달</button>
                        <button type="button" className="ui-btn ui-btn-sm" disabled={!canSim || !r.pointSaved || !r.active || r.hi == null || busy === r.item}
                          onClick={() => demo(r, 'high')}>초과</button>
                      </span>
                      {demoSide[r.item] && <span className="au-sub">{DEMO_TEXT[demoSide[r.item]] || '테스트 중'}</span>}
                    </div>
                  </td>
                </tr>
              );
            })}
            {data && !items.length && <tr><td colSpan={8} className="au-empty">기준 범위 항목이 없습니다.</td></tr>}
            {!data && <tr><td colSpan={8} className="au-empty">{err || '불러오는 중…'}</td></tr>}
          </tbody>
        </table>
      </div>
      {sv.dialog}
      <div className="ui-side-foot">
        값은 수집기 단위(배율 적용 후) 그대로 넣습니다. 판정은 1분마다(또는 [지금 판정]) — 범위 밖이면 온도·CP·속도 알림이 발생하고 포털 가운데 알람 창과 위젯에 뜹니다.
        목표 옆 변화값·적용시간: 적용시간 0분 0초 = 바로, 변화값 0 = 적용시간 동안 목표까지, 변화값이 있으면 적용시간마다 그만큼씩(예 CP 1분에 0.1씩) 목표까지. 서서히 바꾸면 "약 N분 뒤 기준 초과 예상 / 기준 미달 예상"(예상)을 먼저 볼 수 있습니다
        (1분에 한 점·5점 이상, 최근 값이 기준 폭의 20% 이상 움직여야 값 변화로 봅니다 — 예상을 보려면 10분 이상으로 넣어 보세요). 테스트가 끝나면 [원래대로]를 눌러 주세요.
        [테스트] [미달]/[초과]는 시연용 — 약 30초 뒤 '예상', 약 1분 반 뒤 '발생' 알람 창. 끝나면 [원래대로].
        [기준 변경]은 테스트용이 아니라 생산 중 패턴의 실제 하한·상한(원본 MES 표와 챗봇 기준)을 바꿉니다.
      </div>
    </>
  );
}
