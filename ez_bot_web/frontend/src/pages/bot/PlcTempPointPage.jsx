import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { IconDeviceFloppy, IconPlus, IconRefresh, IconTrash } from '@tabler/icons-react';
import plcTempPointApi from '../../api/bot/plcTempPointApi';
import { getErrorMessage } from '../../api/bot/botApi';
import { Page, PageHeader } from '../../components/common/PageLayout';
import Modal, { FormField, FormGrid } from '../../components/common/Modal';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import { useSetpointWrite } from '../../components/bot/alarmUnified/SetpointWrite';
import SetpointWriteLog from '../../components/bot/alarmUnified/SetpointWriteLog';
import './PlcTempPointPage.css';

/**
 * PLC관리 › 온도 주소 관리 (2026-12-03) → 2026-12-07 알람 관리 › 기타설정 › 설비 파라미터
 *   구분(온도·속도·CP·기타) 열·거르기, 설정값 허용 범위(svMin~svMax) 보기·고치기,
 *   [설정값 변경] (메인관리자 · 시뮬레이터 PLC 만 — components/bot/alarmUnified/SetpointWrite.jsx), 설정값 쓰기 이력
 *
 *   EZ BigData 수집기의 설비별 온도 주소 표(temp_point)를 직접 고친다 — 어떤 PLC 주소가 어떤 온도인지.
 *   챗봇 온도(현재값·설정값)와 샘플 MES 의 온도 기록이 이 표를 따른다.
 *
 *   왼쪽 : 설비(수집기 unit = 챗봇 설비코드 MESH-01 / BATCH-01 / CONT-01)
 *   오른쪽: 그 설비의 온도 주소 + 현재값(10초마다 갱신). 행을 누르면 수정, [추가]
 *
 *   경로: 자바 BotAdmPlcTempPointController(로그인·권한) → Python app/core/temp_points.py → 수집기 /api/v1/temp-points
 *   PLC 에는 아무것도 쓰지 않는다. 바뀌는 것은 수집기의 temp_point 표와 수집 태그 목록뿐이다.
 */

const REFRESH_MS = 10000;
const DATA_TYPES = ['INT16', 'UINT16', 'INT32', 'UINT32', 'FLOAT32', 'FLOAT64'];
const ADDR_RE = /^[A-Z]{1,3}[0-9A-F]{1,8}$/;
const CODE_RE = /^[A-Za-z0-9_-]{1,20}$/;
const ACTION_TEXT = {
  unchanged: '이미 수집 중',
  registered: '새로 등록',
  enabled: '수집 제외였던 것을 사용으로',
  retyped: '읽는 방법(타입·배율) 변경',
};
const ROLE_TEXT = { pv: '현재값', sv: '설정값' };
const QUALITY_TEXT = { 1: '통신 끊김', 2: '범위 밖', 3: '지연' };
const KINDS = [['TEMP', '온도'], ['SPEED', '속도'], ['CP', 'CP'], ['ETC', '기타']];
const KIND_TEXT = Object.fromEntries(KINDS);

const fmtNum = (v) => {
  if (v == null || v === '') return '';
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v);
  return String(Number(n.toFixed(4)));
};
const fmtTime = (d) => (d ? d.toLocaleTimeString('ko-KR', { hour12: false }) : '');
const str = (v) => (v == null ? '' : String(v));

function ValueCell({ addr, v }) {
  if (!addr) return <td className="tp-muted">-</td>;
  if (!v || v.collected === false) return <td className="tp-muted">수집 안 함</td>;
  if (v.value == null) return <td className="tp-muted">값 없음</td>;
  const bad = v.quality != null && v.quality !== 0;
  const when = v.ts ? new Date(v.ts).toLocaleString('ko-KR', { hour12: false }) : '-';
  return (
    <td className="is-r" title={`${addr} · 읽은 시각 ${when}${bad ? ` · 신뢰 불가(${QUALITY_TEXT[v.quality] ?? v.quality})` : ''}`}>
      <span className={bad ? 'tp-muted' : 'tp-val'}>{fmtNum(v.value)}</span>
      {bad && <span className="tp-muted"> (신뢰 불가)</span>}
    </td>
  );
}

/** 주소 입력 + 고르기 목록 (그 설비 PLC 의 숫자 태그 · 래더 코멘트). 목록에 없는 주소도 그대로 쓸 수 있다. */
function AddressPicker({ value, onChange, facCode, equipId, placeholder }) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState(null);
  const [msg, setMsg] = useState('');
  const boxRef = useRef(null);
  const reqRef = useRef(0);

  useEffect(() => {
    if (!open || !facCode) return undefined;
    const id = ++reqRef.current;
    setItems(null);
    const t = setTimeout(async () => {
      try {
        const d = await plcTempPointApi.tags(facCode, value?.trim() || undefined, equipId || undefined);
        if (id !== reqRef.current) return;
        setItems(d?.items ?? []);
        setMsg(d?.truncated ? `${Number(d.total).toLocaleString()}개 중 앞 ${d.items.length}개 — 주소나 코멘트로 좁히세요` : '');
      } catch (e) {
        if (id !== reqRef.current) return;
        setItems([]);
        setMsg(getErrorMessage(e));
      }
    }, 300);
    return () => clearTimeout(t);
  }, [open, facCode, equipId, value]);

  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => { if (boxRef.current && !boxRef.current.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open]);

  return (
    <div className="tp-pick" ref={boxRef}>
      <input
        type="text"
        value={value}
        placeholder={placeholder}
        maxLength={12}
        onFocus={() => setOpen(true)}
        onChange={(e) => { onChange(e.target.value.toUpperCase().trim()); setOpen(true); }}
        onKeyDown={(e) => { if (e.key === 'Escape' && open) { e.stopPropagation(); setOpen(false); } }}
      />
      {open && (
        <div className="tp-pick-list">
          {items === null && <div className="tp-pick-msg">찾는 중…</div>}
          {items && !items.length && <div className="tp-pick-msg">{msg || '맞는 주소가 없습니다. 입력한 주소를 그대로 씁니다.'}</div>}
          {items && items.map((t) => (
            <div
              key={`${t.equipId}-${t.address}`}
              className={`tp-pick-row${t.address === value ? ' is-on' : ''}`}
              onMouseDown={(e) => { e.preventDefault(); onChange(t.address); setOpen(false); }}
              title={[t.comment, t.description].filter(Boolean).join('\n')}
            >
              <span className="tp-pick-addr">{t.address}</span>
              <span className="tp-pick-cm">{t.comment || t.name || t.description || '(코멘트 없음)'}</span>
              <span className="tp-pick-meta">{t.collected ? (t.dataType || '수집 중') : '수집 안 함'}</span>
            </div>
          ))}
          {items && items.length > 0 && msg && <div className="tp-pick-msg">{msg}</div>}
        </div>
      )}
    </div>
  );
}

const toForm = (p) => ({
  code: str(p.code),
  name: str(p.name),
  equipId: str(p.equipId),
  pvAddress: str(p.pvAddress),
  svAddress: str(p.svAddress),
  dataType: str(p.dataType),
  scale: p.scale == null ? '' : fmtNum(p.scale),
  unitLabel: str(p.unitLabel),
  simMin: p.simMin == null ? '' : fmtNum(p.simMin),
  simMax: p.simMax == null ? '' : fmtNum(p.simMax),
  svMin: p.svMin == null ? '' : fmtNum(p.svMin),
  svMax: p.svMax == null ? '' : fmtNum(p.svMax),
  kind: str(p.kind),
  sortOrder: str(p.sortOrder),
  enabled: p.enabled !== false,
  description: str(p.description),
});

const PAGE_DESC = '수집기 설비 파라미터 표(temp_point: 온도·속도·CP)를 직접 고칩니다. 시뮬레이터 PLC는 샘플 범위 안에서 값이 만들어집니다.';

/** 예전 단독 화면 (2026-12-07부터 알람 관리 › 기타설정 › 설비 파라미터로 옮김 — 옛 주소는 그쪽으로 보낸다) */
export default function PlcTempPointPage() {
  return (
    <Page>
      <PageHeader desc={PAGE_DESC} />
      <TempPointContent />
    </Page>
  );
}

/** 설비 파라미터 본문 (좌: 설비 / 우: 파라미터 + 현재값 | 설정값 쓰기 이력) — 알람 관리 › 기타설정에서도 쓴다. initialFacCode: 처음 고를 설비 */
export function TempPointContent({ initialFacCode = '' }) {
  const toast = useToast();
  const confirm = useConfirm();

  // ===== 목록 (전체 설비 한 번에 — 점이 몇십 개라 가볍다) =====
  const [data, setData] = useState(null);
  const [loadErr, setLoadErr] = useState('');
  const [stamp, setStamp] = useState(null);
  const [selFac, setSelFac] = useState(initialFacCode);
  const [kindF, setKindF] = useState('');          // 구분 거르기 ('' = 전체)
  const [view, setView] = useState('list');        // list 파라미터 | writes 설정값 쓰기 이력
  const [logKey, setLogKey] = useState(0);
  const inflight = useRef(false);

  const load = useCallback(async (quiet) => {
    if (inflight.current) return;
    inflight.current = true;
    try {
      const d = await plcTempPointApi.list();
      setData(d ?? { facilities: [], points: [] });
      setLoadErr('');
      setStamp(new Date());
    } catch (e) {
      setLoadErr(getErrorMessage(e));
      if (!quiet) toast.error(getErrorMessage(e));
    } finally {
      inflight.current = false;
    }
  }, [toast]);

  useEffect(() => {
    load(false);
    const t = setInterval(() => { if (!document.hidden) load(true); }, REFRESH_MS);
    return () => clearInterval(t);
  }, [load]);

  const facilities = useMemo(() => data?.facilities ?? [], [data]);
  useEffect(() => {
    if (!selFac && facilities.length) setSelFac(facilities[0].facCode);
  }, [facilities, selFac]);

  const fac = facilities.find((f) => f.facCode === selFac) ?? null;
  const facPoints = useMemo(
    () => (data?.points ?? []).filter((p) => p.facCode === selFac)
      .sort((a, b) => (a.sortOrder ?? 0) - (b.sortOrder ?? 0) || a.pointId - b.pointId),
    [data, selFac],
  );
  const points = useMemo(() => facPoints.filter((p) => !kindF || (p.kind || 'TEMP') === kindF), [facPoints, kindF]);
  const kindCount = useMemo(() => {
    const m = {};
    facPoints.forEach((p) => { const k = p.kind || 'TEMP'; m[k] = (m[k] ?? 0) + 1; });
    return m;
  }, [facPoints]);
  const countBy = useMemo(() => {
    const m = {};
    (data?.points ?? []).forEach((p) => { m[p.facCode] = (m[p.facCode] ?? 0) + 1; });
    return m;
  }, [data]);
  const canEdit = Boolean(data?.canEdit);
  const plcName = (equipId) => fac?.plcs?.find((p) => p.equipId === equipId)?.name;
  const sv = useSetpointWrite({ onDone: () => { load(true); setLogKey((k) => k + 1); } });

  // ===== 추가 · 수정 =====
  const [modal, setModal] = useState(null);       // { mode: 'add'|'edit', orig, form, result }
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);

  const openAdd = () => {
    if (!fac) return;
    const maxOrder = facPoints.reduce((m, p) => Math.max(m, Number(p.sortOrder) || 0), 0);
    setErrors({});
    setModal({
      mode: 'add',
      orig: null,
      result: null,
      form: {
        ...toForm({}), equipId: str(fac.plcs?.[0]?.equipId), dataType: 'INT16', scale: '1', unitLabel: '',
        kind: kindF || '',
        sortOrder: String(maxOrder + 1), enabled: true,
      },
    });
  };
  const openEdit = (p) => {
    setErrors({});
    setModal({ mode: 'edit', orig: p, result: null, form: toForm(p) });
  };
  const setField = (k, v) => setModal((m) => ({ ...m, form: { ...m.form, [k]: v } }));

  const validate = (f) => {
    const e = {};
    if (!CODE_RE.test(f.code.trim())) e.code = '영문·숫자·_- 20자 이내 (예: Q5, CARB)';
    if (!f.name.trim()) e.name = '이름을 넣으세요.';
    if (!f.equipId) e.equipId = 'PLC 를 고르세요.';
    if (f.pvAddress && !ADDR_RE.test(f.pvAddress)) e.pvAddress = '주소 형식 (예: D2301)';
    if (f.svAddress && !ADDR_RE.test(f.svAddress)) e.svAddress = '주소 형식 (예: R1211)';
    if (f.scale !== '' && (!Number.isFinite(Number(f.scale)) || Number(f.scale) === 0)) e.scale = '0 이 아닌 숫자';
    const hasMin = f.simMin !== '';
    const hasMax = f.simMax !== '';
    if (hasMin !== hasMax) e.sim = '최소·최대를 함께 넣거나 함께 비우세요.';
    else if (hasMin && (!Number.isFinite(Number(f.simMin)) || !Number.isFinite(Number(f.simMax)))) e.sim = '숫자를 넣으세요.';
    else if (hasMin && Number(f.simMin) >= Number(f.simMax)) e.sim = '최소가 최대보다 작아야 합니다.';
    const hasSvMin = f.svMin !== '';
    if (hasSvMin !== (f.svMax !== '')) e.svRange = '최소·최대를 함께 넣거나 함께 비우세요.';
    else if (hasSvMin && (!Number.isFinite(Number(f.svMin)) || !Number.isFinite(Number(f.svMax)))) e.svRange = '숫자를 넣으세요.';
    else if (hasSvMin && Number(f.svMin) >= Number(f.svMax)) e.svRange = '최소가 최대보다 작아야 합니다.';
    if (f.sortOrder !== '' && !/^-?\d+$/.test(f.sortOrder)) e.sortOrder = '정수';
    return e;
  };

  const buildBody = (m) => {
    const f = m.form;
    const num = (v) => (v === '' ? null : Number(v));
    if (m.mode === 'add') {
      const body = {
        facCode: selFac, code: f.code.trim().toUpperCase(), name: f.name.trim(), equipId: Number(f.equipId),
        pvAddress: f.pvAddress || null, svAddress: f.svAddress || null, unitLabel: f.unitLabel.trim() || null,
        sortOrder: f.sortOrder === '' ? null : Number(f.sortOrder), enabled: f.enabled, description: f.description.trim() || null,
      };
      if (f.dataType) body.dataType = f.dataType;
      if (f.scale !== '') body.scale = Number(f.scale);
      if (f.simMin !== '') { body.simMin = num(f.simMin); body.simMax = num(f.simMax); }
      if (f.svMin !== '') { body.svMin = num(f.svMin); body.svMax = num(f.svMax); }
      if (f.kind) body.kind = f.kind;              // 비우면 수집기가 단위·코드·이름으로 정함
      return body;
    }
    const o = toForm(m.orig);
    const body = { pointId: m.orig.pointId };
    if (f.code.trim().toUpperCase() !== o.code) body.code = f.code.trim().toUpperCase();
    if (f.name.trim() !== o.name) body.name = f.name.trim();
    if (f.equipId !== o.equipId) body.equipId = Number(f.equipId);
    if (f.pvAddress !== o.pvAddress) body.pvAddress = f.pvAddress || null;
    if (f.svAddress !== o.svAddress) body.svAddress = f.svAddress || null;
    if (f.dataType && f.dataType !== o.dataType) body.dataType = f.dataType;
    if (f.scale !== '' && Number(f.scale) !== Number(o.scale)) body.scale = Number(f.scale);
    if (f.unitLabel.trim() !== o.unitLabel) body.unitLabel = f.unitLabel.trim() || null;
    if (f.simMin !== o.simMin || f.simMax !== o.simMax) { body.simMin = num(f.simMin); body.simMax = num(f.simMax); }
    if (f.svMin !== o.svMin || f.svMax !== o.svMax) { body.svMin = num(f.svMin); body.svMax = num(f.svMax); }   // 함께 보내거나 함께 비움
    if (f.kind && f.kind !== o.kind) body.kind = f.kind;
    if (f.sortOrder !== o.sortOrder) body.sortOrder = f.sortOrder === '' ? null : Number(f.sortOrder);
    if (f.enabled !== o.enabled) body.enabled = f.enabled;
    if (f.description.trim() !== o.description) body.description = f.description.trim() || null;
    return body;
  };

  const save = async () => {
    if (!modal || !canEdit) return;
    const errs = validate(modal.form);
    setErrors(errs);
    if (Object.keys(errs).length) return;
    const body = buildBody(modal);
    if (modal.mode === 'edit' && Object.keys(body).length === 1) {
      toast.info('바뀐 값이 없습니다.');
      return;
    }
    setSaving(true);
    try {
      const r = await plcTempPointApi.save(body);
      toast.success(modal.mode === 'add' ? '수집기 설비 파라미터 표에 추가했습니다.' : '저장했습니다.');
      const pt = r?.point ? { ...r.point, facCode: selFac } : null;
      setModal(pt ? { mode: 'edit', orig: pt, form: toForm(pt), result: r } : null);
      load(true);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!modal?.orig || !canEdit) return;
    const p = modal.orig;
    if (!(await confirm({
      title: '설비 파라미터 삭제',
      message: `${p.code} ${p.name} 을(를) 수집기 설비 파라미터 표에서 지웁니다.\n`
        + '표에서만 지우고, 그 주소의 태그는 계속 수집됩니다(필요 없으면 수집기 관리 화면 태그 탭에서 수집 제외).\n'
        + '챗봇과 샘플 MES 는 다음 갱신부터 이 항목의 현재값을 비워 둡니다. 계속할까요?',
      confirmText: '삭제',
      danger: true,
    }))) return;
    setSaving(true);
    try {
      await plcTempPointApi.remove(p.pointId);
      toast.success('지웠습니다. (태그는 계속 수집됩니다)');
      setModal(null);
      load(true);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const f = modal?.form;
  const pickEquip = f?.equipId ? Number(f.equipId) : undefined;

  return (
    <>

      <div className="ui-split">
        <div className="ui-side tp-side">
          <div className="ui-side-h">설비<span className="ui-row-meta">{facilities.length || ''}</span></div>
          <div className="ui-side-scroll">
            {!data && !loadErr && <div className="ui-side-empty">불러오는 중…</div>}
            {!data && loadErr && <div className="ui-side-empty">{loadErr}</div>}
            {data && !facilities.length && <div className="ui-side-empty">수집기에 챗봇 설비와 같은 코드의 설비가 없습니다.</div>}
            {facilities.length > 0 && (
              <table className="ui-side-table">
                <colgroup><col style={{ width: 92 }} /><col /><col style={{ width: 48 }} /></colgroup>
                <thead><tr><th>설비</th><th>이름</th><th className="is-r">개수</th></tr></thead>
                <tbody>
                  {facilities.map((x) => (
                    <tr key={x.facCode} className={x.facCode === selFac ? 'is-sel' : ''} onClick={() => setSelFac(x.facCode)}
                        title={`${x.facCode} · 수집기 unit ${x.unitId}\nPLC: ${(x.plcs ?? []).map((p) => `${p.code}(${p.equipId})`).join(', ')}`}>
                      <td className="is-mono">{x.facCode}</td>
                      <td className="is-sub">{x.facName}</td>
                      <td className="is-r">{countBy[x.facCode] ?? 0}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
          <div className="ui-side-foot">
            {data ? (canEdit ? '수집기 변경 가능 (api.write.keys)' : '이 수집기 키는 조회만 가능합니다 — 수집기 api.write.keys 확인') : ''}
          </div>
        </div>

        <div className="ui-main card">
          <div className="ui-main-h">
            <span className="tp-title">
              {fac ? <>{fac.facName}<span className="tp-title-sub">{fac.facCode} · PLC {(fac.plcs ?? []).map((p) => p.name).join(', ')}</span></> : '설비 파라미터'}
            </span>
            <div className="ui-main-h-right">
              <div className="tp-seg" role="tablist">
                <button type="button" role="tab" aria-selected={view === 'list'} className={`ui-btn ui-btn-sm${view === 'list' ? ' is-on' : ''}`}
                        onClick={() => setView('list')}>파라미터</button>
                <button type="button" role="tab" aria-selected={view === 'writes'} className={`ui-btn ui-btn-sm${view === 'writes' ? ' is-on' : ''}`}
                        onClick={() => setView('writes')}>설정값 쓰기 이력</button>
              </div>
              {view === 'list' && (
                <>
                  {loadErr && data && <span className="tp-ro" title={loadErr}>갱신 실패 — {loadErr}</span>}
                  {stamp && <span className="tp-stamp">값 {fmtTime(stamp)} 기준 · 10초마다</span>}
                  <button type="button" className="ui-btn ui-btn-sm" onClick={() => load(false)}><IconRefresh size={14} />새로고침</button>
                  <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" onClick={openAdd} disabled={!fac || !canEdit}
                          title={canEdit ? '' : '이 수집기 키는 조회만 가능합니다'}>
                    <IconPlus size={14} />추가
                  </button>
                </>
              )}
            </div>
          </div>

          {view === 'list' && data && (
            <div className="tp-filter" role="tablist" aria-label="구분">
              <span className="tp-filter-lbl">구분</span>
              {[['', '전체'], ...KINDS].map(([k, label]) => (
                <button key={k || 'ALL'} type="button" role="tab" aria-selected={kindF === k}
                        className={`ui-btn ui-btn-sm${kindF === k ? ' is-on' : ''}`} onClick={() => setKindF(k)}>
                  {label} {k ? (kindCount[k] ?? 0) : facPoints.length}
                </button>
              ))}
            </div>
          )}

          {view === 'writes' ? <SetpointWriteLog facCode={selFac} reloadKey={logKey} /> : !data && loadErr ? <div className="ui-main-empty">{loadErr}</div> : (
            <>
              <div className="tp-body">
                <table className="tp-table">
                  <colgroup>
                    <col style={{ width: 42 }} /><col style={{ width: 44 }} /><col style={{ width: 70 }} /><col style={{ width: 96 }} />
                    <col style={{ width: 104 }} /><col style={{ width: 76 }} /><col style={{ width: 72 }} />
                    <col style={{ width: 76 }} /><col style={{ width: 66 }} /><col style={{ width: 92 }} /><col style={{ width: 92 }} />
                    <col style={{ width: 44 }} /><col style={{ width: 54 }} /><col style={{ width: 92 }} />
                    <col style={{ width: 40 }} /><col />
                  </colgroup>
                  <thead>
                    <tr>
                      <th className="is-r">순서</th><th>구분</th><th>코드</th><th>이름</th><th>PLC</th>
                      <th>현재값 주소</th><th className="is-r">현재값</th><th>설정값 주소</th><th className="is-r">설정값</th>
                      <th title="설정값 쓰기 허용 범위 (svMin ~ svMax)">허용 범위</th><th className="is-c">설정값 쓰기</th>
                      <th className="is-r">배율</th><th>단위</th><th>샘플 범위</th>
                      <th className="is-c">사용</th><th>수정자/시각</th>
                    </tr>
                  </thead>
                  <tbody>
                    {points.map((p) => (
                      <tr key={p.pointId} className={p.enabled === false ? 'is-off' : ''} onClick={() => openEdit(p)}
                          title={p.description || ''}>
                        <td className="is-r">{p.sortOrder ?? ''}</td>
                        <td>{p.kindName || KIND_TEXT[p.kind] || p.kind || ''}</td>
                        <td className="is-mono">{p.code}</td>
                        <td>{p.name}</td>
                        <td title={`equipId ${p.equipId}`}>{plcName(p.equipId) || p.plcName || p.equipId}</td>
                        <td className={p.pvAddress ? 'is-mono' : 'tp-muted'}>{p.pvAddress || '미지정'}</td>
                        <ValueCell addr={p.pvAddress} v={p.pv} />
                        <td className={p.svAddress ? 'is-mono' : 'tp-muted'}>{p.svAddress || '-'}</td>
                        <ValueCell addr={p.svAddress} v={p.sv} />
                        <td>{p.svMin != null ? `${fmtNum(p.svMin)} ~ ${fmtNum(p.svMax)}` : <span className="tp-muted">없음(쓰기 불가)</span>}</td>
                        <td className="is-c tp-act" onClick={(e) => e.stopPropagation()}>
                          <button type="button" className="ui-btn ui-btn-sm" disabled={Boolean(sv.why(p)) || sv.busy}
                                  title={sv.why(p) || `${p.svAddress} 에 새 설정값을 씁니다 (검사 → 확인 → 쓰기)`} onClick={() => sv.start(p)}>
                            설정값 변경
                          </button>
                        </td>
                        <td className="is-r">{fmtNum(p.scale)}</td>
                        <td>{p.unitLabel ?? ''}</td>
                        <td>{p.simMin != null ? `${fmtNum(p.simMin)} ~ ${fmtNum(p.simMax)}` : '-'}</td>
                        <td className="is-c">{p.enabled === false ? '안 함' : '사용'}</td>
                        <td className="tp-muted" title={`${p.updatedBy ?? ''} ${p.updatedAt ?? ''}`}>
                          {[p.updatedBy, p.updatedAt].filter(Boolean).join(' · ')}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {data && fac && !points.length && (
                  <div className="tp-empty">{facPoints.length ? '이 구분의 파라미터가 없습니다.' : '이 설비에 등록된 파라미터가 없습니다. [추가]로 넣으세요.'}</div>
                )}
              </div>
              <div className="tp-foot">
                행을 누르면 수정합니다. 현재값 = 수집기가 태그 배율을 적용한 값 · "수집 안 함" = 아직 수집하지 않는 주소.
                [설정값 변경]은 메인관리자만, 시뮬레이터 PLC 만, 허용 범위 안의 값만 씁니다.
              </div>
            </>
          )}
        </div>
      </div>

      <Modal
        open={Boolean(modal)}
        title={modal?.mode === 'add' ? `설비 파라미터 추가 — ${fac?.facName ?? ''}` : `설비 파라미터 수정 — ${modal?.orig?.code ?? ''} ${modal?.orig?.name ?? ''}`}
        onClose={() => setModal(null)}
        busy={saving}
        width={720}
        footer={(
          <>
            {modal?.mode === 'edit' && canEdit && (
              <button type="button" className="ui-btn tp-foot-del" onClick={remove} disabled={saving}>
                <IconTrash size={14} />삭제
              </button>
            )}
            <button type="button" className="ui-btn" onClick={() => setModal(null)} disabled={saving}>닫기</button>
            {canEdit && (
              <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={saving}>
                <IconDeviceFloppy size={14} />{saving ? '저장 중…' : '저장'}
              </button>
            )}
          </>
        )}
      >
        {modal && f && (
          <div className="tp-form">
            {modal.result && (
              <div className="tp-result">
                <div className="tp-result-h">수집기 응답</div>
                <div>{modal.result.note || '저장했습니다.'}</div>
                {(modal.result.tags ?? []).length > 0 && (
                  <table>
                    <thead><tr><th>값</th><th>주소</th><th>태그</th><th>데이터형</th><th>배율</th><th>처리</th></tr></thead>
                    <tbody>
                      {modal.result.tags.map((t) => (
                        <tr key={`${t.role}-${t.address}`}>
                          <td>{ROLE_TEXT[t.role] ?? t.role}</td>
                          <td className="is-mono">{t.address}</td>
                          <td>{t.tagId ?? '-'}</td>
                          <td>{t.dataType ?? '-'}</td>
                          <td>{fmtNum(t.scale)}</td>
                          <td>{ACTION_TEXT[t.action] ?? t.action}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}
            <div className="tp-form-note" style={{ marginTop: modal.result ? 10 : 0 }}>
              저장은 PLC 에 쓰지 않습니다(설정값은 목록의 [설정값 변경]). 수집 안 하던 주소는 저장하면 수집 태그로 등록되어 1~2초 뒤부터 값이 들어옵니다.
              {!canEdit && ' 이 수집기 키는 조회만 가능해서 저장할 수 없습니다.'}
            </div>
            <FormGrid cols={2}>
              <FormField label="코드" required error={errors.code} hint="설비 안에서 겹치면 안 됨 (예: Q5, CARB)">
                <input type="text" value={f.code} maxLength={20} onChange={(e) => setField('code', e.target.value.toUpperCase())} />
              </FormField>
              <FormField label="이름" required error={errors.name}>
                <input type="text" value={f.name} maxLength={50} onChange={(e) => setField('name', e.target.value)} />
              </FormField>
              <FormField label="PLC" required error={errors.equipId} hint="이 설비에 속한 PLC 만 고를 수 있습니다">
                <select value={f.equipId} onChange={(e) => setField('equipId', e.target.value)}>
                  <option value="">선택</option>
                  {(fac?.plcs ?? []).map((p) => (
                    <option key={p.equipId} value={String(p.equipId)}>{p.name} ({p.code}){p.connected ? '' : ' · 연결 끊김'}</option>
                  ))}
                </select>
              </FormField>
              <FormField label="구분" hint="비우면 수집기가 단위·코드·이름으로 정함">
                <select value={f.kind} onChange={(e) => setField('kind', e.target.value)}>
                  <option value="">{modal.mode === 'add' ? '(자동)' : '(그대로)'}</option>
                  {KINDS.map(([k, label]) => <option key={k} value={k}>{label} ({k})</option>)}
                </select>
              </FormField>
              <FormField label="순서" error={errors.sortOrder}>
                <input type="number" step="1" value={f.sortOrder} onChange={(e) => setField('sortOrder', e.target.value)} />
              </FormField>
              <FormField label="현재값 주소 (PV)" error={errors.pvAddress} hint="비워 두면 미지정 — 목록에서 고르거나 직접 입력">
                <AddressPicker value={f.pvAddress} onChange={(v) => setField('pvAddress', v)} facCode={selFac}
                               equipId={pickEquip} placeholder="예: D2301" />
              </FormField>
              <FormField label="설정값 주소 (SV)" error={errors.svAddress} hint="선택 — 없으면 챗봇은 패턴 값을 설정값으로 씀">
                <AddressPicker value={f.svAddress} onChange={(v) => setField('svAddress', v)} facCode={selFac}
                               equipId={pickEquip} placeholder="예: R1211" />
              </FormField>
              <FormField label="데이터형" hint={modal.mode === 'edit' ? '바꾸면 현재값 태그를 그 방식으로 다시 읽습니다' : '현재값을 읽는 방법'}>
                <select value={f.dataType} onChange={(e) => setField('dataType', e.target.value)}>
                  <option value="">(기존 태그 방식 따름)</option>
                  {DATA_TYPES.map((d) => <option key={d} value={d}>{d}</option>)}
                </select>
              </FormField>
              <FormField label="배율" error={errors.scale} hint='현재값 = PLC 값 × 배율 ("PV*10" 이면 0.1)'>
                <input type="number" step="any" value={f.scale} onChange={(e) => setField('scale', e.target.value)} />
              </FormField>
              <FormField label="단위" hint={modal.mode === 'add' ? '비우면 구분별 기본값(℃ · Hz · %C)' : undefined}>
                <input type="text" value={f.unitLabel} maxLength={10} onChange={(e) => setField('unitLabel', e.target.value)} />
              </FormField>
              <FormField label="샘플 범위 (최소 ~ 최대)" error={errors.sim} hint="시뮬레이터 PLC 만 적용 · 함께 넣거나 함께 비움 · 설정값은 가운데로 고정">
                <div className="tp-pair">
                  <input type="number" step="any" value={f.simMin} onChange={(e) => setField('simMin', e.target.value)} aria-label="샘플 최소" />
                  <span>~</span>
                  <input type="number" step="any" value={f.simMax} onChange={(e) => setField('simMax', e.target.value)} aria-label="샘플 최대" />
                </div>
              </FormField>
              <FormField label="설정값 허용 범위 (최소 ~ 최대)" error={errors.svRange} hint="[설정값 변경]은 이 범위 안만 · 함께 넣거나 함께 비움(비우면 쓰기 불가)">
                <div className="tp-pair">
                  <input type="number" step="any" value={f.svMin} onChange={(e) => setField('svMin', e.target.value)} aria-label="설정값 허용 최소" />
                  <span>~</span>
                  <input type="number" step="any" value={f.svMax} onChange={(e) => setField('svMax', e.target.value)} aria-label="설정값 허용 최대" />
                </div>
              </FormField>
              <FormField label="사용">
                <label className="tp-check">
                  <input type="checkbox" checked={f.enabled} onChange={(e) => setField('enabled', e.target.checked)} />
                  사용 (끄면 챗봇·샘플 MES 가 이 항목을 쓰지 않음)
                </label>
              </FormField>
              <div className="tp-wide">
                <FormField label="메모">
                  <textarea rows={2} maxLength={200} value={f.description} onChange={(e) => setField('description', e.target.value)} />
                </FormField>
              </div>
            </FormGrid>
          </div>
        )}
      </Modal>
      {sv.dialog}
    </>
  );
}
