import { useCallback, useEffect, useMemo, useState } from 'react';
import plcApi from '../../../api/bot/plcApi';
import plcAlarmTestApi from '../../../api/bot/plcAlarmTestApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import { useToast } from '../../common/Toast';
import { useConfirm } from '../../common/ConfirmDialog';

/**
 * 알람 관리 › 알람테스트 › 설비알람 (2026-12-07)
 *  1) 테스트 알림 보내기 — 예전 '알람 이력 › 발생 중·테스트'와 같다. PLC·주소를 고르면 항목이 그 주소의 코멘트를 따른다.
 *  2) 시뮬레이터 신호로 발생 — 시뮬레이터 PLC 면 그 알람 비트를 켠다(ON). 실제 설비알람 판정 경로(1분마다)로 알림이 뜬다.
 *     [끄기] = 비트 OFF, [원래대로] = 시뮬레이터 자동 신호(저절로 켜졌다 꺼짐).
 * onChanged: 알림 목록을 다시 읽게 할 때
 */
const INIT = { level: 'fault', item: '', content: '', minutes: 10, plcCode: '', device: '' };

const ovText = (ov) => {
  if (!ov) return '시뮬레이터 자동 신호';
  if (ov.kind === 'bit') return ov.on ? 'ON 으로 고정' : 'OFF 로 고정';
  return '변경 중';
};

export default function EquipAlarmTest({ facCode, onChanged }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [data, setData] = useState(null);      // alarmPolicy 응답 { items, plcs, errors }
  const [f, setF] = useState(INIT);
  const [sending, setSending] = useState(false);
  const [sw, setSw] = useState(null);
  const [state, setState] = useState(null);    // { simulator, equipId, override }
  const [busy, setBusy] = useState(false);
  const setv = (patch) => setF((x) => ({ ...x, ...patch }));

  useEffect(() => {
    setData(null);
    setF(INIT);
    setState(null);
    if (!facCode) return;
    plcApi.alarmPolicy(facCode).then(setData).catch((e) => setData({ items: [], plcs: [], errors: [getErrorMessage(e)] }));
  }, [facCode]);
  useEffect(() => { plcApi.alarmPlanSwitch().then(setSw).catch(() => setSw(null)); }, []);

  const tags = useMemo(() => data?.items ?? [], [data]);
  const plcOptions = useMemo(() => [...new Map(tags.map((t) => [t.plcCode, t.plcName || t.plcCode])).entries()], [tags]);
  const devOptions = tags.filter((t) => !f.plcCode || t.plcCode === f.plcCode);
  const plcInfo = (data?.plcs ?? []).find((p) => p.plcCode === f.plcCode);

  const loadState = useCallback(async () => {
    if (!facCode || !f.plcCode || !f.device) { setState(null); return; }
    try {
      setState(await plcAlarmTestApi.simAlarmState(facCode, f.plcCode, f.device));
    } catch {
      setState(null);
    }
  }, [facCode, f.plcCode, f.device]);
  useEffect(() => { loadState(); }, [loadState]);

  const pickDevice = (device) => {
    const tag = tags.find((t) => t.device === device && (!f.plcCode || t.plcCode === f.plcCode));
    if (!tag) { setv({ device: '' }); return; }
    setv({ device, plcCode: tag.plcCode, item: tag.name ? `${device}(${tag.name})` : device });
  };

  const send = async () => {
    if (!f.item.trim()) { toast.info('주소를 고르거나 항목을 넣어 주세요.'); return; }
    const minutes = Number(f.minutes);
    if (!Number.isFinite(minutes) || minutes < 1 || minutes > 120) { toast.info('보여 줄 시간은 1~120분입니다.'); return; }
    setSending(true);
    try {
      const body = { facCode, category: 'EQUIP', level: f.level, item: f.item.trim(), content: f.content.trim(), minutes };
      if (f.plcCode) body.plcCode = f.plcCode;
      if (f.device) body.device = f.device;
      await plcApi.noticeTest(body);
      toast.success(`테스트 알림을 보냈습니다. ${minutes}분 동안 위젯 목록에 보입니다.`);
      onChanged?.();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSending(false);
    }
  };

  const sim = async (mode) => {
    if (mode === 'on') {
      const ok = await confirm({
        title: '시뮬레이터 신호로 발생',
        message: `${f.plcCode} ${f.device} 알람 비트를 시뮬레이터에서 켭니다(ON).\n`
          + '실제 설비알람처럼 1분 안에 판정되어 알림이 뜹니다. 테스트가 끝나면 [끄기] 또는 [원래대로]를 눌러 주세요.\n'
          + '실제 PLC 에는 아무것도 쓰지 않습니다.',
        confirmText: '켜기',
      });
      if (!ok) return;
    }
    setBusy(true);
    try {
      await plcAlarmTestApi.simAlarm({ facCode, plcCode: f.plcCode, device: f.device, mode });
      toast.success(mode === 'on' ? '켰습니다. 수집기 반영까지 1~2초, 판정은 1분 안에(또는 [지금 판정]).'
        : mode === 'off' ? '껐습니다(OFF 로 고정).' : '원래대로 돌렸습니다(시뮬레이터 자동 신호).');
      await loadState();
      onChanged?.();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const judgeNow = async () => {
    setBusy(true);
    try {
      await plcApi.noticeRun(facCode);
      toast.success('이 설비를 지금 판정했습니다.');
      onChanged?.();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const picked = Boolean(f.plcCode && f.device);
  const isSim = Boolean(state?.simulator ?? plcInfo?.simulator);

  return (
    <div className="au-panel-body">
      {(data?.errors ?? []).map((m) => <div key={m} className="au-msg">{m}</div>)}
      <div className="au-sec">알람 고르기 <span className="au-sub">수집기 알람(ALARM) 태그 · 항목은 주소의 코멘트</span></div>
      <div className="au-form">
        <label>PLC
          <select value={f.plcCode} onChange={(e) => setv({ plcCode: e.target.value, device: '' })} disabled={!plcOptions.length}>
            <option value="">{plcOptions.length ? '전체' : (data ? '알람 없음' : '불러오는 중…')}</option>
            {plcOptions.map(([code, name]) => <option key={code} value={code}>{name} ({code})</option>)}
          </select>
        </label>
        <label className="is-wide">주소
          <select value={f.device} onChange={(e) => pickDevice(e.target.value)} disabled={!devOptions.length}>
            <option value="">선택</option>
            {devOptions.map((t) => (
              <option key={`${t.plcCode}:${t.device}`} value={t.device}>{t.device}{t.name ? ` — ${t.name}` : ''}</option>
            ))}
          </select>
        </label>
        <label>항목
          <input type="text" maxLength={200} value={f.item} placeholder="주소를 고르면 코멘트로 채워집니다" onChange={(e) => setv({ item: e.target.value })} />
        </label>
      </div>

      <div className="au-sec">테스트 알림 보내기 <span className="au-sub">정한 시간 동안 위젯 목록에 보이고 자동으로 완료(이력에는 테스트로 남음)</span></div>
      <div className="au-form">
        <label>단계
          <select value={f.level} onChange={(e) => setv({ level: e.target.value })}>
            <option value="fault">발생</option><option value="warning">예상</option>
          </select>
        </label>
        <label className="is-wide">내용
          <input type="text" maxLength={500} value={f.content} placeholder="예: 방금 켜짐" onChange={(e) => setv({ content: e.target.value })} />
        </label>
        <label>보여 줄 시간(분)
          <input type="number" min={1} max={120} value={f.minutes} onChange={(e) => setv({ minutes: e.target.value })} />
        </label>
      </div>
      <div className="au-actions">
        <button type="button" className="ui-btn ui-btn-primary" onClick={send} disabled={sending || !f.item.trim()}>
          {sending ? '보내는 중…' : '테스트 알림 보내기'}
        </button>
      </div>

      <div className="au-sec">시뮬레이터 신호로 발생 <span className="au-sub">알람 비트를 켜서 실제 설비알람 판정 경로로 발생</span></div>
      <div className="au-box">
        {!picked && <div className="au-note">위에서 PLC 와 주소를 고르세요.</div>}
        {picked && (
          <>
            <div className="au-note">
              {f.plcCode} <b className="au-mono">{f.device}</b> · {isSim ? `시뮬레이터 PLC (수집기 PLC ${state?.equipId ?? plcInfo?.equipId ?? '-'})` : '시뮬레이터 PLC 가 아님 — 신호를 바꿀 수 없습니다'}
              {isSim && <> · 지금: <b>{ovText(state?.override)}</b></>}
            </div>
            {sw?.enabled && (
              <div className="au-msg">
                '달력대로 알람 발생시키기'가 사용 중입니다. 계획에 없는 알람 비트는 1분 안에 다시 꺼질 수 있습니다(기타설정 › 발생 달력에서 중지).
              </div>
            )}
            <div className="au-actions">
              <button type="button" className="ui-btn ui-btn-primary" onClick={() => sim('on')} disabled={!isSim || busy}>켜기 (ON)</button>
              <button type="button" className="ui-btn" onClick={() => sim('off')} disabled={!isSim || busy}>끄기</button>
              <button type="button" className="ui-btn" onClick={() => sim('release')} disabled={!isSim || busy}>원래대로</button>
              <span className="au-fill" />
              <button type="button" className="ui-btn" onClick={judgeNow} disabled={busy}>지금 판정</button>
            </div>
            <div className="au-note">
              켜면 1~2초 뒤 수집기 값이 1 이 되고, 다음 판정(1분마다 · [지금 판정])에서 설비알람이 발생합니다.
              우선순위가 일반이면 '알람설정'의 알림 횟수만큼 발생해야 알립니다. 포털 가운데 알람 창은 1분마다 확인합니다.
            </div>
          </>
        )}
      </div>
    </div>
  );
}
