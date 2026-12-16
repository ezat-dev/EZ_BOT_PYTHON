import { useCallback, useEffect, useRef, useState } from 'react';
import { IconRefresh } from '@tabler/icons-react';
import plcApi from '../../../api/bot/plcApi';
import plcAlarmTestApi from '../../../api/bot/plcAlarmTestApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import { useToast } from '../../common/Toast';
import { useConfirm } from '../../common/ConfirmDialog';

/**
 * 알람 관리 › 알람테스트 › 경도알람 (2026-12-07, 2026-12-08 패턴알람과 같은 모양으로 — 사용자 요청)
 *  설비의 예시 MES 스키마(BATCH-01 ez_bot_batch · MESH-01 ez_bot_mesh · CONT-01 ez_bot_cm)의 진행 중 LOT·제품 경도 기준.
 *  표: 항목 · 기준(하한~상한) · 최근값 · 판정 · 조작 · 테스트  (경도 알림은 표면경도 평균만 판정 — 심부·유효경화깊이는 '비교 안 함')
 *  조작: 목표 표면경도로 '공정순회' 한 줄 등록 → bot_prc_spc 동기화 → 지금 판정 (자바 hardness/save 가 한 번에)
 *        [원래대로] = 테스트로 넣은 줄(메모 '알람 테스트…')을 예시 MES·bot_prc_spc 에서 지운다 → 정상으로
 *  테스트 [미달]/[초과]: 기준 끝 가까운 값 watchN(5)회 등록 → '기준 미달 예상' 알람 창 → DEMO_WAIT_SEC 뒤 기준 밖 1회 → '기준 미달' 알람 창
 *        경도 '예상'은 최근 5회 중 4회가 기준 폭의 끝 25% 안, '발생'은 최근 24시간 안에 기준 밖 (알람설정 › 경도 옵션)
 */
const HRC = [10, 70];
const STEP = 1;                 // [하한]/[상한] 가 기준 밖으로 벗어나는 정도 (HRC)
const DEMO_WAIT_SEC = 30;
const JUDGE_TEXT = { in: '기준 안', low: '기준 미달', high: '기준 초과' };
const DEMO_TEXT = { low: '미달 테스트 중', high: '초과 테스트 중' };
const r1 = (v) => Math.round(v * 10) / 10;
const clampH = (v) => Math.min(HRC[1], Math.max(HRC[0], v));
const fmt = (v, d = 1) => (v == null || v === '' ? '' : String(Number(Number(v).toFixed(d))));
const rangeText = (lo, hi, u) => (lo == null && hi == null ? '기준 없음' : `${fmt(lo, 2)} ~ ${fmt(hi, 2)} ${u}`);
const judgeOf = (v, lo, hi) => (v == null || lo == null || hi == null ? null : v < lo ? 'low' : v > hi ? 'high' : 'in');
const mid = (a, b) => (a != null && b != null ? (a + b) / 2 : a ?? b);
const wait = (ms) => new Promise((res) => { setTimeout(res, ms); });

export default function HardnessAlarmTest({ facCode, onChanged }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [data, setData] = useState(null);
  const [err, setErr] = useState('');
  const [stamp, setStamp] = useState(null);
  const [target, setTarget] = useState('');
  const [busy, setBusy] = useState('');           // 'save' | 'restore' | 'judge' | 'demo'
  const [demo, setDemo] = useState(null);         // { side, left }
  const alive = useRef(true);

  const load = useCallback(async () => {
    if (!facCode) return;
    try {
      setData(await plcAlarmTestApi.hardness(facCode));
      setErr('');
      setStamp(new Date());
    } catch (e) {
      setData(null);
      setErr(getErrorMessage(e));
    }
  }, [facCode]);
  useEffect(() => { alive.current = true; setData(null); setTarget(''); setDemo(null); load(); return () => { alive.current = false; }; }, [load]);

  const run = data?.running;
  const sp = run?.spec || {};
  const set = data?.setting || {};
  const latest = (data?.recent ?? [])[0];
  const cur = latest ? Number(latest.value) : null;
  const judge = judgeOf(cur, sp.surfMin, sp.surfMax);
  const canSave = Boolean(run && sp.surfMin != null && sp.surfMax != null);

  const refreshNotices = () => { onChanged?.(); window.dispatchEvent(new Event('bot-notice-refresh')); };

  const register = async (series, memo) => {
    const body = { facCode, woNo: run.woNo, series, memo,
      core: sp.coreMin != null ? fmt(mid(sp.coreMin, sp.coreMax)) : '', ecd: sp.ecdMin != null ? fmt(mid(sp.ecdMin, sp.ecdMax), 2) : '' };
    const r = await plcAlarmTestApi.hardnessSave(body);
    if (r?.syncError) toast.error(r.syncError);
    if (r?.runError) toast.error(r.runError);
    return r;
  };

  const quick = (side) => setTarget(fmt(clampH(side === 'low' ? sp.surfMin - STEP : sp.surfMax + STEP)));

  const apply = async () => {
    const t = Number(target);
    if (target === '' || !Number.isFinite(t)) { toast.info('목표값을 넣어 주세요.'); return; }
    if (t < HRC[0] || t > HRC[1]) { toast.info(`표면경도는 ${HRC[0]}~${HRC[1]} HRC 입니다.`); return; }
    setBusy('save');
    try {
      await register([t], `알람 테스트 — 조작 ${t}`);
      toast.success(`표면경도: ${t} HRC 등록 — 판정 ${JUDGE_TEXT[judgeOf(t, sp.surfMin, sp.surfMax)] || '-'}`);
      refreshNotices();
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy('');
    }
  };

  const restore = async () => {
    const ok = await confirm({
      title: '원래대로',
      message: `테스트로 넣은 경도 줄(메모가 '알람 테스트'로 시작, 최근 2일)을 예시 MES(${data?.schema})와 bot_prc_spc 에서 지웁니다.\n`
        + '지운 뒤 지금 판정해 경도 알림이 정상으로 돌아옵니다.',
      confirmText: '지우기',
    });
    if (!ok) return;
    setBusy('restore');
    try {
      const r = await plcAlarmTestApi.hardnessSave({ facCode, action: 'restore' });
      toast.success(`표면경도: 원래대로 — 테스트 줄 ${r?.save?.restored ?? 0}개를 지웠습니다.`);
      refreshNotices();
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy('');
    }
  };

  const startDemo = async (side) => {
    const word = side === 'low' ? '미달' : '초과';
    const lo = sp.surfMin, hi = sp.surfMax, w = hi - lo;
    const band = w * ((set.bandPct ?? 25) / 100);
    const n = set.watchN ?? 5;
    // 기준 끝 가까이(끝 25% 폭 안) — 하한 쪽이면 하한 바로 위, 상한 쪽이면 상한 바로 아래
    const near = Array.from({ length: n }, (_, i) => {
      const f = [0.5, 0.3, 0.6, 0.4, 0.35, 0.55, 0.45][i % 7];
      return r1(side === 'low' ? lo + band * f : hi - band * f);
    });
    const out = r1(clampH(side === 'low' ? lo - Math.max(STEP, band * 0.6) : hi + Math.max(STEP, band * 0.6)));
    setBusy('demo');
    setDemo({ side, left: null });
    try {
      await register(near, `알람 테스트 — ${word} 예상`);
      toast.success(`표면경도: 기준 ${word} 테스트 시작 — ${side === 'low' ? '하한' : '상한'} 가까운 값 ${n}회 등록. `
        + `곧 '${word} 예상', 약 ${DEMO_WAIT_SEC}초 뒤 ${out} HRC 로 '${word}' 발생. 끝나면 [원래대로]`);
      refreshNotices();
      load();
      for (let s = DEMO_WAIT_SEC; s > 0; s -= 1) {
        if (!alive.current) return;
        setDemo({ side, left: s });
        await wait(1000);
      }
      if (!alive.current) return;
      setDemo({ side, left: 0 });
      await register([out], `알람 테스트 — ${word}`);
      toast.success(`표면경도: ${out} HRC 등록 — 기준 ${word} 발생`);
      refreshNotices();
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      if (alive.current) { setBusy(''); setDemo(null); }
    }
  };

  const judgeNow = async () => {
    setBusy('judge');
    try {
      const r = await plcApi.noticeRun(facCode);
      const errs = r?.errors ?? [];
      toast.success(`지금 판정했습니다. 조건 ${r?.conditions ?? 0}건${errs.length ? ` · 오류 ${errs.length}건` : ''}`);
      if (errs.length) toast.error(errs.join('\n'));
      refreshNotices();
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy('');
    }
  };

  const work = data?.work;
  const differ = work && run && work.lotNo !== run.lotNo;
  const why = !run ? '진행 중인 LOT 이 없습니다' : !canSave ? '제품 경도 기준이 없습니다' : '';
  const locked = Boolean(busy) || !canSave;
  const rows = [
    { key: 'surf', item: '표면경도', lo: sp.surfMin, hi: sp.surfMax, unit: 'HRC', txt: sp.surfTxt, main: true },
    { key: 'core', item: '심부경도', lo: sp.coreMin, hi: sp.coreMax, unit: 'HRC', txt: sp.coreTxt },
    { key: 'ecd', item: '유효경화깊이', lo: sp.ecdMin, hi: sp.ecdMax, unit: 'mm', txt: sp.ecdTxt },
  ];

  return (
    <>
      <div className="au-strip">
        {run ? (
          <>
            <span>진행 중 LOT <b>{run.lotNo}</b> <span className="au-sub">{run.woNo}</span></span>
            <span>제품 <b>{run.prodNm || run.prodCd}</b> <span className="au-sub">{run.prodCd}</span></span>
            <span className="au-sub">시작 {String(run.startDt || '').slice(0, 16)} · 검사 {run.inspCnt}건</span>
          </>
        ) : <span>{err || (data ? '진행 중인 LOT 이 없습니다.' : '불러오는 중…')}</span>}
        <span className="au-fill" />
        {stamp && <span className="au-sub">값 {stamp.toLocaleTimeString('ko-KR', { hour12: false })} 기준 · 예시 MES {data?.schema}</span>}
        <button type="button" className="ui-btn ui-btn-sm" onClick={load}><IconRefresh size={14} />새로고침</button>
        <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" onClick={judgeNow} disabled={busy === 'judge'}>
          {busy === 'judge' ? '판정 중…' : '지금 판정'}
        </button>
      </div>
      {(differ || (data?.setting && !data.setting.applies)) && (
        <div className="au-msgs">
          {differ && <div className="au-msg">챗봇 DB(bot_prc_work)의 생산 중 LOT 은 {work.lotNo} 입니다. 예시 MES 진행 중 LOT 과 다릅니다 — 작업 동기화를 확인하세요.</div>}
          {data?.setting && !data.setting.applies && <div className="au-msg">경도 알림이 이 설비에 꺼져 있습니다(알람설정 › 경도). 등록해도 알림은 뜨지 않습니다.</div>}
        </div>
      )}
      <div className="au-scroll">
        <table className="au-table au-ptable">
          <colgroup>
            <col style={{ width: 112 }} /><col style={{ width: 150 }} /><col style={{ width: 104 }} /><col style={{ width: 72 }} />
            <col /><col style={{ width: 112 }} />
          </colgroup>
          <thead>
            <tr><th>항목</th><th>기준(하한~상한)</th><th className="is-r">최근값</th><th>판정</th><th>조작 (예시 MES 경도 값)</th><th>테스트</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const out = r.main && (judge === 'low' || judge === 'high');
              return (
                <tr key={r.key} className={out ? 'is-alarm' : ''}>
                  <td title={r.txt || ''}>{r.item}<div className="au-sub">{r.main ? '표면경도 평균' : '판정 안 함'}</div></td>
                  <td title={r.txt || ''}>{rangeText(r.lo, r.hi, r.unit)}</td>
                  <td className="is-r" title={latest && r.main ? `LOT ${latest.lot} · ${String(latest.at || '').replace('T', ' ').slice(0, 16)}` : ''}>
                    {r.main
                      ? (cur != null ? `${fmt(cur)} HRC` : <span className="au-sub">값 없음</span>)
                      : <span className="au-sub">-</span>}
                    {r.main && latest && <div className="au-sub">{String(latest.at || '').replace('T', ' ').slice(5, 16)}</div>}
                  </td>
                  <td className={out ? 'au-strong' : ''}>{r.main ? (JUDGE_TEXT[judge] || '-') : '비교 안 함'}</td>
                  <td className="au-ctl-td">
                    {r.main ? (
                      <div className="au-ctl" title={why}>
                        <span className="au-ctl-g">
                          <button type="button" className="ui-btn ui-btn-sm" disabled={locked} onClick={() => quick('low')}>하한</button>
                          <button type="button" className="ui-btn ui-btn-sm" disabled={locked} onClick={() => quick('high')}>상한</button>
                          <span className="au-ctl-lbl">목표</span>
                          <input type="number" step="0.1" className="au-num" value={target} disabled={locked}
                            placeholder={cur != null ? fmt(cur) : ''} onChange={(e) => setTarget(e.target.value)} aria-label="표면경도 목표값" />
                          <span className="au-ctl-lbl">HRC</span>
                        </span>
                        <span className="au-ctl-g">
                          <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" disabled={locked} onClick={apply}
                            title="목표 표면경도로 '공정순회' 한 줄 등록 → 동기화 → 판정">{busy === 'save' ? '등록 중…' : '적용'}</button>
                          <button type="button" className="ui-btn ui-btn-sm" disabled={Boolean(busy) || !data} onClick={restore}
                            title="테스트로 넣은 경도 줄을 지워 정상으로">{busy === 'restore' ? '되돌리는 중…' : '원래대로'}</button>
                        </span>
                      </div>
                    ) : <span className="au-sub">-</span>}
                  </td>
                  <td className="au-ctl-td">
                    {r.main ? (
                      <div className="au-ctl" title={why || `기준 끝 가까운 값 ${set.watchN ?? 5}회 → '예상', 약 ${DEMO_WAIT_SEC}초 뒤 기준 밖 1회 → '발생'`}>
                        <span className="au-ctl-g">
                          <button type="button" className="ui-btn ui-btn-sm" disabled={locked} onClick={() => startDemo('low')}>미달</button>
                          <button type="button" className="ui-btn ui-btn-sm" disabled={locked} onClick={() => startDemo('high')}>초과</button>
                        </span>
                        {demo && (
                          <span className="au-sub">
                            {DEMO_TEXT[demo.side]}{demo.left ? ` · 발생까지 ${demo.left}초` : ''}
                          </span>
                        )}
                      </div>
                    ) : null}
                  </td>
                </tr>
              );
            })}
            {!data && <tr><td colSpan={6} className="au-empty">{err || '불러오는 중…'}</td></tr>}
          </tbody>
        </table>
        <div className="au-sec">최근 경도 (bot_prc_spc) <span className="au-sub">최근 {set.recentHours ?? 24}시간 안에 잰 값 중 기준 밖이면 발생</span></div>
        <table className="au-table" style={{ flexShrink: 0 }}>
          <thead><tr><th>LOT</th><th className="is-r">표면경도 평균</th><th>기준</th><th>측정 시각</th></tr></thead>
          <tbody>
            {(data?.recent ?? []).map((x) => {
              const v = Number(x.value); const lo = Number(x.min); const hi = Number(x.max);
              const bad = Number.isFinite(v) && (v < lo || v > hi);
              return (
                <tr key={`${x.lot}-${x.at}-${x.value}`} className={bad ? 'is-alarm' : ''}>
                  <td>{x.lot}</td><td className="is-r">{x.value}</td><td>{x.min} ~ {x.max}</td><td>{String(x.at || '').replace('T', ' ').slice(0, 16)}</td>
                </tr>
              );
            })}
            {data && !(data.recent ?? []).length && <tr><td colSpan={4} className="au-empty">{data.recentError || '최근 경도가 없습니다.'}</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="ui-side-foot">
        값은 예시 MES 경도(공정순회)로 등록되고, 바로 동기화·판정합니다. 경도 알림은 표면경도 평균만 봅니다 — 최근 {set.recentHours ?? 24}시간 안에 기준 밖이면 '기준 미달 / 기준 초과'(발생),
        최근 {set.watchN ?? 5}회 중 {set.watchM ?? 4}회가 기준 폭의 끝 {set.bandPct ?? 25}% 안이면 '기준 미달 예상 / 기준 초과 예상'(예상).
        [테스트] [미달]/[초과]는 시연용 — 곧 '예상', 약 {DEMO_WAIT_SEC}초 뒤 '발생' 알람 창. 끝나면 [원래대로](테스트로 넣은 줄을 지웁니다).
      </div>
    </>
  );
}
