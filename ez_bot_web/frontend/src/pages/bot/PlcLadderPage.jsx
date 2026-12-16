import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { IconAlertTriangle, IconRefresh, IconSearch } from '@tabler/icons-react';
import plcApi from '../../api/bot/plcApi';
import { getErrorMessage } from '../../api/bot/botApi';
import { useToast } from '../../components/common/Toast';
import Modal, { FormField } from '../../components/common/Modal';
import PlcSelect from '../../components/bot/plc/PlcSelect';
import { LadderLoaderContext } from '../../components/bot/plc/ConditionTree';
import TagSummary from '../../components/bot/plc/TagSummary';
import SymptomCacheModal from '../../components/bot/plc/SymptomCacheModal';
import {
  LadderRung, LadderSettingsContext, LadderValueContext, isConstant,
} from '../../components/bot/plc/LadderDiagram';
import { OUTPUT_TYPES, OUTPUT_TYPE_MAP, categoryLabel } from '../../components/bot/plc/plcLabels';
import './PlcLadderPage.css';

/**
 * PLC 래더 조회 — 디바이스를 검색해 그 디바이스를 켜고 끄는 조건을 래더 모양으로 본다.
 * 처음 받은 래더 데모 화면(ui_reference_demo.html)의 배치(왼쪽 검색·목록, 오른쪽 조건 + 펼치기)를 옮겼다.
 *
 *  - 표시: [쉬운 표시] "켜져 있어야 함 / 꺼져 있어야 함" + 값이 오면 ✓일치/✗불일치,
 *          [래더 기호] ┤ ├ / ┤/├ 기호, [트리] 가로 트리(AND/OR 묶음 오른쪽에 조건, 점선 계층).
 *  - 현재값: [◉ PLC 값] — /bot/adm/plc/ladder/read/Q_S(자바 → Python → C# → PLC, 읽기 전용).
 *    [PLC 새로고침]을 누를 때만 읽고(자동 반복 조회 없음), 누른 뒤 5초 이상 버튼을 잠근다 —
 *    요청이 많으면 PLC에 부하가 생긴다 (md/plc-flow-contract.md §3·§4).
 *    (테스트 테이블을 읽던 [● 실시간 값]·[값 바꾸기(테스트)]는 2026-10-23 제거)
 *  - 코멘트: 이름을 더블클릭해서 바로 편집(일괄 등록은 PLC·래더 업로드 화면의 코멘트 CSV).
 *  - 주소에 ?device=M302를 남겨 새로고침·링크 공유 때 같은 디바이스가 열린다.
 *  - 이 화면만 어둡게 둔 것은 초록/빨강 점등이 잘 보이게 하려는 것이다.
 */

const LIST_LIMIT = 300;
// ✅ PLC 값 버튼(◉ PLC 값, PLC 새로고침)은 누른 뒤 이 시간 동안 다시 누를 수 없다 — 요청이 많으면 PLC에 부하가 생긴다
//    (Python도 PLC당 5초에 한 번만 C#을 부른다, 계약서 §3)
const BUTTON_LOCK_MS = 5000;

/**
 * plcId 를 받으면(PLC/도면 관리 화면의 '래더 조회' 탭, 2026-12-14) 그 PLC로 고정하고 위쪽 PLC 고르기를 숨긴다.
 */
export default function PlcLadderPage({ plcId: fixedPlcId = null } = {}) {
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const [pickedPlcId, setPlcId] = useState(null);
  const plcId = fixedPlcId ?? pickedPlcId;
  const [search, setSearch] = useState('');
  const [recommended, setRecommended] = useState([]);
  const [devices, setDevices] = useState([]);
  const [listLoading, setListLoading] = useState(false);
  const device = params.get('device') ?? '';
  const [view, setView] = useState(null);
  const [viewLoading, setViewLoading] = useState(false);
  const [listKey, setListKey] = useState(0);

  // 펼치기 결과 캐시 — PLC가 바뀌거나 코멘트를 고치면 비운다
  const cacheRef = useRef(new Map());
  useEffect(() => { cacheRef.current = new Map(); }, [plcId]);
  const loadDevice = useCallback((dev) => {
    const cache = cacheRef.current;
    if (!cache.has(dev)) {
      const p = plcApi.device(plcId, dev, 0);
      p.catch(() => cache.delete(dev));
      cache.set(dev, p);
    }
    return cache.get(dev);
  }, [plcId]);

  // ===== 목록 =====

  useEffect(() => {
    if (!plcId) return;
    plcApi.devices({ plcId, multiCategory: true, limit: 12 })
      .then((d) => setRecommended(d ?? []))
      .catch(() => setRecommended([]));
  }, [plcId, listKey]);

  useEffect(() => {
    if (!plcId) return undefined;
    const timer = setTimeout(() => {
      setListLoading(true);
      plcApi.devices({ plcId, searchVal: search.trim(), limit: LIST_LIMIT })
        .then((d) => setDevices(d ?? []))
        .catch((e) => toast.error(getErrorMessage(e)))
        .finally(() => setListLoading(false));
    }, 250);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [plcId, search, listKey]);

  // ===== 선택한 디바이스 =====

  const selectDevice = (dev) => {
    const d = dev.trim().toUpperCase();
    if (!d) return;
    setParams((p) => {
      const next = new URLSearchParams(p);
      next.set('device', d);
      return next;
    });
  };

  const loadView = useCallback(() => {
    if (!plcId || !device) {
      setView(null);
      return;
    }
    setViewLoading(true);
    plcApi.device(plcId, device, 0)
      .then((d) => setView(d))
      .catch((e) => {
        setView(null);
        toast.error(getErrorMessage(e));
      })
      .finally(() => setViewLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [plcId, device]);

  useEffect(() => { loadView(); }, [loadView]);

  // ===== 코멘트 편집 =====

  const [commentEdit, setCommentEdit] = useState(null); // { device, comment }
  const [commentSaving, setCommentSaving] = useState(false);
  const editComment = useCallback((dev, comment) => setCommentEdit({ device: dev, comment: comment ?? '' }), []);
  const saveComment = async () => {
    setCommentSaving(true);
    try {
      await plcApi.saveComment(plcId, commentEdit.device, commentEdit.comment.trim());
      toast.success(commentEdit.comment.trim() ? '코멘트를 저장했습니다.' : '코멘트를 지웠습니다.');
      setCommentEdit(null);
      cacheRef.current = new Map();
      loadView();
      setListKey((k) => k + 1);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setCommentSaving(false);
    }
  };

  return (
    <div className="pl-page">
      <aside className="pl-side">
        {fixedPlcId == null && (
          <div className="pl-side-head">
            <label className="pl-side-label">PLC</label>
            <PlcSelect value={plcId} onChange={setPlcId} className="pl-plc-select" />
          </div>
        )}
        <div className="pl-search">
          <IconSearch size={15} className="pl-search-icon" />
          <input
            type="text"
            value={search}
            placeholder="주소·코멘트 검색 (예: M601, 승온) — Enter로 바로 조회"
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) selectDevice(search); }}
          />
        </div>
        <div className="pl-list">
          {!plcId && (
            <div className="pl-empty-msg">
              등록된 PLC가 없습니다. <Link to="/bot/adm/plc">PLC/도면 관리</Link>에서 먼저 등록해주세요.
            </div>
          )}
          {plcId && !search.trim() && recommended.length > 0 && (
            <>
              <div className="pl-section-label">추천 — 여러 분류에서 제어</div>
              {recommended.map((d) => (
                <DeviceRow key={`r-${d.device}`} d={d} active={d.device === device} onClick={selectDevice} />
              ))}
            </>
          )}
          {plcId && (
            <>
              <div className="pl-section-label">
                {search.trim() ? '검색 결과' : '전체 디바이스'} ({devices.length}{devices.length >= LIST_LIMIT ? '+' : ''})
                {listLoading && <span className="pl-muted"> · 불러오는 중…</span>}
              </div>
              {devices.length === 0 && !listLoading && (
                <div className="pl-empty-msg">
                  {search.trim() ? `"${search.trim()}"와 일치하는 출력 디바이스가 없습니다.` : '업로드된 래더가 없습니다.'}
                </div>
              )}
              {devices.map((d) => (
                <DeviceRow key={d.device} d={d} active={d.device === device} onClick={selectDevice} />
              ))}
            </>
          )}
        </div>
      </aside>

      <section className="pl-main">
        <LadderLoaderContext.Provider value={loadDevice}>
          {!device ? (
            <div className="pl-empty-state">
              <div className="pl-empty-big">왼쪽에서 디바이스를 선택하세요</div>
              <div>주소(M601)나 코멘트로 검색할 수 있습니다</div>
            </div>
          ) : (
            <DeviceDetail plcId={plcId} device={device} view={view} loading={viewLoading} onReload={loadView}
                          editComment={editComment} />
          )}
        </LadderLoaderContext.Provider>
      </section>

      <Modal
        open={commentEdit !== null}
        title={`코멘트 편집 — ${commentEdit?.device ?? ''}`}
        width={420}
        onClose={() => setCommentEdit(null)}
        busy={commentSaving}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setCommentEdit(null)} disabled={commentSaving}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={saveComment} disabled={commentSaving}>
              {commentSaving ? '저장 중…' : '저장'}
            </button>
          </>
        )}
      >
        <FormField label="코멘트" hint="비우고 저장하면 코멘트를 지웁니다. 여러 개는 PLC·래더 업로드 화면에서 CSV로 올릴 수 있습니다.">
          <input type="text" value={commentEdit?.comment ?? ''} maxLength={200} autoFocus
                 onChange={(e) => setCommentEdit((c) => ({ ...c, comment: e.target.value }))}
                 onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) saveComment(); }} />
        </FormField>
      </Modal>
    </div>
  );
}

function DeviceRow({ d, active, onClick }) {
  const types = (d.control_types ?? '').split(',').filter(Boolean);
  return (
    <button type="button" className={`pl-device-row${active ? ' is-active' : ''}`} onClick={() => onClick(d.device)}>
      <span className="pl-device-text">
        <span className="pl-device-name">{d.device}<span className="pl-device-meta"> · {d.output_count}곳</span></span>
        <span className={`pl-device-comment${d.comment ? '' : ' is-empty'}`}>{d.comment || '코멘트 등록 필요'}</span>
      </span>
      <span className="pl-device-badges">
        {d.incomplete_yn === 'Y' && <IconAlertTriangle size={13} className="pl-warn-icon" title="불완전한 조건 포함" />}
        {Number(d.category_count) > 1 && <span className="pl-badge pl-badge-cross">교차</span>}
        {types.map((t) => <span key={t} className={`pl-badge pl-badge-${t}`}>{OUTPUT_TYPE_MAP[t]?.badge ?? t}</span>)}
      </span>
    </button>
  );
}

// ===================== 현재값 =====================

/** K10 → 10, H1F → 31, E1.5 → 1.5, 그 외(디바이스) → 받아 온 값 */
function constantValue(s) {
  const t = String(s).toUpperCase();
  if (/^K-?\d+$/.test(t)) return Number(t.slice(1));
  if (/^H[0-9A-F]+$/.test(t)) return parseInt(t.slice(1), 16);
  if (/^E-?[\d.]+$/.test(t)) return Number(t.slice(1));
  return undefined;
}

/**
 * 실제 PLC 값 — 자바(/bot/adm/plc/ladder/read/Q_S) → Python(ez_bot) 관문 → PLC 의 "값 출처"에 따라
 *   BIGDATA: EZ BigData 수집기 현재값 / PLC_API: C# → PLC 직접 읽기. 읽기 전용. (응답 source 로 화면에 표시)
 * 계약서(md/plc-flow-contract.md) §3: "새로고침"을 누를 때만 읽고 자동 반복 조회는 하지 않는다.
 * 읽은 뒤에는 서버가 준 retryAfterSec 동안 버튼을 잠근다(화면 타이머만 믿지 않는다 — PLC는 5초에 한 번).
 * 통신 불안정(data.ok=false)이면 값을 비워 회색으로 두고 직전 읽은 시각만 알려 준다 (결정 J6).
 */
function usePlcValues(plcId, enabled) {
  const registry = useRef(new Map()); // device → 등록 수
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [lockUntil, setLockUntil] = useState(0);
  const [now, setNow] = useState(() => Date.now());

  const register = useCallback((devices) => {
    devices.forEach((d) => registry.current.set(d, (registry.current.get(d) ?? 0) + 1));
    return () => devices.forEach((d) => {
      const n = (registry.current.get(d) ?? 1) - 1;
      if (n <= 0) registry.current.delete(d);
      else registry.current.set(d, n);
    });
  }, []);

  useEffect(() => {
    setResult(null);
    setError(null);
    setLockUntil(0);
  }, [plcId]);

  // 남은 잠금 시간을 보여 주기 위한 화면 시계 — 잠겨 있는 동안만 돈다(PLC를 부르지 않는다)
  useEffect(() => {
    if (!lockUntil) return undefined;
    const t = setInterval(() => {
      const n = Date.now();
      setNow(n);
      if (n >= lockUntil) clearInterval(t);
    }, 250);
    return () => clearInterval(t);
  }, [lockUntil]);

  const remainSec = Math.max(0, Math.ceil((lockUntil - now) / 1000));
  const locked = loading || remainSec > 0;

  const refresh = useCallback(async () => {
    const list = [...registry.current.keys()].filter((d) => !isConstant(d));
    if (!plcId || list.length === 0) return;
    setLoading(true);
    try {
      const r = await plcApi.readPlc(plcId, list);
      setResult(r);
      setError(null);
      // 서버가 준 남은 시간과 5초 중 긴 쪽 — 직전 값(fromCache) 응답이면 남은 시간이 5초보다 짧을 수 있다
      setLockUntil(Date.now() + Math.max(BUTTON_LOCK_MS, Number(r?.retryAfterSec ?? 0) * 1000));
    } catch (e) {
      setError(getErrorMessage(e));
      setLockUntil(Date.now() + BUTTON_LOCK_MS);
    } finally {
      setLoading(false);
      setNow(Date.now());
    }
  }, [plcId]);

  // "◉ PLC 값"을 켜는 것도 사용자가 누른 것이므로 그때 한 번 읽는다 (잠겨 있으면 기다린다)
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;
  useEffect(() => {
    if (enabled && lockUntil <= Date.now()) refreshRef.current();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled]);

  const values = useMemo(() => {
    const vals = result?.values ?? {};
    const okEntry = (d) => {
      const e = vals[String(d).toUpperCase()] ?? vals[d];
      return e && e.ok ? e : undefined;
    };
    // 카운터·타이머는 비교에 current(현재값), 접점에 on — C190 하나로 둘 다 쓴다
    const numOf = (e) => {
      if (e.current !== undefined && e.current !== null) return Number(e.current);
      if (e.value !== undefined && e.value !== null) return Number(e.value);
      if (typeof e.on === 'boolean') return e.on ? 1 : 0;
      return undefined;
    };
    const operand = (op, judge) => {
      if (op == null) return undefined;
      const c = constantValue(op);
      if (c !== undefined) return c;
      const e = okEntry(op);
      if (!e || (judge && e.judgeable === false)) return undefined; // WORD는 의미 확인 전이라 판정하지 않음
      return numOf(e);
    };
    return {
      enabled,
      testMode: false,
      bit: (device) => {
        const e = okEntry(device);
        return e && typeof e.on === 'boolean' ? e.on : undefined;
      },
      num: (op) => operand(op, true),
      raw: (op) => operand(op, false),
      toggle: () => {},
      editNumber: () => {},
    };
  }, [enabled, result]);

  const summary = useMemo(() => {
    const failed = {};
    const words = [];
    let okCount = 0;
    Object.entries(result?.values ?? {}).forEach(([d, e]) => {
      if (e?.ok) {
        okCount += 1;
        if (e.judgeable === false) words.push(d);
      } else if (result?.ok) {
        const msg = e?.message || '읽기 실패';
        (failed[msg] ??= []).push(d);
      }
    });
    return { okCount, failed, words };
  }, [result]);

  return { values, register, refresh, result, error, loading, locked, remainSec, summary };
}

/** "◉ PLC 값"이 켜져 있을 때 몸통 위에 붙는 안내 — 읽은 시각, 통신 불안정, 주소 불일치 경고, 읽기 실패 주소 */
function PlcValueNote({ plc }) {
  const { result, error, loading, summary } = plc;
  const time = (s) => (s ? String(s).slice(11, 19) : '-');
  let text;
  let bad = false;
  if (error) {
    text = `PLC 값을 받지 못했습니다: ${error}`;
    bad = true;
  } else if (!result) {
    text = loading ? 'PLC 값 읽는 중…' : 'PLC 값 — [PLC 새로고침]을 누르면 읽습니다';
  } else if (!result.ok) {
    text = `${result.message || '통신 불안정 — 잠시 후 다시 시도'} · 값은 비워 두었습니다`
      + (result.lastReadAt ? ` (직전에 읽은 시각 ${time(result.lastReadAt)})` : '');
    bad = true;
  } else {
    const src = result.source === 'BIGDATA' ? '수집기(빅데이터) 값' : 'PLC 직접 읽은 값';
    text = `${src} — ${time(result.readAt)}에 읽음${result.fromCache ? ' (5초 안에 다시 요청해 직전 값)' : ''}`
      + ` · 값 ${summary.okCount}개 · 새로 펼친 조건은 [PLC 새로고침]을 눌러야 값이 들어옵니다 (값이 없는 것은 회색)`;
  }
  return (
    <>
      <div className={`pl-live-note${bad ? ' is-error' : ''}`}>{text}</div>
      {result?.ok && (result.warnings ?? []).map((w) => (
        <div key={w} className="pl-incomplete-note"><IconAlertTriangle size={15} />{w}</div>
      ))}
      {result?.ok && Object.entries(summary.failed).map(([msg, list]) => (
        <div key={msg} className="pl-incomplete-note"><IconAlertTriangle size={15} />{msg}: {list.join(', ')}</div>
      ))}
      {result?.ok && summary.words.length > 0 && (
        <div className="pl-live-note">
          워드 값({summary.words.join(', ')})은 부호·배율을 아직 확인하지 못해 숫자만 보여 주고 일치/불일치는 판정하지 않습니다.
        </div>
      )}
      {result?.skippedCount > 0 && (
        <div className="pl-incomplete-note">
          <IconAlertTriangle size={15} />디바이스가 많아 앞의 100개만 읽었습니다 — 나머지 {result.skippedCount}개는 회색으로 둡니다.
        </div>
      )}
    </>
  );
}

/** 누른 뒤 ms 동안 잠기는 버튼 — [남은 초, 잠금 시작]. 잠겨 있는 동안만 화면 시계가 돈다. */
function useButtonLock(ms) {
  const [until, setUntil] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!until) return undefined;
    const t = setInterval(() => {
      const n = Date.now();
      setNow(n);
      if (n >= until) clearInterval(t);
    }, 250);
    return () => clearInterval(t);
  }, [until]);
  const start = useCallback(() => {
    const n = Date.now();
    setNow(n);
    setUntil(n + ms);
  }, [ms]);
  return [Math.max(0, Math.ceil((until - now) / 1000)), start];
}

// ===================== 오른쪽 =====================

function DeviceDetail({ plcId, device, view, loading, onReload, editComment }) {
  const [mode, setMode] = useState(() => {
    try { return localStorage.getItem('bot_plc_view') || 'easy'; } catch { return 'easy'; }
  });
  const changeMode = (m) => {
    setMode(m);
    try { localStorage.setItem('bot_plc_view', m); } catch { /* 무시 */ }
  };
  // ✅ 실제 PLC 값만 쓴다 (테스트 테이블 "● 실시간 값"·"값 바꾸기(테스트)"는 2026-10-23 제거)
  const [plcOn, setPlcOn] = useState(false);
  const plc = usePlcValues(plcId, plcOn);
  // "◉ PLC 값"은 누른 뒤 5초 동안 다시 누를 수 없다 (켰다 껐다 반복으로 요청이 몰리지 않게)
  const [btnLockSec, startBtnLock] = useButtonLock(BUTTON_LOCK_MS);
  const lockLabel = btnLockSec > 0 ? ` (${btnLockSec}초)` : '';
  // 챗봇 래더 진단이 저장한 이상현상 설명 관리 창
  const [symptomOpen, setSymptomOpen] = useState(false);

  const outputs = useMemo(() => {
    if (!view) return [];
    return OUTPUT_TYPES.flatMap((t) => (view.outputs?.[t.value] ?? []).map((o) => ({ ...o, type: t.value })))
      .concat(Object.entries(view.outputs ?? {})
        .filter(([t]) => !OUTPUT_TYPE_MAP[t])
        .flatMap(([t, list]) => list.map((o) => ({ ...o, type: t }))));
  }, [view]);

  const cats = useMemo(() => {
    const m = new Map();
    outputs.forEach((o) => m.set(o.categoryCode, categoryLabel(o.categoryCode, o.categoryName)));
    return [...m.values()];
  }, [outputs]);
  const incompleteCount = outputs.filter((o) => o.incomplete).length;

  return (
    <div className="pl-detail">
      {/* 머리(제목·코멘트·보기 전환·요약)는 고정, 아래 몸통만 스크롤 */}
      <div className="pl-detail-head">
      <div className="pl-device-header">
        <div className="pl-title">
          <h1>{device}</h1>
          {view?.comment ? (
            <span className="pl-title-comment" onDoubleClick={() => editComment(device, view.comment)} title="더블클릭: 코멘트 편집">
              {view.comment}
            </span>
          ) : (
            <button type="button" className="pl-title-comment is-empty" onClick={() => editComment(device, '')}>
              코멘트 등록 필요
            </button>
          )}
        </div>
        {cats.map((c) => <span key={c} className="pl-badge pl-badge-cat">{c}</span>)}
        <div className="pl-toolbar">
          <div className="pl-seg" role="tablist" aria-label="보기 방식">
            <button type="button" className={mode === 'tags' ? 'is-active' : ''} onClick={() => changeMode('tags')}
                    title="조건에 들어 있는 주소(태그)를 표로 모아 봅니다">태그 요약</button>
            <button type="button" className={mode === 'easy' ? 'is-active' : ''} onClick={() => changeMode('easy')}>쉬운 표시</button>
            <button type="button" className={mode === 'symbol' ? 'is-active' : ''} onClick={() => changeMode('symbol')}>래더 기호</button>
            <button type="button" className={mode === 'tree' ? 'is-active' : ''} onClick={() => changeMode('tree')}>트리</button>
          </div>
          {mode !== 'tags' && (
            <button type="button" className={`pl-tool-btn${plcOn ? ' is-on' : ''}`} disabled={btnLockSec > 0}
                    onClick={() => { setPlcOn(!plcOn); startBtnLock(); }}
                    title="실제 PLC 값을 읽어 조건 일치/불일치를 표시합니다 — [PLC 새로고침]을 누를 때만 읽습니다(읽기 전용). 누른 뒤 5초 동안은 다시 누를 수 없습니다">
              ◉ PLC 값{lockLabel}
            </button>
          )}
          {plcOn && mode !== 'tags' && (
            <button type="button" className="pl-tool-btn" onClick={plc.refresh} disabled={plc.locked}
                    title="PLC 값을 다시 읽습니다. 같은 PLC는 5초에 한 번만 읽어서, 읽은 뒤 잠시 잠깁니다">
              <IconRefresh size={13} />
              {plc.loading ? '읽는 중…' : plc.remainSec > 0 ? `PLC 새로고침 (${plc.remainSec}초)` : 'PLC 새로고침'}
            </button>
          )}
          <button type="button" className="pl-tool-btn" onClick={() => setSymptomOpen(true)}
                  title="챗봇 래더 진단이 저장한 이상현상 설명을 보고·고치고·지웁니다">
            이상현상 설명
          </button>
          <button type="button" className="pl-tool-btn" onClick={onReload} disabled={loading}>
            <IconRefresh size={13} />새로고침
          </button>
        </div>
      </div>
      <div className="pl-device-sub">
        {loading && !view ? '불러오는 중…'
          : outputs.length === 0 ? '이 디바이스를 출력(코일/SET/RST …)으로 쓰는 명령이 없습니다. 접점으로만 쓰이는 디바이스일 수 있습니다.'
            : `${outputs.length}곳에서 제어됨 — 출력 종류별 조건을 각각 확인하세요`}
      </div>
      {/* 보는 법 — 요약 바로 아래(연한 실선으로 구분). 아래 스크롤 영역은 출력별 래더/트리만 */}
      {outputs.length > 0 && mode === 'tags' && (
        <div className="pl-guide">
          <b>태그 요약</b> — 이 주소의 조건에 들어 있는 주소(태그)를 모았습니다.
          <b> 리스트</b>는 주소·코멘트를 중복 없이, <b>트리</b>는 구분(코일/SET/RST …)·상위주소·하위주소로 포함 관계를 보여 줍니다.
          (+) 표시는 다른 곳에서 만들어지는 신호로, 하위 단계를 늘리면 아래에 이어집니다. 행을 더블클릭하면 코멘트를 고칩니다.
        </div>
      )}
      {outputs.length > 0 && mode !== 'tags' && (
        <div className="pl-guide">
          <b>보는 법</b> — 왼쪽 전원선에서 오른쪽 출력까지 <b>가로로 이어진 조건은 모두</b> 맞아야 하고,
          <b> 위아래로 갈라진 가지는 하나만</b> 맞으면 됩니다. 각 조건에는 "켜져 있어야 함 / 꺼져 있어야 함"이 적혀 있고,
          PLC 값을 켜면 <b className="pl-ok">일치(초록)</b> / <b className="pl-ng">불일치(빨강)</b>로 바뀝니다.
          파란 주소(+)는 다른 곳에서 만들어지는 신호로, 누르면 그 조건이 아래에 펼쳐집니다.
          주소 아래가 코멘트이고, "코멘트 등록 필요"를 누르면 바로 등록, 있는 코멘트는 더블클릭으로 고칩니다.
        </div>
      )}
      </div>

      {mode === 'tags' ? (
        <div className="pl-detail-body pl-detail-body-tags">
          {outputs.length > 0
            ? <TagSummary plcId={plcId} device={device} view={view} editComment={editComment} />
            : !loading && <div className="pl-muted">조건이 없는 디바이스입니다.</div>}
        </div>
      ) : (
      <div className="pl-detail-body">
      {plcOn && <PlcValueNote plc={plc} />}
      {incompleteCount > 0 && (
        <div className="pl-incomplete-note">
          <IconAlertTriangle size={15} />
          {incompleteCount}곳은 명령 안에 명령 사전에 없는 명령어가 있어 조건이 빠졌을 수 있습니다.
          {' '}<Link to="/bot/adm/plc">PLC·래더 업로드</Link>에서 미등록 명령을 확인하고 등록한 뒤 재업로드하세요.
        </div>
      )}

      <LadderSettingsContext.Provider value={{ display: mode, editComment }}>
        <LadderValueContext.Provider value={plc.values}>
          {outputs.map((o) => (
            <LadderRung key={o.outputId} output={o} type={o.type} device={device} deviceComment={view?.comment}
                        path={[device]} register={plc.register} />
          ))}
        </LadderValueContext.Provider>
      </LadderSettingsContext.Provider>

      </div>
      )}

      <SymptomCacheModal open={symptomOpen} onClose={() => setSymptomOpen(false)} plcId={plcId} device={device} />
    </div>
  );
}
