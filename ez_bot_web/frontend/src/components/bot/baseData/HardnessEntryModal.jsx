import { useCallback, useEffect, useMemo, useState } from 'react';
import { IconDeviceFloppy, IconRefresh, IconSearch } from '@tabler/icons-react';
import sysBaseDataApi from '../../../api/bot/sysBaseDataApi';
import admSysApi from '../../../api/bot/admSysApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import Modal from '../../common/Modal';
import { useToast } from '../../common/Toast';

/**
 * 경도 입력 (2026-12-07 사용자 요청 — "경도값을 추가할 때는 LOT 선택 후 선택한 로트에 경도값을 저장")
 *
 *   위: LOT 고르기 — 진행 중 LOT 먼저, 그다음 최근 시작 순(작업지시 *_prc_work_order). 찾기는 LOT·작업지시·제품.
 *   아래: 고른 LOT 의 제품 경도 기준(*_mst_product) + 측정값 입력. 평균·판정은 입력하는 대로 보인다.
 *   저장 → Python insert_hardness 가 검사번호·평균·판정·설비/제품 코드를 채워 경도 검사 표(*_prc_hardness)에 한 줄 넣는다.
 *   [지금 동기화] → 기존 동기화 실행(/bot/adm/sys/sync/execute/P_IU, bot_prc_spc, 최신순).
 */

const HRC = [10, 70];
const ECD = [0, 5];
const pad = (n) => String(n).padStart(2, '0');
const toLocalInput = (s) => (s ? String(s).replace(' ', 'T').slice(0, 16) : '');
const nowLocal = () => {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
};
const shortDt = (s) => {
  if (!s) return '';
  const t = String(s);
  return t.slice(0, 4) === String(new Date().getFullYear()) ? t.slice(5, 16) : t.slice(2, 16);
};
const num = (v) => {
  if (v == null || String(v).trim() === '') return null;
  const x = Number(v);
  return Number.isFinite(x) ? x : NaN;
};
const g = (v) => (v == null ? '' : String(Number(v)));
const range = (lo, hi, unit) => (lo == null || hi == null ? '기준 없음' : `${g(lo)}~${g(hi)}${unit ? ` ${unit}` : ''}`);

/** 판정 — Python hardness_judge 와 같은 규칙 */
function judgeOf(spec, avg, core, ecd) {
  const why = [];
  if (!spec || avg == null) return { judge: '', why };
  const { surfMin: sl, surfMax: sh, coreMin: cl, coreMax: ch, ecdMin: el, ecdMax: eh } = spec;
  if (sl != null && sh != null) {
    if (avg > sh) why.push(`표면경도 상한 초과 (기준 ${g(sl)}~${g(sh)} HRC)`);
    else if (avg < sl) why.push(`표면경도 하한 미달 (기준 ${g(sl)}~${g(sh)} HRC)`);
  }
  if (core != null && cl != null && ch != null) {
    if (core > ch) why.push(`심부경도 상한 초과 (기준 ${g(cl)}~${g(ch)} HRC)`);
    else if (core < cl) why.push(`심부경도 하한 미달 (기준 ${g(cl)}~${g(ch)} HRC)`);
  }
  if (ecd != null && el != null && eh != null) {
    if (ecd > eh) why.push(`유효경화깊이 초과 (기준 ${g(el)}~${g(eh)} mm)`);
    else if (ecd < el) why.push(`유효경화깊이 미달 (기준 ${g(el)}~${g(eh)} mm)`);
  }
  return { judge: why.length ? 'NG' : 'OK', why };
}

const EMPTY = { surf1: '', surf2: '', surf3: '', core: '', ecd: '', memo: '' };

export default function HardnessEntryModal({ open, schema, schemaLabel, onClose, onSaved }) {
  const toast = useToast();
  const [data, setData] = useState(null);         // hardnessLots 응답
  const [loading, setLoading] = useState(false);
  const [q, setQ] = useState('');
  const [lot, setLot] = useState(null);
  const [form, setForm] = useState({ ...EMPTY, inspType: '', inspDt: '', inspectorId: '' });
  const [saving, setSaving] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [last, setLast] = useState(null);         // 마지막 저장 결과

  const load = useCallback(async (query) => {
    setLoading(true);
    try {
      const d = await sysBaseDataApi.hardnessLots({ schema, q: query || undefined, limit: 100 });
      setData(d);
      return d;
    } catch (e) {
      toast.error(getErrorMessage(e));
      return null;
    } finally {
      setLoading(false);
    }
  }, [schema, toast]);

  useEffect(() => {
    if (!open) return;
    setLot(null);
    setQ('');
    setLast(null);
    setData(null);
    load('').then((d) => {
      setForm({ ...EMPTY, inspType: d?.inspTypes?.[0] ?? '', inspDt: toLocalInput(d?.now) || nowLocal(), inspectorId: '' });
    });
  }, [open, load]);

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  // ===== 계산 =====
  const calc = useMemo(() => {
    const errs = {};
    const pts = ['surf1', 'surf2', 'surf3'].map((k) => {
      const v = num(form[k]);
      if (Number.isNaN(v) || (v != null && (v < HRC[0] || v > HRC[1]))) errs[k] = `${HRC[0]}~${HRC[1]}`;
      return v;
    });
    const given = pts.filter((v) => v != null && !Number.isNaN(v));
    const avg = given.length ? Math.round((given.reduce((a, b) => a + b, 0) / given.length) * 10) / 10 : null;
    const core = num(form.core);
    if (Number.isNaN(core) || (core != null && (core < HRC[0] || core > HRC[1]))) errs.core = `${HRC[0]}~${HRC[1]}`;
    const ecd = num(form.ecd);
    if (Number.isNaN(ecd) || (ecd != null && (ecd <= ECD[0] || ecd > ECD[1]))) errs.ecd = `${ECD[0]} 초과 ${ECD[1]} 이하`;
    if (form.inspDt && form.inspDt > nowLocal()) errs.inspDt = '지금보다 뒤';
    const ok = !Object.keys(errs).length;
    const j = ok && lot ? judgeOf(lot.spec, avg, Number.isNaN(core) ? null : core, Number.isNaN(ecd) ? null : ecd) : { judge: '', why: [] };
    return { errs, avg, given: given.length, ...j };
  }, [form, lot]);

  const canSave = Boolean(lot) && calc.given > 0 && !Object.keys(calc.errs).length && form.inspType && !saving;

  const save = async () => {
    if (!canSave) return;
    setSaving(true);
    try {
      const r = await sysBaseDataApi.hardnessInsert({
        schema,
        woNo: lot.woNo,
        lotNo: lot.lotNo,
        inspType: form.inspType,
        inspDt: form.inspDt,
        surf1: form.surf1, surf2: form.surf2, surf3: form.surf3,
        core: form.core, ecd: form.ecd,
        inspectorId: form.inspectorId || undefined,
        memo: form.memo,
      });
      setLast(r);
      toast.success(`${r?.inspNo} 저장 — ${lot.lotNo}, 평균 ${r?.surfAvg} HRC, ${r?.judge}`);
      setForm((f) => ({ ...f, ...EMPTY }));
      onSaved?.(r);
      const d = await load(q);
      const again = d?.lots?.find((x) => x.woNo === lot.woNo);
      if (again) setLot(again);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const syncNow = async () => {
    if (!data?.facCode) return;
    setSyncing(true);
    try {
      const msg = await admSysApi.executeSync({ tgtTable: 'bot_prc_spc', facCode: data.facCode, srcDb: schema, direction: 'DESC' });
      toast.success(typeof msg === 'string' ? msg : '동기화했습니다.');
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSyncing(false);
    }
  };

  const sp = lot?.spec;
  const field = (k, label, extra = {}) => (
    <label className={`bd-hd-f${calc.errs[k] ? ' has-error' : ''}`}>
      <span>{label}</span>
      <input type="number" step="0.1" inputMode="decimal" value={form[k]} onChange={set(k)} disabled={!lot} {...extra} />
      {calc.errs[k] && <em>{calc.errs[k]}</em>}
    </label>
  );

  return (
    <Modal
      open={open}
      title={`경도 입력 — ${schemaLabel} (${schema})`}
      onClose={onClose}
      busy={saving}
      width={880}
      footer={(
        <>
          <button type="button" className="ui-btn bd-hd-sync" onClick={syncNow} disabled={syncing || !data?.facCode}
                  title={`bot_prc_spc · ${data?.facCode ?? ''} · ${schema} 최신순 동기화`}>
            <IconRefresh size={14} />{syncing ? '동기화 중…' : '지금 동기화'}
          </button>
          <button type="button" className="ui-btn" onClick={onClose} disabled={saving}>닫기</button>
          <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={!canSave}>
            <IconDeviceFloppy size={14} />{saving ? '저장 중…' : '저장'}
          </button>
        </>
      )}
    >
      <div className="bd-hd">
        <div className="bd-hd-bar">
          <span className="bd-hd-step">1. LOT 고르기</span>
          <input
            type="search"
            className="bd-search"
            placeholder="LOT · 작업지시 · 제품"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') load(q.trim()); }}
          />
          <button type="button" className="ui-btn ui-btn-sm" onClick={() => load(q.trim())} disabled={loading}>
            <IconSearch size={13} />찾기
          </button>
          <span className="bd-hd-meta">
            {loading ? '불러오는 중…' : `${data?.lots?.length ?? 0}건 · 진행 중 먼저, 최근 시작 순`}
          </span>
        </div>
        <div className="bd-hd-lots">
          <table className="bd-hd-table">
            <colgroup>
              <col style={{ width: 96 }} /><col style={{ width: 104 }} /><col /><col style={{ width: 84 }} />
              <col style={{ width: 84 }} /><col style={{ width: 50 }} />
            </colgroup>
            <thead>
              <tr><th>LOT</th><th>작업지시</th><th>제품</th><th>시작</th><th>종료</th><th>검사</th></tr>
            </thead>
            <tbody>
              {(data?.lots ?? []).map((l) => (
                <tr key={l.woNo} className={lot?.woNo === l.woNo ? 'is-sel' : ''} onClick={() => setLot(l)}
                    title={`${l.lotNo} · ${l.woNo}\n${l.prodCd} ${l.prodNm ?? ''}\n시작 ${l.startDt ?? '-'} · ${l.endDt ? `종료 ${l.endDt}` : '진행 중'}${l.lastInspDt ? `\n마지막 검사 ${l.lastInspDt}` : ''}`}>
                  <td className="is-mono">{l.lotNo}</td>
                  <td className="is-mono">{l.woNo}</td>
                  <td>{l.prodCd} <span className="is-sub">{l.prodNm}</span></td>
                  <td>{shortDt(l.startDt)}</td>
                  <td className={l.endDt ? '' : 'is-run'}>{l.endDt ? shortDt(l.endDt) : '진행 중'}</td>
                  <td className="is-r">{l.inspCnt}</td>
                </tr>
              ))}
              {data && !data.lots?.length && (
                <tr><td colSpan={6} className="bd-hd-empty">{q ? '찾는 LOT 이 없습니다.' : '시작한 LOT 이 없습니다.'}</td></tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="bd-hd-spec">
          <span className="bd-hd-step">2. 측정값</span>
          {lot ? (
            <>
              <b className="is-mono">{lot.lotNo}</b>
              <span>{lot.prodCd}{sp?.treatType ? ` · ${sp.treatType}` : ''}</span>
              <span className="bd-hd-sep">|</span>
              <span>표면 {range(sp?.surfMin, sp?.surfMax, 'HRC')}</span>
              <span>심부 {range(sp?.coreMin, sp?.coreMax, 'HRC')}</span>
              <span>유효경화깊이 {range(sp?.ecdMin, sp?.ecdMax, 'mm')}</span>
            </>
          ) : <span className="bd-hd-meta">위 목록에서 LOT 을 고르면 제품 경도 기준이 보입니다.</span>}
        </div>

        <div className="bd-hd-grid">
          <label className="bd-hd-f">
            <span>검사 종류 *</span>
            <select value={form.inspType} onChange={set('inspType')} disabled={!lot}>
              {(data?.inspTypes ?? []).map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </label>
          <label className={`bd-hd-f${calc.errs.inspDt ? ' has-error' : ''}`}>
            <span>측정 시각 *</span>
            <input type="datetime-local" value={form.inspDt} onChange={set('inspDt')} disabled={!lot} max={nowLocal()} />
            {calc.errs.inspDt && <em>{calc.errs.inspDt}</em>}
          </label>
          <label className="bd-hd-f">
            <span>검사자</span>
            <select value={form.inspectorId} onChange={set('inspectorId')} disabled={!lot}>
              <option value="">(비움)</option>
              {(data?.users ?? []).map((u) => (
                <option key={u.userId} value={u.userId}>{u.userNm} ({u.userId}{u.deptNm ? ` · ${u.deptNm}` : ''})</option>
              ))}
            </select>
          </label>
          <label className="bd-hd-f">
            <span>검사번호</span>
            <input type="text" value={data?.nextInspNo ? `${data.nextInspNo} (저장 때 확정)` : ''} disabled />
          </label>

          {field('surf1', '표면경도 1 (HRC) *', { min: HRC[0], max: HRC[1] })}
          {field('surf2', '표면경도 2 (HRC)', { min: HRC[0], max: HRC[1] })}
          {field('surf3', '표면경도 3 (HRC)', { min: HRC[0], max: HRC[1] })}
          <label className="bd-hd-f">
            <span>표면 평균 (자동)</span>
            <input type="text" value={calc.avg == null ? '' : calc.avg.toFixed(1)} disabled />
          </label>

          {field('core', '심부경도 (HRC)', { min: HRC[0], max: HRC[1] })}
          {field('ecd', '유효경화깊이 (mm)', { step: '0.01', min: 0, max: ECD[1] })}
          <div className="bd-hd-f bd-hd-judge">
            <span>판정 (자동)</span>
            <div className="bd-hd-judge-v">
              {calc.judge ? <b>{calc.judge}</b> : <span className="bd-hd-meta">-</span>}
              {calc.why.length > 0 && <span className="bd-hd-why" title={calc.why.join('\n')}>{calc.why.join(' · ')}</span>}
            </div>
          </div>

          <label className="bd-hd-f bd-hd-wide">
            <span>메모 / NG 사유</span>
            <input type="text" maxLength={100} value={form.memo} onChange={set('memo')} disabled={!lot}
                   placeholder={calc.judge === 'NG' ? `비우면: ${calc.why.join('; ')}` : '선택 (100자 이내)'} />
          </label>
        </div>

        <div className="bd-hd-note">
          표면경도는 1~3점을 넣습니다. 비운 점은 넣은 점들의 평균으로 저장됩니다. 검사번호·설비·제품 코드는 고른 LOT 에서 채웁니다.
          <br />
          저장한 경도값은 다음 동기화(매시 05분) 때 챗봇에 반영되어 경도 알림에 쓰입니다. 바로 반영하려면 [지금 동기화]를 누르세요.
          {last && (
            <div className="bd-hd-last">
              마지막 저장: <b className="is-mono">{last.inspNo}</b> · {last.lotNo} · {last.inspDt} · 평균 {last.surfAvg} HRC · {last.judge}
              {last.ngReason ? ` · ${last.ngReason}` : ''}
            </div>
          )}
        </div>
      </div>
    </Modal>
  );
}
