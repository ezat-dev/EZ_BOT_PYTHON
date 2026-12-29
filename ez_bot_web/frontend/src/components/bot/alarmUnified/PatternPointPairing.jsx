import { useCallback, useEffect, useMemo, useState } from 'react';
import { IconRefresh } from '@tabler/icons-react';
import plcAlarmTestApi from '../../../api/bot/plcAlarmTestApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import { useToast } from '../../common/Toast';
import { useConfirm } from '../../common/ConfirmDialog';

/**
 * 알람 관리 › 기타설정 › 범위↔온도 주소 (2026-12-07)
 * 기준 범위 항목(bot_mst_pattern_range)마다 수집기 온도 주소(temp_point.code)를 짝짓는다(point_code).
 * 짝이 있으면 온도·CP·속도 알람이 그 주소의 실시간 현재값(PV)으로 판정한다(없으면 동기화된 bot_prc_temp).
 * [이름으로 자동 채우기]: 미리 보기 → 적용 (기본은 비어 있는 항목만).
 */
const CAT_TEXT = { TEMP: '온도', CP: 'CP', SPEED: '속도' };
const fmtV = (v) => (v == null || !Number.isFinite(Number(v)) ? '' : String(Number(Number(v).toFixed(3))));

export default function PatternPointPairing({ facCode }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [data, setData] = useState(null);
  const [err, setErr] = useState('');
  const [edit, setEdit] = useState({});        // 항목 → 코드('' = 짝 없음)
  const [overwrite, setOverwrite] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!facCode) return;
    try {
      const d = await plcAlarmTestApi.pairing(facCode);
      setData(d);
      setEdit({});
      setErr('');
    } catch (e) {
      setData(null);
      setErr(getErrorMessage(e));
    }
  }, [facCode]);
  useEffect(() => { setData(null); load(); }, [load]);

  const points = useMemo(() => data?.points ?? [], [data]);
  const byCode = useMemo(() => Object.fromEntries(points.map((p) => [String(p.code).toUpperCase(), p])), [points]);
  const items = data?.items ?? [];
  const valueOf = (it) => (it.item in edit ? edit[it.item] : (it.pointCode || ''));
  const dirty = Object.keys(edit).some((k) => (edit[k] || null) !== (items.find((i) => i.item === k)?.pointCode || null));
  const ready = Boolean(data?.columnReady);

  const save = async () => {
    const changed = items.filter((it) => it.item in edit && (edit[it.item] || null) !== (it.pointCode || null))
      .map((it) => ({ item: it.item, pointCode: edit[it.item] || null }));
    if (!changed.length) { toast.info('바뀐 짝이 없습니다.'); return; }
    setBusy(true);
    try {
      const r = await plcAlarmTestApi.pairingSave(facCode, changed);
      toast.success(`저장했습니다. (${r?.updated ?? 0}건)`);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const auto = async () => {
    setBusy(true);
    try {
      const pre = await plcAlarmTestApi.pairingAuto(facCode, false, overwrite);
      const ch = pre?.changes ?? [];
      if (!ch.length) { toast.info(overwrite ? '이름으로 바꿀 짝이 없습니다.' : '비어 있는 항목 중 이름으로 찾은 짝이 없습니다.'); return; }
      const ok = await confirm({
        title: '이름으로 자동 채우기',
        message: `${ch.length}건을 바꿉니다.\n\n${ch.map((c) => `${c.item}: ${c.from || '(없음)'} → ${c.to}  [${c.reason}]`).join('\n')}`,
        confirmText: '적용',
      });
      if (!ok) return;
      const r = await plcAlarmTestApi.pairingAuto(facCode, true, overwrite);
      toast.success(`적용했습니다. (${r?.updated ?? 0}건)`);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="au-strip">
        <span>기준 범위 항목 <b>{items.length}</b> · 짝 <b>{items.filter((i) => i.pointCode).length}</b></span>
        <span className="au-fill" />
        <label className="au-note"><input type="checkbox" checked={overwrite} onChange={(e) => setOverwrite(e.target.checked)} /> 이미 정한 짝도 바꾸기</label>
        <button type="button" className="ui-btn ui-btn-sm" onClick={auto} disabled={!ready || busy}>이름으로 자동 채우기</button>
        <button type="button" className="ui-btn ui-btn-sm" onClick={load}><IconRefresh size={14} />다시 읽기</button>
        {dirty && <span className="au-strong">저장 안 됨</span>}
        <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" onClick={save} disabled={!ready || busy || !dirty}>저장</button>
      </div>
      {(err || (data && !ready) || data?.errors?.length > 0) && (
        <div className="au-msgs">
          {err && <div className="au-msg">{err}</div>}
          {data && !ready && <div className="au-msg">point_code 칸이 없습니다. ez_bot_web/docs/sql/bot_mst_pattern_range_point.sql 을 적용한 뒤 저장할 수 있습니다(아래 후보는 미리 보기).</div>}
          {(data?.errors ?? []).map((m) => <div key={m} className="au-msg">{m}</div>)}
        </div>
      )}
      <div className="au-scroll">
        <table className="au-table">
          <colgroup>
            <col style={{ width: 140 }} /><col style={{ width: 60 }} /><col style={{ width: 110 }} /><col style={{ width: 300 }} />
            <col style={{ width: 170 }} /><col style={{ width: 110 }} /><col />
          </colgroup>
          <thead>
            <tr><th>항목</th><th>구분</th><th>동기화 온도 칸</th><th>짝 온도 주소</th><th>이름으로 찾은 후보</th><th className="is-r">현재값(PV)</th><th>PLC · 주소</th></tr>
          </thead>
          <tbody>
            {items.map((it) => {
              const v = valueOf(it);
              const p = byCode[String(v).toUpperCase()];
              const changed = it.item in edit && (edit[it.item] || null) !== (it.pointCode || null);
              return (
                <tr key={it.item} className={changed ? 'is-sel' : ''}>
                  <td>{it.item}{it.useYn === 'N' && <span className="au-sub"> (판정 안 함)</span>}</td>
                  <td>{CAT_TEXT[it.category] || it.category}</td>
                  <td className="au-mono">{it.tempCol || '-'}</td>
                  <td>
                    <select value={v} disabled={!ready} style={{ width: '100%' }}
                      onChange={(e) => setEdit((m) => ({ ...m, [it.item]: e.target.value }))}>
                      <option value="">짝 없음 (동기화 온도 칸으로 판정)</option>
                      {points.map((pt) => (
                        <option key={pt.code} value={String(pt.code).toUpperCase()}>{pt.code} — {pt.name}{pt.pvAddress ? ` (${pt.pvAddress})` : ' (PV 없음)'}</option>
                      ))}
                      {v && !p && <option value={v}>{v} (수집기에 없음)</option>}
                    </select>
                  </td>
                  <td>{it.suggest ? `${it.suggest} · ${it.reason}` : <span className="au-sub">없음</span>}</td>
                  <td className="is-r">{p?.pv?.value != null ? `${fmtV(p.pv.value)} ${p.unitLabel || ''}` : <span className="au-sub">-</span>}</td>
                  <td className="au-sub">{p ? `${p.plcName || p.equipId} · PV ${p.pvAddress || '-'}${p.svAddress ? ` · SV ${p.svAddress}` : ''} · 배율 ${p.scale ?? 1}` : ''}</td>
                </tr>
              );
            })}
            {data && !items.length && <tr><td colSpan={7} className="au-empty">이 설비의 기준 범위 항목(bot_mst_pattern_range)이 없습니다.</td></tr>}
            {!data && <tr><td colSpan={7} className="au-empty">{err || '불러오는 중…'}</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="ui-side-foot">
        짝을 정하면 온도·CP·속도 알람이 그 온도 주소의 실시간 현재값으로 판정합니다(판정마다 한 점씩 쌓아 값 변화도 봄). 온도 주소 자체(PV·SV 주소·배율)는 '온도 주소 관리'에서 고칩니다.
      </div>
    </>
  );
}
