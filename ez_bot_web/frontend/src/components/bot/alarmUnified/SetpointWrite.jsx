import { useState } from 'react';
import plcTempPointApi from '../../../api/bot/plcTempPointApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import Modal, { FormField } from '../../common/Modal';
import { useToast } from '../../common/Toast';
import { useConfirm } from '../../common/ConfirmDialog';
import { useBotAuth } from '../../../context/BotAuthContext';

/**
 * 설비 파라미터 설정값(SV) 쓰기 (2026-12-07) — 기타설정 › 설비 파라미터 표와 알람테스트 › 패턴알람 표에서 같이 쓴다.
 *   흐름: 값 입력 → 검사(dryRun) → 확인 창 "소입1존 현재 845 → 850 ℃ (PLC 3 R1171, 원시값 850) 바꿀까요?" → 실제 쓰기
 *         → 결과(OK / MISMATCH / FAIL)와 다시 읽은 값(readBack)을 알림으로.
 *   잠금: 메인관리자만(자바), 시뮬레이터 PLC 만(챗봇 서버 — .env BIGDATA_SV_WRITE_REAL 꺼짐), 값은 svMin~svMax 안(수집기).
 *   주소·배율은 화면에 적지 않고 수집기 응답(address · raw)을 그대로 보여 준다.
 *
 * 사용: const sv = useSetpointWrite({ onDone: () => load(true) });
 *       <button disabled={!!sv.why(p)} title={sv.why(p)} onClick={() => sv.start(p)}>설정값 변경</button>  … {sv.dialog}
 *   p: { pointId, code, name, unitLabel, svAddress, svMin, svMax, sv: { value } }
 */
const RESULT_TEXT = { OK: '정상', MISMATCH: '다시 읽은 값이 다름', FAIL: '실패' };

export const fmtSv = (v) => {
  if (v == null || v === '') return '-';
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v);
  return String(Number(n.toFixed(4)));
};

export function useSetpointWrite({ onDone } = {}) {
  const toast = useToast();
  const confirm = useConfirm();
  const { me } = useBotAuth();
  const isMain = Boolean(me?.isMainAdmin);
  const [target, setTarget] = useState(null);   // { p, value, error }
  const [busy, setBusy] = useState(false);

  /** 버튼을 못 누르는 이유 (없으면 '') */
  const why = (p) => {
    if (!isMain) return '설정값 쓰기는 메인관리자만 할 수 있습니다';
    if (!p?.pointId) return '짝지은 파라미터가 없습니다';
    if (!p.svAddress) return '설정값 주소(SV)가 없습니다';
    if (p.svMin == null || p.svMax == null) return '설정값 허용 범위(svMin~svMax)가 비어 있어 쓸 수 없습니다';
    if (p.enabled === false) return '사용 안 함 상태인 파라미터입니다';
    return '';
  };

  const start = (p) => {
    if (why(p)) return;
    setTarget({ p, value: p.sv?.value != null ? fmtSv(p.sv.value) : '', error: '' });
  };

  const submit = async () => {
    if (!target) return;
    const { p } = target;
    const v = Number(target.value);
    if (target.value === '' || !Number.isFinite(v)) { setTarget((t) => ({ ...t, error: '숫자를 넣으세요.' })); return; }
    if (v < p.svMin || v > p.svMax) {
      setTarget((t) => ({ ...t, error: `허용 범위 ${fmtSv(p.svMin)} ~ ${fmtSv(p.svMax)} ${p.unitLabel ?? ''} 안의 값만 쓸 수 있습니다.` }));
      return;
    }
    setBusy(true);
    let plan;
    try {
      plan = await plcTempPointApi.writeSv(p.pointId, v, true);
    } catch (e) {
      setTarget((t) => ({ ...t, error: getErrorMessage(e) }));
      setBusy(false);
      return;
    }
    if (plan?.writeAllowed === false) {
      setTarget((t) => ({ ...t, error: plan.blockReason || '실제 PLC 쓰기는 아직 막혀 있습니다 — 시뮬레이터 PLC만' }));
      setBusy(false);
      return;
    }
    setBusy(false);
    setTarget(null);                                  // 확인 창이 입력 창 뒤에 깔리지 않게 먼저 닫는다
    const unit = plan.unitLabel ?? p.unitLabel ?? '';
    const label = plan.name || p.name || p.code;
    const ok = await confirm({
      title: '설정값 변경',
      message: `${label} 현재 ${fmtSv(plan.before)} → ${fmtSv(plan.value)} ${unit} (PLC ${plan.equipId ?? p.equipId} ${plan.address}, 원시값 ${fmtSv(plan.raw)}) 바꿀까요?`
        + (plan.simulated === true ? '\n시뮬레이터 PLC 에 씁니다.' : '\n⚠ 실제 PLC 에 씁니다.'),
      confirmText: '바꾸기',
      danger: plan.simulated !== true,
    });
    if (!ok) return;
    setBusy(true);
    try {
      const r = await plcTempPointApi.writeSv(p.pointId, v, false);
      const res = String(r?.result || (r?.ok ? 'OK' : 'FAIL')).toUpperCase();
      const back = r?.readBack != null ? ` · 다시 읽은 값 ${fmtSv(r.readBack)} ${unit}` : '';
      const text = `${label} ${fmtSv(r?.before ?? plan.before)} → ${fmtSv(r?.value ?? v)} ${unit} — ${res} ${RESULT_TEXT[res] ?? ''}${back}`;
      if (res === 'OK') toast.success(`${text}\n${r?.note || '현재값 조회에는 1~2초 뒤 반영됩니다.'}`);
      else toast.error(`${text}${r?.message ? `\n${r.message}` : ''}`);
      onDone?.(r);
    } catch (e) {
      toast.error(getErrorMessage(e));
      onDone?.(null);
    } finally {
      setBusy(false);
    }
  };

  const p = target?.p;
  const dialog = (
    <Modal
      open={Boolean(target)}
      title={p ? `설정값 변경 — ${p.code} ${p.name}` : ''}
      onClose={() => setTarget(null)}
      busy={busy}
      width={420}
      footer={(
        <>
          <button type="button" className="ui-btn" onClick={() => setTarget(null)} disabled={busy}>닫기</button>
          <button type="button" className="ui-btn ui-btn-primary" onClick={submit} disabled={busy}>{busy ? '검사 중…' : '검사 후 바꾸기'}</button>
        </>
      )}
    >
      {p && (
        <div className="tp-form">
          <div className="tp-form-note">
            지금 설정값 <b>{fmtSv(p.sv?.value)} {p.unitLabel ?? ''}</b> · 설정값 주소 {p.svAddress}
            <br />허용 범위 {fmtSv(p.svMin)} ~ {fmtSv(p.svMax)} {p.unitLabel ?? ''} · 먼저 검사한 뒤 확인 창에서 한 번 더 묻습니다.
          </div>
          <FormField label={`새 설정값 (${p.unitLabel || '단위 없음'})`} error={target.error}>
            <input
              type="number" step="any" value={target.value} autoFocus
              min={p.svMin} max={p.svMax}
              onChange={(e) => setTarget((t) => ({ ...t, value: e.target.value, error: '' }))}
              onKeyDown={(e) => { if (e.key === 'Enter' && !busy) submit(); }}
            />
          </FormField>
        </div>
      )}
    </Modal>
  );

  return { start, why, dialog, busy, isMain };
}
