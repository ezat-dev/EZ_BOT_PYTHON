import { useCallback, useEffect, useMemo, useState } from 'react';
import { IconRefresh } from '@tabler/icons-react';
import plcApi from '../../api/bot/plcApi';
import { getErrorMessage } from '../../api/bot/botApi';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import FacilitySelect, { useFacilities } from '../../components/bot/FacilitySelect';
import './PlcBannerPage.css';

/**
 * PLC관리 › 알림 설정 (/bot/adm/plc/banner) — 테스트·이력 화면 (2026-12-03 설정 탭 뺌)
 * 챗봇 위젯 알림 목록에 올라가는 알림을 보고 테스트한다. (2026-12-07 구분 5개)
 *   설비알람  EQUIP     PLC "ON이면 이상" 신호가 켜지면 — 우선순위(긴급/일반)·몇 번째부터 알릴지는 '알람 관리'에서
 *   경도      HARDNESS  경도가 기준 밖(가) / 한쪽으로 쏠림(나) — 설정은 DB(bot_adm_banner_setting)에 저장된 그대로
 *   온도 TEMP · CP · 속도 SPEED  생산 중인 작업의 현재값이 패턴의 절대 하한~상한 밖 / 추세로 곧 벗어남
 *             — 범위는 기준데이터관리(MES)에서 입력 → 동기화, '패턴 관리 › 기준 범위'에서 확인
 *   (예전 STANDARD 기준정보알람은 이력에만 '기준정보'로 남는다)
 * 발생 → 조건이 풀리면 자동 '완료', 작업자가 '조치완료' 하면 목록에서 빠진다. 이력에서는 모두 본다.
 * 판정은 백엔드 배경 루프(Python).
 */
const CATS = [
  { kind: 'EQUIP', name: '설비알람' },
  { kind: 'HARDNESS', name: '경도' },
  { kind: 'TEMP', name: '온도' },
  { kind: 'CP', name: 'CP' },
  { kind: 'SPEED', name: '속도' },
];
const LEGACY_CATS = [{ kind: 'STANDARD', name: '기준정보' }];   // 예전 이력 조회용 (새로 만들지 않음)
const CAT_NAME = Object.fromEntries([...CATS, ...LEGACY_CATS].map((c) => [c.kind, c.name]));
const TABS = [['hist', '이력'], ['open', '발생 중·테스트']];   // 2026-12-03: 이력이 첫 탭

const pad = (n) => String(n).padStart(2, '0');
const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
/** '2026-12-02T17:43:36' → '12-02 17:43' */
const fmtTime = (s) => (s ? String(s).replace('T', ' ').slice(5, 16) : '');
const elapsed = (s, now) => {
  if (!s) return '';
  const m = Math.max(0, Math.floor((now - new Date(s).getTime()) / 60000));
  if (m < 60) return `${m}분`;
  if (m < 1440) return `${Math.floor(m / 60)}시간 ${m % 60}분`;
  return `${Math.floor(m / 1440)}일 ${Math.floor((m % 1440) / 60)}시간`;
};
const itemText = (n) => `${n.test ? '[테스트] ' : ''}${n.item || ''}`;
/** 구분 칸 — 설비알람은 우선순위도 ('설비알람 · 긴급') */
const catText = (n) => {
  const c = n.categoryLabel || CAT_NAME[n.category] || n.category;
  return n.priorityLabel ? `${c} · ${n.priorityLabel}` : c;
};

export default function PlcBannerPage() {
  const [tab, setTab] = useState('hist');
  return (
    <Page>
      <PageHeader
        desc={(
          <>
            챗봇 위젯 알림(<b>설비알람 · 경도 · 온도 · CP · 속도</b>)을 테스트하고 이력을 봅니다.
            설비알람 우선순위·횟수는 <b>알람 관리</b>에서 정하고, 온도·CP·속도 범위(하한·상한)는 기준데이터관리(MES)에서 입력 → 동기화합니다(<b>패턴 관리</b>에서 확인).
            알림은 조건이 풀리면 자동으로 <b>완료</b>되고, 작업자가 <b>조치완료</b> 하면 목록에서 빠집니다.
          </>
        )}
      />
      <div className="nt-root">
      <div className="nt-tabs" role="tablist">
        {TABS.map(([k, label]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k}
            className={`nt-tab${tab === k ? ' is-on' : ''}`} onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>
      {tab === 'open' && <OpenTab />}
      {tab === 'hist' && <HistoryTab />}
      </div>
    </Page>
  );
}

/* ───────────────────────── 발생 중·테스트 ───────────────────────── */
const TEST_INIT = { category: 'EQUIP', level: 'fault', item: '', content: '', minutes: 10, plcCode: '', device: '' };
const TEST_PH = {
  EQUIP: ['예: M120(2존 히터 과열)', '예: 방금 켜짐'],
  HARDNESS: ['예: LOT 2612-001 경도', '예: 기준 : 58~62 / 현재 : 63.2 (기준 초과 1.2)'],
  TEMP: ['예: 소입1존', '예: 기준 : 835~855℃ / 현재 : 860℃ (기준 초과 5℃)'],
  CP: ['예: CP', '예: 기준 : 0.35~0.45%C / 현재 : 0.5%C (기준 초과 0.05%C)'],
  SPEED: ['예: 벨트속도', '예: 기준 : 128.25~141.75Hz / 현재 : 120Hz (기준 미달 8.25Hz)'],
};

function OpenTab() {
  const toast = useToast();
  const [facCode, setFacCode] = useState('');
  const [reloadKey, setReloadKey] = useState(0);
  const [test, setTest] = useState(TEST_INIT);
  const [sending, setSending] = useState(false);

  const setT = (patch) => setTest((t) => ({ ...t, ...patch }));

  // 2026-12-03: 설비알람 테스트 — PLC·주소를 고르고, 항목은 그 주소의 코멘트를 따른다 (알람 관리의 알람 목록 사용)
  const [alarmTags, setAlarmTags] = useState([]);
  useEffect(() => {
    setAlarmTags([]);
    setT({ plcCode: '', device: '' });
    if (!facCode) return;
    plcApi.alarmPolicy(facCode)
      .then((d) => setAlarmTags(d?.items ?? []))
      .catch(() => setAlarmTags([]));
  }, [facCode]); // eslint-disable-line react-hooks/exhaustive-deps
  const plcOptions = [...new Map(alarmTags.map((t) => [t.plcCode, t.plcName || t.plcCode])).entries()];
  const devOptions = alarmTags.filter((t) => !test.plcCode || t.plcCode === test.plcCode);
  const pickDevice = (device) => {
    const tag = alarmTags.find((t) => t.device === device && (!test.plcCode || t.plcCode === test.plcCode));
    if (!tag) { setT({ device: '' }); return; }
    setT({ device, plcCode: tag.plcCode, item: tag.name ? `${device}(${tag.name})` : device });
  };
  const send = async () => {
    if (!facCode) { toast.info('설비를 먼저 골라 주세요.'); return; }
    if (!test.item.trim()) { toast.info('항목을 넣어 주세요.'); return; }
    const minutes = Number(test.minutes);
    if (!Number.isFinite(minutes) || minutes < 1) { toast.info('보여 줄 시간은 1분 이상이어야 합니다.'); return; }
    setSending(true);
    try {
      const body = { facCode, category: test.category, level: test.level, item: test.item.trim(), content: test.content.trim(), minutes };
      if (test.category === 'EQUIP') {
        if (test.plcCode) body.plcCode = test.plcCode;
        if (test.device) body.device = test.device;
      }
      await plcApi.noticeTest(body);
      toast.success(`테스트 알림을 보냈습니다. ${minutes}분 동안 위젯 목록에 보입니다.`);
      setReloadKey((k) => k + 1);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSending(false);
    }
  };

  const ph = TEST_PH[test.category];
  return (
    <div className="ui-split">
      <div className="ui-side nt-side-wide">
        <div className="ui-side-h">테스트 알림 보내기</div>
        <div className="ui-side-top">
          <div className="ui-side-line"><FacilitySelect value={facCode} onChange={setFacCode} emptyLabel="설비 선택" /></div>
        </div>
        <div className="ui-side-scroll">
          <div className="nt-tform">
            <label>구분
              <select value={test.category} onChange={(e) => setT({ category: e.target.value })}>
                {CATS.map((c) => <option key={c.kind} value={c.kind}>{c.name}</option>)}
              </select>
            </label>
            <label>단계
              <select value={test.level} onChange={(e) => setT({ level: e.target.value })}>
                <option value="fault">발생</option><option value="warning">예상</option>
              </select>
            </label>
            {test.category === 'EQUIP' && (
              <div className="nt-tform-2">
                <label>PLC
                  <select value={test.plcCode} onChange={(e) => setT({ plcCode: e.target.value, device: '' })} disabled={!plcOptions.length}>
                    <option value="">{plcOptions.length ? '전체' : '알람 없음'}</option>
                    {plcOptions.map(([code, name]) => <option key={code} value={code}>{name} ({code})</option>)}
                  </select>
                </label>
                <label>주소
                  <select value={test.device} onChange={(e) => pickDevice(e.target.value)} disabled={!devOptions.length}>
                    <option value="">선택</option>
                    {devOptions.map((t) => (
                      <option key={`${t.plcCode}:${t.device}`} value={t.device}>{t.device}{t.name ? ` — ${t.name}` : ''}</option>
                    ))}
                  </select>
                </label>
              </div>
            )}
            <label>항목
              <input type="text" maxLength={200} value={test.item}
                placeholder={test.category === 'EQUIP' ? '주소를 고르면 코멘트로 채워집니다' : ph[0]}
                onChange={(e) => setT({ item: e.target.value })} />
            </label>
            <label>내용
              <input type="text" maxLength={500} value={test.content} placeholder={ph[1]} onChange={(e) => setT({ content: e.target.value })} />
            </label>
            <label>보여 줄 시간(분)
              <input type="number" min={1} max={120} value={test.minutes} onChange={(e) => setT({ minutes: e.target.value })} />
            </label>
            <button type="button" className="ui-btn ui-btn-primary" onClick={send} disabled={!facCode || sending}>
              {sending ? '보내는 중…' : '테스트 알림 보내기'}
            </button>
          </div>
        </div>
        <div className="ui-side-foot">테스트는 정한 시간 동안 위젯 목록에 보이고 자동으로 완료됩니다(이력에는 테스트로 남음).</div>
      </div>

      <OpenNoticeList facCode={facCode} reloadKey={reloadKey} />
    </div>
  );
}


/**
 * 발생 중인 알림 (설비 하나) — 위젯 목록과 같은 알림, 마지막 판정 시각, [지금 판정]·[새로고침].
 * 알람 관리(통합 화면)의 알람이력 › 발생 중 · 기타설정 › 판정 상태에서도 쓴다 (2026-12-07).
 * reloadKey 가 바뀌면 다시 읽는다. autoRefreshMs 를 주면 그 간격으로 다시 읽는다.
 */
export function OpenNoticeList({ facCode, reloadKey = 0, autoRefreshMs = 0, title = '발생 중인 알림' }) {
  const toast = useToast();
  const facilities = useFacilities();
  const facName = useMemo(() => Object.fromEntries(facilities.map((f) => [f.fac_code, f.fac_name])), [facilities]);
  const [rows, setRows] = useState(null);
  const [loading, setLoading] = useState(false);
  const [now, setNow] = useState(Date.now());
  const [status, setStatus] = useState(null);
  const [running, setRunning] = useState(false);

  const load = useCallback(async (code, quiet) => {
    if (!code) { setRows(null); return; }
    setLoading(true);
    try {
      const r = await plcApi.noticeList({ facCode: code, openOnly: true });
      setRows(r.items || []);
      setNow(Date.now());
    } catch (e) {
      setRows([]);
      if (!quiet) toast.error(getErrorMessage(e));
    } finally {
      setLoading(false);
    }
  }, [toast]);
  useEffect(() => { load(facCode); }, [facCode, reloadKey, load]);
  const loadStatus = useCallback(async () => {
    try {
      const r = await plcApi.noticeItems();
      setStatus(r.status || null);
    } catch {
      setStatus(null);
    }
  }, []);
  useEffect(() => { loadStatus(); }, [loadStatus, reloadKey]);
  useEffect(() => {
    if (!autoRefreshMs) return undefined;
    const t = setInterval(() => { if (!document.hidden) { load(facCode, true); loadStatus(); } }, autoRefreshMs);
    return () => clearInterval(t);
  }, [autoRefreshMs, facCode, load, loadStatus]);
  const runNow = async () => {
    setRunning(true);
    try {
      await plcApi.noticeRun(facCode || undefined);
      toast.success(facCode ? '이 설비를 지금 판정했습니다.' : '전체 설비를 지금 판정했습니다.');
      await Promise.all([load(facCode), loadStatus()]);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setRunning(false);
    }
  };
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 30000); return () => clearInterval(t); }, []);

  return (
      <div className="ui-main card">
        <div className="ui-main-h">
          {title}
          {facCode && <span className="nt-sub">{facCode} {facName[facCode] || ''}</span>}
          <span className="ui-main-h-right">
            {rows && <span className="nt-sub">{rows.length}건</span>}
            <span className="nt-sub" title={status?.lastError ? `마지막 오류: ${status.lastError}` : ''}>
              마지막 판정 {status?.lastRun ? fmtTime(status.lastRun) : '-'}{status?.lastError ? ' · 오류 있음' : ''}
            </span>
            <button type="button" className="ui-btn ui-btn-sm" onClick={runNow} disabled={running}>
              {running ? '판정 중…' : '지금 판정'}
            </button>
            <button type="button" className="ui-btn ui-btn-sm" onClick={() => load(facCode)} disabled={!facCode || loading}>
              <IconRefresh size={14} />{loading ? '확인 중…' : '새로고침'}
            </button>
          </span>
        </div>
        <div className="nt-grid">
          <table className="nt-table nt-list">
            <colgroup>
              <col style={{ width: 118 }} /><col style={{ width: '28%' }} /><col />
              <col style={{ width: 96 }} /><col style={{ width: 90 }} /><col style={{ width: 60 }} />
            </colgroup>
            <thead><tr><th>구분</th><th>항목</th><th>내용</th><th>발생 시각</th><th>경과</th><th className="nt-c">상태</th></tr></thead>
            <tbody>
              {!facCode && <tr><td colSpan={6} className="nt-empty">왼쪽에서 설비를 고르면 그 설비의 위젯 목록과 같은 알림을 보여 줍니다.</td></tr>}
              {facCode && rows && rows.length === 0 && <tr><td colSpan={6} className="nt-empty">지금 발생 중인 알림이 없습니다.</td></tr>}
              {(rows || []).map((n) => (
                <tr key={n.id} className={n.level === 'fault' ? 'is-alarm' : ''}>
                  <td className="nt-ell" title={catText(n)}>{catText(n)}</td>
                  <td className="nt-ell" title={itemText(n)}>{itemText(n)}</td>
                  <td className="nt-ell nt-pre" title={n.content || ''}>{n.content}</td>
                  <td>{fmtTime(n.occurredAt)}</td>
                  <td>{elapsed(n.occurredAt, now)}</td>
                  <td className="nt-c">{n.levelLabel || n.statusLabel}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
  );
}

/* ───────────────────────── 이력 ───────────────────────── */
export function HistoryTab() {
  const toast = useToast();
  const [f, setF] = useState(() => {
    const to = new Date();
    const from = new Date(); from.setDate(from.getDate() - 6);
    return { facCode: '', dateFrom: ymd(from), dateTo: ymd(to), category: '', status: '' };
  });
  const [rows, setRows] = useState(null);
  const [loading, setLoading] = useState(false);
  const setFv = (patch) => setF((x) => ({ ...x, ...patch }));

  const search = async () => {
    setLoading(true);
    try {
      const r = await plcApi.noticeList(f);
      setRows(r.items || []);
    } catch (e) {
      setRows([]);
      toast.error(getErrorMessage(e));
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => { search(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="nt-hist">
      <div className="ui-filter-bar nt-filter">
        <div className="ui-filter-item"><label>설비</label><FacilitySelect value={f.facCode} onChange={(v) => setFv({ facCode: v })} emptyLabel="전체" /></div>
        <div className="ui-filter-item"><label>기간</label>
          <input type="date" value={f.dateFrom} onChange={(e) => setFv({ dateFrom: e.target.value })} />~
          <input type="date" value={f.dateTo} onChange={(e) => setFv({ dateTo: e.target.value })} />
        </div>
        <div className="ui-filter-item"><label>구분</label>
          <select value={f.category} onChange={(e) => setFv({ category: e.target.value })}>
            <option value="">전체</option>
            {CATS.map((c) => <option key={c.kind} value={c.kind}>{c.name}</option>)}
            {LEGACY_CATS.map((c) => <option key={c.kind} value={c.kind}>{c.name}(예전)</option>)}
          </select>
        </div>
        <div className="ui-filter-item"><label>상태</label>
          <select value={f.status} onChange={(e) => setFv({ status: e.target.value })}>
            <option value="">전체</option><option value="OPEN">발생</option><option value="RESOLVED">완료</option><option value="ACKED">조치완료</option>
          </select>
        </div>
        <div className="ui-filter-right">
          <button type="button" className="ui-btn ui-btn-primary" onClick={search} disabled={loading}>{loading ? '조회 중…' : '조회'}</button>
        </div>
      </div>

      <div className="ui-main card">
        <div className="ui-main-h">
          알림 이력
          <span className="ui-main-h-right">{rows && <span className="nt-sub">총 {rows.length.toLocaleString()}건</span>}</span>
        </div>
        <div className="nt-grid">
          <table className="nt-table nt-list">
            <colgroup>
              <col style={{ width: 118 }} /><col style={{ width: 170 }} /><col style={{ width: "22%" }} /><col />
              <col style={{ width: 92 }} /><col style={{ width: 82 }} /><col style={{ width: 92 }} />
              <col style={{ width: 70 }} /><col style={{ width: '12%' }} />
            </colgroup>
            <thead>
              <tr><th>구분</th><th>설비</th><th>항목</th><th>내용</th><th>발생 시각</th><th className="nt-c">상태</th><th>완료·조치 시각</th><th>조치자</th><th>메모</th></tr>
            </thead>
            <tbody>
              {rows === null && <tr><td colSpan={9} className="nt-empty">불러오는 중…</td></tr>}
              {rows && rows.length === 0 && <tr><td colSpan={9} className="nt-empty">조건에 맞는 알림이 없습니다.</td></tr>}
              {(rows || []).map((n) => {
                const fac = `${n.facCode || ''} ${n.facName || ''}`.trim();
                return (
                  <tr key={n.id} className={n.status === 'OPEN' && n.level === 'fault' ? 'is-alarm' : ''}>
                    <td className="nt-ell" title={catText(n)}>{catText(n)}</td>
                    <td className="nt-ell" title={fac}>{fac}</td>
                    <td className="nt-ell" title={itemText(n)}>{itemText(n)}</td>
                    <td className="nt-ell nt-pre" title={n.content || ''}>{n.content}</td>
                    <td>{fmtTime(n.occurredAt)}</td>
                    <td className="nt-c">{n.statusLabel}{n.level === 'warning' ? '(예상)' : ''}</td>
                    <td>{fmtTime(n.ackedAt || n.resolvedAt)}</td>
                    <td className="nt-ell">{n.ackedBy || ''}</td>
                    <td className="nt-ell" title={n.ackNote || ''}>{n.ackNote || ''}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
