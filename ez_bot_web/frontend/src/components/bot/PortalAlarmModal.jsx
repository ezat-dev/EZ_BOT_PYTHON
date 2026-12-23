import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import plcApi from '../../api/bot/plcApi';
import { useFacilities } from './FacilitySelect';
import useDragMove from '../../hooks/useDragMove';
import './PortalAlarmModal.css';

/**
 * 관리 포털 정중앙 알람 창 (2026-12-07 사용자 요청 — 위젯(프롬프트)과 같은 창을 관리 화면에도)
 * - 이 계정이 볼 수 있는 설비(사용 중) 전체의 '발생 중' 알림을 60초마다 확인한다(알람 이력 화면과 같은 API).
 * - 처음 본 알림만 띄운다. 본 알림 id 는 계정별로 브라우저에 기억한다(최근 1000개).
 *   2026-12-08: 같은 줄이 예상 → 발생으로 바뀌면 다시 띄운다 — 본 표시 "id"(예상까지) / "id:F"(발생까지).
 *   발생을 본 뒤 예상으로 내려가는 것은 다시 띄우지 않는다. 예전에 저장된 숫자 id 는 "예상까지 봄".
 *   처음 들어왔을 때는 이미 있던 알림은 본 것으로 치고, 10분 안에 생긴 '발생' 알림만 띄운다.
 * - 구분 순서: 설비알람 · 경도 · 온도 · CP · 속도 (예전 기준정보는 맨 뒤)
 * - 알람 이력 화면 권한이 없으면 조용히 아무것도 하지 않는다.
 */
const CAT_ORDER = ['EQUIP', 'HARDNESS', 'TEMP', 'CP', 'SPEED', 'STANDARD'];
const CAT_LABEL = { EQUIP: '설비알람', HARDNESS: '경도', TEMP: '온도', CP: 'CP', SPEED: '속도', STANDARD: '기준정보' };
const POLL_MS = 60000;
const FAST_POLL_MS = 10000;   // 패턴알람 [테스트] 시연 중(서버 fastPoll)엔 10초마다 (2026-12-08)
const FRESH_MS = 10 * 60 * 1000;
const MAX_SEEN = 1000;

const seenKey = (loginId) => `bot_seen_notices:${loginId || 'guest'}`;
function readSeen(loginId) {
  try { return new Set(JSON.parse(localStorage.getItem(seenKey(loginId)) || '[]')); } catch { return new Set(); }
}
function writeSeen(loginId, set) {
  try { localStorage.setItem(seenKey(loginId), JSON.stringify([...set].slice(-MAX_SEEN))); } catch { /* 저장 못 해도 이번 화면은 동작 */ }
}
const tokenOf = (n) => (n.level === 'fault' ? `${n.id}:F` : n.id);
const isSeen = (seen, n) => seen.has(`${n.id}:F`) || (n.level !== 'fault' && (seen.has(n.id) || seen.has(String(n.id))));
const hhmm = (iso) => (iso ? String(iso).replace('T', ' ').slice(11, 16) : '');
const isFresh = (n) => n.occurredAt && Date.now() - new Date(String(n.occurredAt).replace(' ', 'T')).getTime() < FRESH_MS;

export default function PortalAlarmModal({ loginId, enabled = true }) {
  const navigate = useNavigate();
  const facilities = useFacilities();
  const [queue, setQueue] = useState([]);            // 띄울 새 알림
  const seenRef = useRef(null);
  const firstRef = useRef(true);
  const deniedRef = useRef(false);
  const [fast, setFast] = useState(false);
  // 제목줄을 끌어 옮긴다(2026-12-22) — 새로 뜰 때마다 가운데에서 시작
  const drag = useDragMove();
  const { reset: resetDrag } = drag;
  const shown = queue.length > 0;
  useEffect(() => { if (shown) resetDrag(); }, [shown, resetDrag]);

  const facs = facilities.filter((f) => (f.use_yn ?? 'Y') === 'Y');
  const facName = Object.fromEntries(facs.map((f) => [f.fac_code, f.fac_name]));
  const facKey = facs.map((f) => f.fac_code).join(',');

  useEffect(() => { seenRef.current = readSeen(loginId); firstRef.current = true; deniedRef.current = false; setQueue([]); }, [loginId]);

  const poll = useCallback(async () => {
    if (!enabled || deniedRef.current || !facKey) return;
    const all = [];
    let anyFast = false;
    for (const code of facKey.split(',')) {
      try {
        const d = await plcApi.noticeList({ facCode: code, openOnly: true });
        if (d?.fastPoll) anyFast = true;
        (d?.items ?? []).forEach((n) => all.push({ ...n, facCode: n.facCode || code }));
      } catch (e) {
        if (e?.code === 'FORBIDDEN' || /권한/.test(String(e?.message || ''))) { deniedRef.current = true; return; }
      }
    }
    const seen = seenRef.current || new Set();
    const fresh = [];
    all.forEach((n) => {
      if (isSeen(seen, n)) return;
      if (firstRef.current && !(n.level === 'fault' && isFresh(n))) { seen.add(tokenOf(n)); return; }
      fresh.push(n);
    });
    firstRef.current = false;
    setFast(anyFast);
    writeSeen(loginId, seen);
    const byId = new Map(all.map((n) => [n.id, n]));
    setQueue((q) => {
      const keep = q.filter((n) => byId.has(n.id)).map((n) => byId.get(n.id));   // 그사이 완료·조치완료된 것은 빼고 최신 내용으로
      const have = new Set(keep.map((n) => n.id));
      return [...keep, ...fresh.filter((n) => !have.has(n.id))];
    });
  }, [enabled, facKey, loginId]);

  useEffect(() => {
    poll();
    const t = setInterval(poll, fast ? FAST_POLL_MS : POLL_MS);
    window.addEventListener('bot-notice-refresh', poll);     // [테스트] 시작처럼 바로 다시 볼 때
    return () => { clearInterval(t); window.removeEventListener('bot-notice-refresh', poll); };
  }, [poll, fast]);

  const markSeen = () => {
    const seen = seenRef.current || new Set();
    queue.forEach((n) => seen.add(tokenOf(n)));
    writeSeen(loginId, seen);
    setQueue([]);
  };

  if (!queue.length) return null;
  const groups = CAT_ORDER.map((c) => [c, queue.filter((n) => n.category === c)])
    .concat([['ETC', queue.filter((n) => !CAT_ORDER.includes(n.category))]])
    .filter(([, list]) => list.length);
  const multiFac = new Set(queue.map((n) => n.facCode)).size > 1;

  return (
    <div className="pam-overlay" role="dialog" aria-modal="true" aria-label="알람 발생">
      <div className="pam-box" data-drag-box style={drag.style}>
        <div className="pam-head" {...drag.handleProps} title="끌어서 옮기기 · 더블클릭하면 가운데로">알람 발생{multiFac ? '' : ` — ${facName[queue[0].facCode] || queue[0].facName || queue[0].facCode}`}</div>
        <div className="pam-sub">새 알림 {queue.length}건 — 알람 이력 화면에서 조치완료·기준정보를 볼 수 있습니다.</div>
        <div className="pam-body">
          <table className="pam-table">
            <colgroup>
              <col style={{ width: 52 }} />
              {multiFac && <col style={{ width: 130 }} />}
              <col style={{ width: '32%' }} /><col /><col style={{ width: 56 }} />
            </colgroup>
            {groups.map(([cat, list]) => (
              <tbody key={cat}>
                <tr className="pam-group"><td colSpan={multiFac ? 5 : 4}>{CAT_LABEL[cat] || list[0].categoryLabel || cat} {list.length}건</td></tr>
                {list.map((n) => (
                  <tr key={n.id} className={n.level === 'fault' ? 'is-fault' : 'is-warn'}>
                    <td className="pam-c">{n.levelLabel || (n.level === 'fault' ? '발생' : '예상')}</td>
                    {multiFac && <td>{facName[n.facCode] || n.facName || n.facCode}</td>}
                    <td className="pam-item" title={n.item}>{n.test ? '[테스트] ' : ''}{n.item}</td>
                    <td className="pam-content" title={n.content}>{n.content}</td>
                    <td className="pam-c">{hhmm(n.occurredAt)}</td>
                  </tr>
                ))}
              </tbody>
            ))}
          </table>
        </div>
        <div className="pam-foot">
          <button type="button" className="ui-btn" onClick={() => { markSeen(); navigate('/bot/adm/plc/alarmPlan?tab=hist'); }}>알람 이력</button>
          <button type="button" className="ui-btn ui-btn-primary" onClick={markSeen}>확인</button>
          {/* 우측 하단 닫기는 항상 (2026-12-16) — 확인과 같이 알림창만 닫는다 */}
          <button type="button" className="ui-btn" onClick={markSeen}>닫기</button>
        </div>
      </div>
    </div>
  );
}
