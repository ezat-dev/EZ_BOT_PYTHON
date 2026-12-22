import { useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { IconPlus, IconRefresh } from '@tabler/icons-react';
import aiModelApi from '../../api/bot/aiModelApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { gridFormatters } from '../../components/common/DataGrid';
import FilterBar from '../../components/common/FilterBar';
import Modal, { FormField, FormGrid } from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import useStableCallback from '../../hooks/useStableCallback';
import { ALGO_INFO, ALGO_USE, FEATURE_HELP, LABEL_HELP, RESULT_HELP, SCOPE_HELP, STOP_HELP } from './aiModelHelp';
import AiFeatureDiagram, { DIAGRAMS } from './AiFeatureDiagram';
import './AiModelPage.css';

/**
 * 추론모델관리 (2026-12-21) — 격리 / 랜덤 / 부스팅 모델을 알고리즘마다 한 화면으로(사용자 요청, 요청서는 한 화면 탭).
 * 요청서: ez_bot/fererence/claude-code-prompt-ai-model-admin.md
 *
 *   목록·검색 → [모델 등록]/[수정] 모달(A 기본 · B 사건 정의 · C 지표 · D 설정값 · E 알림 기준)
 *   [테스트 실행] — 학습/테스트 기간을 골라 시간별 점수·확률 그래프와 지표별 예상 결과를 본다(저장 안 함).
 *   [?] — 알고리즘 설명과 흐름("나무" 대신 "단계").
 * 검증·저장·계산은 모두 서버(Python)가 다시 한다. 입력 오류는 칸 옆에 보인다.
 * ⚠️ 그라데이션·그림자·애니메이션·장식 아이콘 없음(요청서 8번).
 */

const LEVEL_NAME = { OBSERVE: '관찰', CAUTION: '주의', WARNING: '경고' };
const LEVEL_LINE = { OBSERVE: '#8a8f94', CAUTION: '#b7791f', WARNING: '#b42318' };
const LEVELS = ['OBSERVE', 'CAUTION', 'WARNING'];

function emptyScope(defs) {
  const s = {};
  (defs?.trainScope ?? []).forEach((p) => { s[p.code] = p.default ?? ''; });
  return s;
}

function emptyForm(algo, defs) {
  const params = {};
  (defs?.params ?? []).forEach((p) => { params[p.code] = p.default ?? ''; });
  return {
    modelId: null, modelName: '', algoType: algo, targetId: '', stateCond: 'HOLD',
    horizonDays: algo === 'ISOLATION' ? '' : (defs?.horizonDefault ?? 7),
    eventTypes: algo === 'ISOLATION' ? [] : ['PLC_ALARM'],
    features: ['DEV_MEAN', 'DEV_STD', 'DEV_SLOPE'], params, trainScope: emptyScope(defs),
    thresholds: { OBSERVE: '', CAUTION: '', WARNING: '' },
    description: '', useYn: 'Y',
  };
}

/** 학습 데이터 범위 — 방식에 맞는 값만 보낸다(서버는 맞지 않는 값을 거부). 비활성 칸은 보내지 않는다. */
function scopeBody(scope, algo) {
  const s = scope ?? {};
  const out = { train_window_type: s.train_window_type || 'all', min_train_rows: s.min_train_rows };
  if (out.train_window_type === 'recent_days') out.train_window_days = s.train_window_days;
  if (out.train_window_type === 'since_date') out.train_since_date = s.train_since_date;
  if (algo !== 'ISOLATION') {
    out.min_events = s.min_events;
    out.recency_weight = !!s.recency_weight;
    out.out_of_range_flag = !!s.out_of_range_flag;
    if (out.recency_weight) out.recency_half_life_days = s.recency_half_life_days;
  }
  return out;
}

/** 재학습이 필요한 영역(B 사건·C 지표·D 설정값·D-2 학습 범위)이 바뀌었는지 — 저장 전 확인 문구용 */
function retrainKey(form, algo) {
  const b = toBody(form, algo);
  return JSON.stringify([b.eventTypes, String(b.horizonDays ?? ''), [...b.features].sort(),
    Object.entries(b.params).map(([k, v]) => [k, String(v ?? '')]).sort(),
    Object.entries(b.trainScope).map(([k, v]) => [k, String(v ?? '')]).sort()]);
}

function toForm(m, algo, defs) {
  const f = emptyForm(algo, defs);
  const th = { OBSERVE: '', CAUTION: '', WARNING: '' };
  (m.thresholds ?? []).forEach((t) => {
    const v = algo === 'ISOLATION' ? t.score : t.prob;
    th[t.level] = v == null ? '' : String(v);
  });
  return {
    ...f, modelId: m.modelId, modelName: m.modelName, targetId: m.targetId, stateCond: m.stateCond,
    horizonDays: m.horizonDays ?? '', eventTypes: m.eventTypes ?? [], features: m.features ?? [],
    params: { ...f.params, ...(m.params ?? {}) }, thresholds: th,
    trainScope: Object.fromEntries(Object.entries({ ...f.trainScope, ...(m.trainScope ?? {}) })
      .map(([k, v]) => [k, v == null && f.trainScope[k] != null ? f.trainScope[k] : (v ?? '')])),
    description: m.description ?? '', useYn: m.useYn ?? 'Y',
  };
}

function toBody(form, algo) {
  const col = algo === 'ISOLATION' ? 'score' : 'prob';
  const params = {};
  Object.entries(form.params).forEach(([k, v]) => { params[k] = v; });
  return {
    modelId: form.modelId, modelName: form.modelName.trim(), algoType: algo, targetId: form.targetId,
    stateCond: form.stateCond, horizonDays: algo === 'ISOLATION' ? null : form.horizonDays,
    eventTypes: algo === 'ISOLATION' ? [] : form.eventTypes, features: form.features, params,
    trainScope: scopeBody(form.trainScope, algo),
    thresholds: LEVELS.map((lv) => ({ level: lv, [col]: form.thresholds[lv] === '' ? null : form.thresholds[lv] })),
    description: form.description, useYn: form.useYn,
  };
}

/** 화면에서 먼저 보는 검사(서버가 다시 검사한다) */
function checkForm(form, algo) {
  const e = {};
  if (!form.modelName.trim()) e.modelName = '모델명을 입력하세요.';
  else if (form.modelName.trim().length > 100) e.modelName = '모델명은 100자 이하로 입력하세요.';
  if (!form.targetId) e.targetId = '대상을 선택하세요.';
  if (!form.features.length) e.features = '사용 지표를 1개 이상 선택하세요.';
  if (algo !== 'ISOLATION') {
    if (!form.eventTypes.length) e.eventTypes = '사건 정의를 1개 이상 선택하세요.';
    const h = Number(form.horizonDays);
    if (!Number.isInteger(h) || h < 1 || h > 30) e.horizonDays = '예측 기간은 1~30일 사이의 정수여야 합니다.';
  }
  const s = form.trainScope ?? {};
  if (s.train_window_type === 'recent_days') {
    const d = Number(s.train_window_days);
    if (s.train_window_days === '' || s.train_window_days == null) e['trainScope.train_window_days'] = '최근 일수를 입력하세요.';
    else if (!Number.isInteger(d) || d < 7 || d > 3650) e['trainScope.train_window_days'] = '최근 일수는 7~3650 사이의 정수여야 합니다.';
  }
  if (s.train_window_type === 'since_date') {
    if (!s.train_since_date) e['trainScope.train_since_date'] = '기준일을 입력하세요.';
    else if (s.train_since_date > localToday()) e['trainScope.train_since_date'] = '기준일은 미래 날짜일 수 없습니다.';
  }
  if (algo !== 'ISOLATION' && s.recency_weight && (s.recency_half_life_days === '' || s.recency_half_life_days == null)) {
    e['trainScope.recency_half_life_days'] = '가중 반감기를 입력하세요.';
  }
  let prev = null;
  LEVELS.forEach((lv) => {
    const v = form.thresholds[lv];
    if (v === '' || v == null) return;
    const n = Number(v);
    const col = algo === 'ISOLATION' ? 'score' : 'prob';
    if (Number.isNaN(n)) { e[`thresholds.${lv}.${col}`] = '숫자로 입력하세요.'; return; }
    if (prev != null && n <= prev) e[`thresholds.${lv}.${col}`] = '앞 단계 기준보다 커야 합니다.';
    prev = n;
  });
  return e;
}

function localToday() {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

const fmtDtLocal = (s) => (s ? s.replace(' ', 'T').slice(0, 16) : '');

export default function AiModelPage({ algo }) {
  const info = ALGO_INFO[algo];
  const toast = useToast();
  const confirm = useConfirm();

  const [defs, setDefs] = useState(null);
  const [features, setFeatures] = useState([]);
  const [targets, setTargets] = useState([]);
  const [filters, setFilters] = useState({ target: '', useYn: '', q: '' });
  const [page, setPage] = useState(1);
  const [list, setList] = useState({ items: [], total: 0, page: 1, size: 20 });
  const [loading, setLoading] = useState(false);

  const [modal, setModal] = useState(null);      // null | 'add' | 'edit'
  const [form, setForm] = useState(() => emptyForm(algo, null));
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);
  const [extra, setExtra] = useState({ versions: [], audits: [], status: null });
  const [originKey, setOriginKey] = useState(null);  // 수정 화면을 열 때의 B·C·D·D-2 값 — 바뀌면 "재학습 필요" 확인

  const [helpOpen, setHelpOpen] = useState(false);
  const [dg, setDg] = useState({ code: null, pinned: false });  // 지표 설명 그림 — 올리면 보이고, 누르면 고정(2026-12-22)
  useEffect(() => { setDg({ code: null, pinned: false }); }, [modal]);   // 창을 닫거나 다시 열면 그림도 닫는다
  /** 그림 위치 — 표 칸이 넘침을 자르므로 화면 위 고정 층으로 띄운다(칸 바로 아래, 아래가 모자라면 위) */
  const dgAt = (el, code, pinned) => {
    const r = el.getBoundingClientRect();
    const w = 560; const h = 360;
    const x = Math.max(8, Math.min(r.left, window.innerWidth - w - 8));
    const y = r.bottom + h + 8 > window.innerHeight ? Math.max(8, r.top - h - 4) : r.bottom + 2;
    return { code, pinned, x, y };
  };
  const [testFor, setTestFor] = useState(null);  // 테스트할 모델 본문(저장 전 폼 값 또는 목록 행)

  const load = useStableCallback(async (p = page) => {
    setLoading(true);
    try {
      const data = await aiModelApi.list({ algo, target: filters.target, useYn: filters.useYn, q: filters.q, page: p, size: 20 });
      setList(data ?? { items: [], total: 0, page: p, size: 20 });
      setPage(p);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setLoading(false);
    }
  });

  useEffect(() => {
    load(1);
    Promise.all([aiModelApi.defaults(algo), aiModelApi.features(), aiModelApi.targets()])
      .then(([d, f, t]) => { setDefs(d); setFeatures(f?.items ?? []); setTargets(t?.items ?? []); })
      .catch((e) => toast.error(getErrorMessage(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [algo]);

  // ===== 등록/수정 =====
  const openAdd = () => {
    setForm(emptyForm(algo, defs));
    setErrors({});
    setExtra({ versions: [], audits: [], status: null });
    setOriginKey(null);
    setModal('add');
  };

  const openEdit = useStableCallback(async (row) => {
    try {
      const [d, v] = await Promise.all([aiModelApi.detail(row.modelId), aiModelApi.versions(row.modelId)]);
      const f = toForm(d.model, algo, defs);
      setForm(f);
      setOriginKey(retrainKey(f, algo));
      setExtra({ versions: v?.items ?? [], audits: d.audits ?? [], status: d.model.statusName });
      setErrors({});
      setModal('edit');
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });

  const setField = (name, value) => {
    setForm((f) => ({ ...f, [name]: value }));
    setErrors((e) => ({ ...e, [name]: undefined }));
  };
  const setParam = (code, value) => {
    setForm((f) => ({ ...f, params: { ...f.params, [code]: value } }));
    setErrors((e) => ({ ...e, [`params.${code}`]: undefined }));
  };
  const setScope = (code, value) => {
    setForm((f) => ({ ...f, trainScope: { ...f.trainScope, [code]: value } }));
    setErrors((e) => ({ ...e, [`trainScope.${code}`]: undefined }));
  };
  const setTh = (lv, value) => {
    setForm((f) => ({ ...f, thresholds: { ...f.thresholds, [lv]: value } }));
    setErrors((e) => ({ ...e, [`thresholds.${lv}.score`]: undefined, [`thresholds.${lv}.prob`]: undefined }));
  };
  const toggleIn = (name, code) => {
    setForm((f) => ({ ...f, [name]: f[name].includes(code) ? f[name].filter((x) => x !== code) : [...f[name], code] }));
    setErrors((e) => ({ ...e, [name]: undefined }));
  };

  const save = async () => {
    const e = checkForm(form, algo);
    setErrors(e);
    if (Object.keys(e).length) { toast.error('입력값을 확인하세요.'); return; }
    const retrain = modal === 'edit' && originKey !== null && retrainKey(form, algo) !== originKey;
    const msg = modal === 'add' ? `[${form.modelName.trim()}] 모델을 등록하시겠습니까?`
      : (retrain ? '설정을 바꾸면 재학습이 필요합니다. 저장할까요?' : `[${form.modelName.trim()}] 모델을 저장하시겠습니까?`);
    if (!(await confirm(msg))) return;
    setSaving(true);
    try {
      const r = await aiModelApi.save(toBody(form, algo));
      toast.success(r.created ? '등록되었습니다.' : (r.model?.retrained ? '저장되었습니다. 지표·설정값·학습 범위가 바뀌어 상태가 "재학습 필요"로 바뀌었습니다.' : '저장되었습니다.'));
      setModal(null);
      load(r.created ? 1 : page);
    } catch (err) {
      const f = err?.data?.fields;
      if (f) setErrors(f);
      toast.error(getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const remove = useStableCallback(async (row) => {
    if (!(await confirm({ title: '삭제', message: `[${row.modelName}] 모델을 삭제하시겠습니까?\n목록에서 사라지며 변경 이력은 남습니다.`, confirmText: '삭제', danger: true }))) return;
    try {
      await aiModelApi.remove(row.modelId);
      toast.success('삭제되었습니다.');
      load(page);
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });

  const testRow = useStableCallback(async (row) => {
    try {
      const d = await aiModelApi.detail(row.modelId);
      setTestFor(toBody(toForm(d.model, algo, defs), algo));
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });

  // ===== 목록 =====
  const columns = useMemo(() => [
    { title: 'No', field: 'no', width: 64, hozAlign: 'center', headerSort: false },
    { title: '모델명', field: 'modelName', minWidth: 180, formatter: gridFormatters.bold },
    { title: '대상', field: 'targetName', width: 180 },
    { title: '비교 상태', field: 'stateName', width: 90, hozAlign: 'center' },
    { title: '운영 버전', field: 'activeVersion', width: 90, hozAlign: 'center', formatter: (c) => (c.getValue() ? `v${c.getValue()}` : '없음') },
    { title: '상태', field: 'statusName', width: 100, hozAlign: 'center' },
    { title: '사용', field: 'useYn', width: 80, hozAlign: 'center', formatter: gridFormatters.useYn, formatterParams: { labels: ['사용', '미사용'] } },
    { title: '수정일', field: 'updatedAt', width: 150, hozAlign: 'center' },
    { title: '수정자', field: 'updatedBy', width: 90, hozAlign: 'center' },
    {
      title: '관리', width: 200, hozAlign: 'center', headerSort: false,
      formatter: gridFormatters.actions(() => [
        { label: '수정', onClick: openEdit },
        { label: '테스트', onClick: testRow },
        { label: '삭제', variant: 'red', onClick: remove },
      ]),
    },
  ], [openEdit, testRow, remove]);

  const filterFields = [
    { name: 'target', label: '대상', type: 'select', width: 200,
      options: [{ value: '', label: '전체' }, ...targets.map((t) => ({ value: t.targetId, label: t.label }))] },
    { name: 'useYn', label: '사용 여부', type: 'select', options: [{ value: '', label: '전체' }, { value: 'Y', label: '사용' }, { value: 'N', label: '미사용' }] },
    { name: 'q', label: '모델명', placeholder: '모델명 검색', width: 220 },
  ];
  const pages = Math.max(1, Math.ceil((list.total || 0) / (list.size || 20)));
  const isIso = algo === 'ISOLATION';
  const thCol = isIso ? 'score' : 'prob';
  const byTarget = useMemo(() => {
    const g = {};
    targets.forEach((t) => { (g[t.facName] = g[t.facName] || []).push(t); });
    return g;
  }, [targets]);

  // 조회 줄 위 설명 — 회색 머리말 대신 검정 글씨로 잘 보이게(2026-12-21 사용자 요청)
  const intro = (
    <div className="aim-intro">
      <div className="aim-intro-title">{info.name} <span>{info.eng}</span></div>
      <div className="aim-intro-row"><b>무엇을</b><span>{info.summary}</span></div>
      <div className="aim-intro-row"><b>언제</b><span>{ALGO_USE[algo]}</span></div>
      <div className="aim-intro-row"><b>흐름</b><span>{info.flow.map((t, i) => `${i + 1}. ${t}`).join('  →  ')}</span></div>
      <div className="aim-intro-row"><b>정지 시간</b><span>{STOP_HELP}</span></div>
    </div>
  );

  return (
    <Page>
      <PageHeader
        actions={(
          <>
            <button type="button" className="ui-btn" onClick={() => setHelpOpen(true)} title="설명과 흐름">? 자세히</button>
            <button type="button" className="ui-btn" onClick={() => load(page)}><IconRefresh size={15} />새로고침</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={openAdd}><IconPlus size={15} />모델 등록</button>
          </>
        )}
      />

      <FilterBar
        intro={intro}
        fields={filterFields}
        values={filters}
        onChange={(name, v) => setFilters((f) => ({ ...f, [name]: v }))}
        onSearch={() => load(1)}
      />

      <Panel title={`${info.name} 목록`} count={list.total}>
        <DataGrid columns={columns} data={list.items} loading={loading} onRowDblClick={openEdit} />
        {list.total > 0 && (
          <div className="aim-pager">
            <button type="button" className="ui-btn ui-btn-sm" disabled={page <= 1} onClick={() => load(page - 1)}>이전</button>
            <span>{page} / {pages}</span>
            <button type="button" className="ui-btn ui-btn-sm" disabled={page >= pages} onClick={() => load(page + 1)}>다음</button>
          </div>
        )}
      </Panel>

      {/* ===== 등록/수정 — 왼쪽 구역 이름·설명, 오른쪽 입력 ===== */}
      <Modal
        open={modal !== null}
        title={modal === 'add' ? `${info.name} 등록` : `${info.name} 수정`}
        onClose={() => setModal(null)}
        busy={saving}
        width={1180}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => {
              const e = checkForm(form, algo);
              const need = ['targetId', 'features'].filter((k) => e[k]);
              if (need.length) { setErrors(e); toast.error('대상과 지표를 먼저 고르세요.'); return; }
              setTestFor(toBody(form, algo));
            }}>테스트 실행</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={saving}>{saving ? '저장 중…' : '저장'}</button>
          </>
        )}
      >
        <div className="aim-form">
          <Block title="기본 정보" desc={modal === 'edit' && extra.status ? `현재 상태: ${extra.status}` : `${info.name} (${info.eng})`}>
            <div className="aim-grid2">
              <FormField label="모델명" required error={errors.modelName}>
                <input value={form.modelName} maxLength={100} onChange={(e) => setField('modelName', e.target.value)} placeholder="예) 메쉬 Q1 유지 구간" />
              </FormField>
              <FormField label="대상(온도 존)" required error={errors.targetId}>
                <select value={form.targetId} onChange={(e) => setField('targetId', e.target.value)}>
                  <option value="">선택</option>
                  {Object.entries(byTarget).map(([fac, ts]) => (
                    <optgroup key={fac} label={fac}>
                      {ts.map((t) => <option key={t.targetId} value={t.targetId}>{t.name}</option>)}
                    </optgroup>
                  ))}
                </select>
              </FormField>
              <FormField label="비교 상태" error={errors.stateCond} hint="한 시간 동안 설정값 변화로 나눔(±2℃ 이내 = 유지). 정지 시간은 자동으로 뺌">
                <select value={form.stateCond} onChange={(e) => setField('stateCond', e.target.value)}>
                  {(defs?.states ?? []).map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}
                </select>
              </FormField>
              <FormField label="사용 여부" hint="사용 여부·알림 기준은 바로 적용(재학습 불필요)">
                <select value={form.useYn} onChange={(e) => setField('useYn', e.target.value)}>
                  <option value="Y">사용</option>
                  <option value="N">미사용</option>
                </select>
              </FormField>
            </div>
            <FormField label="설명" error={errors.description}>
              <input value={form.description} maxLength={500} onChange={(e) => setField('description', e.target.value)} />
            </FormField>
          </Block>

          {!isIso && (
            <Block title="사건 정의" desc="무엇을 고장(사건)으로 볼지, 며칠 앞을 예측할지">
              <div className="aim-grid2">
                <FormField label="사건 정의" required error={errors.eventTypes}>
                  <div className="aim-checks">
                    {(defs?.eventTypes ?? []).map((ev) => (
                      <label key={ev.code} className={ev.available ? '' : 'is-off'}>
                        <input type="checkbox" disabled={!ev.available} checked={form.eventTypes.includes(ev.code)} onChange={() => toggleIn('eventTypes', ev.code)} />
                        {ev.name}{!ev.available && ' (기록 없음)'}
                      </label>
                    ))}
                  </div>
                </FormField>
                <FormField label="예측 기간(일)" required error={errors.horizonDays} hint="1~30일">
                  <input type="number" min={1} max={30} value={form.horizonDays} onChange={(e) => setField('horizonDays', e.target.value)} />
                </FormField>
              </div>
              <div className="aim-note">{LABEL_HELP} 랜덤과 부스팅은 확정된 사건 기록이 충분히 쌓인 뒤에 학습할 수 있습니다.</div>
            </Block>
          )}

          <Block title="사용 지표" desc="한 시간마다 계산해 모델에 넣는 값. 집계 구간·방식은 지표 정의에서 정합니다(읽기 전용). 모두 그 시간 이전 기록만 씁니다">
            <table className="ui-grid-table aim-table aim-ftable">
              <thead><tr><th style={{ width: 44 }}>사용</th><th style={{ width: 170 }}>지표</th><th>설명</th><th style={{ width: 72 }}>수집 상태</th><th style={{ width: 72 }}>집계 구간</th><th style={{ width: 108 }}>집계 방식</th></tr></thead>
              <tbody>
                {features.map((f) => (
                  <tr key={f.code} className={f.collected ? '' : 'is-off'} onClick={() => f.collected && toggleIn('features', f.code)}>
                    <td className="c"><input type="checkbox" disabled={!f.collected} checked={form.features.includes(f.code)}
                      onClick={(e) => e.stopPropagation()} onChange={() => toggleIn('features', f.code)} /></td>
                    <td><b>{f.name}</b></td>
                    <td className="aim-fdesc"
                      onMouseEnter={(e) => { const el = e.currentTarget; setDg((d) => (d.pinned || !DIAGRAMS[f.code] ? d : dgAt(el, f.code, false))); }}
                      onMouseLeave={() => setDg((d) => (d.pinned ? d : { code: null, pinned: false }))}
                      onClick={(e) => {
                        if (!DIAGRAMS[f.code]) return;
                        e.stopPropagation();
                        const el = e.currentTarget;
                        setDg((d) => (d.code === f.code && d.pinned ? { code: null, pinned: false } : dgAt(el, f.code, true)));
                      }}>
                      {DIAGRAMS[f.code] && <span className="aim-fdesc-hint">그림</span>}
                      <span className={DIAGRAMS[f.code] ? 'aim-fdesc-t' : ''}>{FEATURE_HELP[f.code] || f.description || ''}</span>
                    </td>
                    <td className="c">{f.collected ? '수집 중' : '미수집'}</td>
                    <td className="c">{f.aggWindowName || '-'}</td>
                    <td className="c">{f.aggMethodName || '-'}{f.decayHalfLifeHr ? ` (${f.decayHalfLifeHr}h)` : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {errors.features && <div className="ui-form-error">{errors.features}</div>}
            {dg.code && createPortal(
              <div className="aim-dg-pop" style={{ left: dg.x, top: dg.y }} onClick={(e) => e.stopPropagation()}>
                <AiFeatureDiagram code={dg.code} name={features.find((x) => x.code === dg.code)?.name ?? dg.code} />
                {dg.pinned && (
                  <div className="aim-dg-close">
                    <button type="button" className="ui-btn ui-btn-sm" onClick={() => setDg({ code: null, pinned: false })}>닫기</button>
                  </div>
                )}
              </div>,
              document.body,
            )}
          </Block>

          <Block title="설정값" desc="알고리즘 계산 방법. 바꾸면 재학습이 필요합니다">
            <table className="aim-ptable">
              <tbody>
                {(defs?.params ?? []).map((p) => (
                  <tr key={p.code} className={errors[`params.${p.code}`] ? 'has-error' : ''}>
                    <th>{p.label}</th>
                    <td className="aim-ptable-in">
                      {p.type === 'bool' ? (
                        <select value={form.params[p.code] ? 'Y' : 'N'} onChange={(e) => setParam(p.code, e.target.value === 'Y')}>
                          <option value="Y">사용</option><option value="N">미사용</option>
                        </select>
                      ) : p.type === 'choice' ? (
                        <select value={form.params[p.code] ?? ''} onChange={(e) => setParam(p.code, e.target.value)}>
                          {(p.choices ?? []).map((c) => <option key={c} value={c}>{c}</option>)}
                        </select>
                      ) : (
                        <input type="number" step={p.type === 'float' ? 'any' : 1} value={form.params[p.code] ?? ''}
                          placeholder={p.type === 'int_or_none' ? '비우면 제한 없음' : ''}
                          onChange={(e) => setParam(p.code, e.target.value)} />
                      )}
                      {errors[`params.${p.code}`] && <div className="ui-form-error">{errors[`params.${p.code}`]}</div>}
                    </td>
                    <td>{p.help}{p.min != null ? ` (${p.min}~${p.max})` : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Block>

          <Block title="학습 데이터 범위" desc={SCOPE_HELP}>
            <table className="aim-ptable">
              <tbody>
                {(defs?.trainScope ?? []).map((p) => {
                  const s = form.trainScope ?? {};
                  const off = (p.code === 'train_window_days' && s.train_window_type !== 'recent_days')
                    || (p.code === 'train_since_date' && s.train_window_type !== 'since_date')
                    || (p.code === 'recency_half_life_days' && !s.recency_weight);
                  const err = errors[`trainScope.${p.code}`];
                  return (
                    <tr key={p.code} className={(err ? 'has-error ' : '') + (off ? 'is-off' : '')}>
                      <th>{p.label}</th>
                      <td className="aim-ptable-in">
                        {p.type === 'bool' ? (
                          <select value={s[p.code] ? 'Y' : 'N'} onChange={(e) => setScope(p.code, e.target.value === 'Y')}>
                            <option value="Y">사용</option><option value="N">미사용</option>
                          </select>
                        ) : p.type === 'choice' ? (
                          <select value={s[p.code] || 'all'} onChange={(e) => setScope(p.code, e.target.value)}>
                            {(p.choices ?? []).map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
                          </select>
                        ) : p.type === 'date' ? (
                          <input type="date" disabled={off} max={localToday()} value={off ? '' : (s[p.code] ?? '')}
                            onChange={(e) => setScope(p.code, e.target.value)} />
                        ) : (
                          <input type="number" step={1} disabled={off} value={off ? '' : (s[p.code] ?? '')}
                            onChange={(e) => setScope(p.code, e.target.value)} />
                        )}
                        {err && <div className="ui-form-error">{err}</div>}
                      </td>
                      <td>{p.help}{p.min != null ? ` (${p.min}~${p.max})` : ''}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </Block>

          <Block title="알림 기준" desc={isIso ? '격리 점수(0~1)가 이 값 이상이면 그 단계' : '고장 확률(%)이 이 값 이상이면 그 단계'}>
            <div className="aim-grid3">
              {LEVELS.map((lv, i) => (
                <FormField key={lv} label={LEVEL_NAME[lv]} error={errors[`thresholds.${lv}.${thCol}`]}
                  hint={`예) ${defs?.thresholdExample?.[i] ?? ''} · 비우면 안 씀`}>
                  <input type="number" step="any" value={form.thresholds[lv]} onChange={(e) => setTh(lv, e.target.value)} />
                </FormField>
              ))}
            </div>
          </Block>

          {modal === 'edit' && (
            <Block title="이력" desc="학습 버전과 최근 변경">
              {extra.versions.length === 0 ? <div className="aim-empty">학습한 버전이 없습니다. (학습·버전 생성은 다음 단계)</div> : (
                <table className="ui-grid-table aim-table">
                  <thead><tr><th>버전</th><th>학습 기간</th><th>검증 기간</th><th>주당 오경보</th><th>놓친 사건</th><th>상태</th></tr></thead>
                  <tbody>{extra.versions.map((v) => (
                    <tr key={v.versionNo}><td>v{v.versionNo}</td><td>{v.trainFrom} ~ {v.trainTo}</td><td>{v.validFrom} ~ {v.validTo}</td>
                      <td>{v.falseAlarmPerWeek ?? '-'}</td><td>{v.missedEvents ?? '-'}</td><td>{v.statusName}</td></tr>
                  ))}</tbody>
                </table>
              )}
              {extra.audits.length > 0 && (
                <table className="ui-grid-table aim-table" style={{ marginTop: 8 }}>
                  <thead><tr><th style={{ width: 150 }}>일시</th><th style={{ width: 70 }}>구분</th><th style={{ width: 80 }}>사용자</th><th>내용</th></tr></thead>
                  <tbody>{extra.audits.map((a, i) => (
                    <tr key={i}><td>{a.changedAt}</td><td>{({ CREATE: '등록', UPDATE: '수정', DELETE: '삭제' })[a.action] || a.action}</td><td>{a.changedBy}</td>
                      <td className="aim-audit">{a.summary}</td></tr>
                  ))}</tbody>
                </table>
              )}
            </Block>
          )}
        </div>
      </Modal>

      <HelpModal open={helpOpen} algo={algo} onClose={() => setHelpOpen(false)} />
      {testFor && <TestModal algo={algo} body={testFor} targets={targets} features={features} onClose={() => setTestFor(null)} />}
    </Page>
  );
}

/** 모달 안 한 구역 — 왼쪽 이름·설명, 오른쪽 입력 */
function Block({ title, desc, children }) {
  return (
    <section className="aim-block">
      <div className="aim-block-head"><b>{title}</b>{desc && <p>{desc}</p>}</div>
      <div className="aim-block-body">{children}</div>
    </section>
  );
}

// =============================================================
// [?] 도움말
// =============================================================
function HelpModal({ open, algo, onClose }) {
  const info = ALGO_INFO[algo];
  return (
    <Modal open={open} title={`${info.name} (${info.eng}) — 설명과 흐름`} onClose={onClose} width={680}>
      <div className="aim-help">
        <p className="aim-help-sum">{info.summary}</p>
        <div className="aim-sec">어떻게 판단하나요</div>
        <ul>{info.how.map((t, i) => <li key={i}>{t}</li>)}</ul>
        <div className="aim-sec">흐름</div>
        <ol className="aim-flow">{info.flow.map((t, i) => <li key={i}>{t}</li>)}</ol>
        <div className="aim-sec">정지 시간</div>
        <p className="aim-help-p">{STOP_HELP} 정지 중의 0 값을 학습에 넣으면 0도 정상으로 배워 진짜 고장을 놓치게 됩니다.</p>
        <div className="aim-sec">테스트 실행 결과 읽기 (지표별)</div>
        <table className="ui-grid-table aim-table">
          <tbody>{RESULT_HELP.map(([k, v]) => <tr key={k}><th style={{ width: 110 }}>{k}</th><td>{v}</td></tr>)}</tbody>
        </table>
        <p className="aim-help-p">
          {algo === 'ISOLATION'
            ? '격리 모델은 정답(사건) 없이 학습합니다. 알람 난 시간에 점수가 높았는지는 참고로만 보여 줍니다.'
            : '테스트에서는 "사건 판정 구간(시간)" 안에 PLC 알람이 "최소 알람 수" 이상 나면 사건으로 봅니다. 지금 알람 기록이 거의 매시간 있어 최소 알람 수를 비우면 사건 비율이 40%에 가깝게 자동으로 고릅니다.'}
          {' '}지금 수집기 값은 시뮬레이터 값이고 이력이 짧아 결과는 기능 확인용입니다.
        </p>
      </div>
    </Modal>
  );
}

// =============================================================
// 테스트 실행
// =============================================================
function TestModal({ algo, body, targets, features, onClose }) {
  const toast = useToast();
  const isIso = algo === 'ISOLATION';
  const [period, setPeriod] = useState(null);
  const [errors, setErrors] = useState({});
  const [running, setRunning] = useState(false);
  const [res, setRes] = useState(null);
  const target = targets.find((t) => t.targetId === body.targetId);
  const fname = Object.fromEntries(features.map((f) => [f.code, f.name]));

  useEffect(() => {
    const empty = { trainFrom: '', trainTo: '', testFrom: '', testTo: '', labelHours: 1, minAlarms: '', restartHours: 2 };
    aiModelApi.testPeriods(body.targetId)
      .then((p) => setPeriod({ trainFrom: fmtDtLocal(p.trainFrom), trainTo: fmtDtLocal(p.trainTo), testFrom: fmtDtLocal(p.testFrom),
        testTo: fmtDtLocal(p.testTo), labelHours: p.labelHours ?? 1, minAlarms: p.minAlarms ?? '', restartHours: p.restartHours ?? 2 }))
      .catch((e) => { toast.error(getErrorMessage(e)); setPeriod(empty); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [body.targetId]);

  const setP = (k, v) => { setPeriod((p) => ({ ...p, [k]: v })); setErrors((e) => ({ ...e, [`test.${k}`]: undefined })); };

  const run = async () => {
    setRunning(true);
    setErrors({});
    try {
      const r = await aiModelApi.test({ ...body, test: period });
      setRes(r.result);
    } catch (e) {
      setRes(null);
      if (e?.data?.fields) setErrors(e.data.fields);
      toast.error(getErrorMessage(e));
    } finally {
      setRunning(false);
    }
  };

  const unit = isIso ? '' : '%';
  const fieldErr = (k) => errors[`test.${k}`];
  const otherErrs = Object.entries(errors).filter(([k]) => !k.startsWith('test.'));
  const stateName = ({ HOLD: '유지', RISE: '승온', FALL: '강온' })[body.stateCond];

  return (
    <Modal open title={`테스트 실행 — ${ALGO_INFO[algo].name}`} onClose={onClose} busy={running} width={1080}>
      <div className="aim-test">
        {/* ① 조건 */}
        <table className="aim-cond">
          <tbody>
            <tr>
              <th>대상</th><td>{target?.label ?? body.targetId}</td>
              <th>비교 상태</th><td>{stateName}</td>
              <th>지표</th><td>{body.features.map((f) => fname[f] || f).join(', ')}</td>
            </tr>
          </tbody>
        </table>
        {otherErrs.length > 0 && <div className="aim-err-box">{otherErrs.map(([k, v]) => <div key={k}>{v}</div>)}</div>}

        {/* ② 기간·옵션 */}
        {period && (
          <div className="aim-period">
            <RangeField label="학습 기간" from={period.trainFrom} to={period.trainTo}
              onFrom={(v) => setP('trainFrom', v)} onTo={(v) => setP('trainTo', v)} errFrom={fieldErr('trainFrom')} errTo={fieldErr('trainTo')} />
            <RangeField label="테스트 기간" from={period.testFrom} to={period.testTo}
              onFrom={(v) => setP('testFrom', v)} onTo={(v) => setP('testTo', v)} errFrom={fieldErr('testFrom')} errTo={fieldErr('testTo')} />
            <div className="aim-opts">
              <OptField label="재가동 후 제외" suffix="시간" hint="0~24" error={fieldErr('restartHours')}>
                <input type="number" min={0} max={24} value={period.restartHours} onChange={(e) => setP('restartHours', e.target.value)} />
              </OptField>
              {!isIso && (
                <>
                  <OptField label="사건 판정 구간" suffix="시간" hint="그 시간 뒤 몇 시간 안" error={fieldErr('labelHours')}>
                    <input type="number" min={1} max={168} value={period.labelHours} onChange={(e) => setP('labelHours', e.target.value)} />
                  </OptField>
                  <OptField label="최소 알람 수" suffix="건" hint="비우면 자동" error={fieldErr('minAlarms')}>
                    <input type="number" min={1} max={50} value={period.minAlarms} onChange={(e) => setP('minAlarms', e.target.value)} />
                  </OptField>
                </>
              )}
              <button type="button" className="ui-btn ui-btn-primary aim-run" onClick={run} disabled={running}>{running ? '계산 중…' : '실행'}</button>
            </div>
            <div className="aim-period-note">{STOP_HELP} 저장하지 않습니다(버전·상태 변화 없음).</div>
          </div>
        )}

        {/* ③ 결과 */}
        {res && (
          <>
            {res.warnings?.length > 0 && <div className="aim-warn">{res.warnings.map((w, i) => <div key={i}>{w}</div>)}</div>}
            <div className="aim-latest">
              <span>마지막 계산 시간 {res.latest.t}</span>
              <b>{ALGO_INFO[algo].valueName} {res.latest.value}{unit}</b>
              <span className="ui-badge aim-lv">{res.latest.levelName}</span>
              {res.nowExcluded && <span className="ui-badge aim-lv">지금 {res.nowExcluded.kind === 'STOP' ? `정지 중(${res.nowExcluded.by})` : '재가동 직후'} — 판정 안 함</span>}
              <span className="aim-latest-th">기준: {res.thresholds.map((t) => `${t.name} ${t.value}${unit}`).join(' · ')}{res.exampleThresholds ? ' (예시)' : ''} · 계산 {res.elapsedMs}ms</span>
            </div>
            <Metrics m={res.metrics} isIso={isIso} />
            <ScoreChart res={res} isIso={isIso} />
            <div className="aim-sec">지표별 예상 결과</div>
            <table className="ui-grid-table aim-table aim-feat">
              <thead>
                <tr>
                  <th rowSpan={2}>지표</th><th colSpan={3}>지표 값</th><th colSpan={3}>결과에 준 영향</th><th colSpan={3}>이 지표만 보았을 때</th>
                </tr>
                <tr>
                  <th>최신값</th><th>정상 범위(5~95%)</th><th>벗어남</th>
                  <th>최신</th><th>비율</th><th>평균</th>
                  <th>{ALGO_INFO[algo].valueName}</th><th>단계</th><th>알림 시간</th>
                </tr>
              </thead>
              <tbody>
                {res.features.map((f) => (
                  <tr key={f.code}>
                    <td title={FEATURE_HELP[f.code] || ''}>{f.name}</td>
                    <td className="num">{f.latest}{f.unit && ` ${f.unit}`}</td>
                    <td className="num">{f.p5} ~ {f.p95}</td>
                    <td className="num">{f.inRange ? '범위 안' : `${f.deviation > 0 ? '+' : ''}${f.deviation}`}</td>
                    <td className="num">{f.effect > 0 ? '+' : ''}{f.effect}{unit}</td>
                    <td className="num">{f.effectShare}%</td>
                    <td className="num">{f.importance}%</td>
                    <td className="num">{f.single}{unit}</td>
                    <td>{LEVEL_NAME[f.singleLevel] || '정상'}</td>
                    <td className="num">{f.singleAlertHours} / {res.metrics.testHours}시간</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="aim-help-p">{res.notice}</p>
          </>
        )}
      </div>
    </Modal>
  );
}

function RangeField({ label, from, to, onFrom, onTo, errFrom, errTo }) {
  return (
    <div className={`aim-range${errFrom || errTo ? ' has-error' : ''}`}>
      <b>{label}</b>
      <input type="datetime-local" value={from} onChange={(e) => onFrom(e.target.value)} />
      <span>~</span>
      <input type="datetime-local" value={to} onChange={(e) => onTo(e.target.value)} />
      {(errFrom || errTo) && <div className="ui-form-error">{errFrom || errTo}</div>}
    </div>
  );
}

function OptField({ label, suffix, hint, error, children }) {
  return (
    <div className={`aim-opt${error ? ' has-error' : ''}`}>
      <b>{label}</b>
      <div className="aim-opt-in">{children}<span>{suffix}</span></div>
      {error ? <div className="ui-form-error">{error}</div> : <div className="aim-opt-hint">{hint}</div>}
    </div>
  );
}

function Metrics({ m, isIso }) {
  const items = [
    ['학습 / 테스트', `${m.trainHours}시간 / ${m.testHours}시간`],
    ['뺀 시간(정지·재가동 직후)', `학습 ${m.stopHoursTrain ?? 0}·${m.restartHoursTrain ?? 0} / 테스트 ${m.stopHoursTest ?? 0}·${m.restartHoursTest ?? 0}`],
    ['알림 걸린 시간', `${m.alertHours}시간 (주당 ${m.alertsPerWeek})`],
    ['단계별', LEVELS.map((lv) => `${LEVEL_NAME[lv]} ${m.levelHours?.[lv] ?? 0}`).join(' · ')],
  ];
  if (isIso) {
    items.push(['알람 난 시간', `${m.alarmHoursTest}시간 중 알림 ${m.alarmHoursFlagged}시간 (참고)`]);
  } else {
    items.push(['사건 기준', `${m.labelHours}시간 안 알람 ${m.minAlarms}건 이상${m.minAlarmsAuto ? ' (자동)' : ''}`]);
    items.push(['학습 사건 비율', `${m.trainEventRate}%`]);
    items.push(['테스트 사건 시간', `${m.testEventHours}시간 — 적중 ${m.hit} · 놓침 ${m.missed}`]);
    items.push(['적중률 / 정확도', `${m.recall ?? '-'}% / ${m.precision ?? '-'}%`]);
    if (m.auc != null) items.push(['구분력(AUC)', `${m.auc} (0.5 = 구분 못 함, 1 = 완벽)`]);
    if (m.iterations) items.push(['반복 횟수', `${m.iterations}`]);
  }
  return (
    <div className="aim-metrics">
      {items.map(([k, v]) => <div key={k}><span>{k}</span><b>{v}</b></div>)}
    </div>
  );
}

/** 시간별 점수·확률 — 선 하나 + 기준선 + 알람 난 시간 + 정지·재가동 직후 회색 구간. 장식 없음 */
function ScoreChart({ res, isIso }) {
  const W = 1000, H = 240, L = 46, R = 70, T = 12, B = 34;
  const pts = useMemo(() => [
    ...res.timeline.map((p) => ({ ...p, ex: null })),
    ...(res.excluded ?? []).map((e) => ({ t: e.t, v: null, alarms: e.alarms, ex: e })),
  ].sort((a, b) => (a.t < b.t ? -1 : a.t > b.t ? 1 : 0)), [res]);
  if (!pts.length) return null;
  const vals = res.timeline.map((p) => p.v);
  const ths = res.thresholds.map((t) => t.value);
  let lo = isIso ? Math.min(0.3, ...vals) : 0;
  let hi = isIso ? Math.max(0.8, ...vals, ...ths) : 100;
  if (isIso) { lo = Math.floor(lo * 20) / 20; hi = Math.ceil(hi * 20) / 20; }
  const step = pts.length === 1 ? 0 : (W - L - R) / (pts.length - 1);
  const x = (i) => L + i * step;
  const y = (v) => T + (1 - (v - lo) / (hi - lo || 1)) * (H - T - B);
  const ticks = isIso ? [lo, (lo + hi) / 2, hi] : [0, 25, 50, 75, 100];
  const every = Math.max(1, Math.ceil(pts.length / 12));
  // 정지 구간에서 선을 끊는다
  let path = '';
  let pen = false;
  pts.forEach((p, i) => {
    if (p.v == null) { pen = false; return; }
    path += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.v).toFixed(1)} `;
    pen = true;
  });
  const band = Math.max(step, 3);
  return (
    <div className="aim-chart-wrap">
      <svg className="aim-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="시간별 결과">
        {pts.map((p, i) => (p.ex ? (
          <rect key={`x${i}`} x={x(i) - band / 2} y={T} width={band} height={H - T - B}
            fill={p.ex.kind === 'STOP' ? '#d5d9de' : '#eceef1'}>
            <title>{`${p.t}  ${p.ex.kind === 'STOP' ? `정지(${p.ex.by})` : '재가동 직후'} — 판정 안 함`}</title>
          </rect>
        ) : null))}
        {ticks.map((t) => (
          <g key={t}>
            <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="#e3e6ea" />
            <text x={L - 6} y={y(t) + 4} textAnchor="end" fontSize="11" fill="#333">{isIso ? t.toFixed(2) : `${t}%`}</text>
          </g>
        ))}
        {res.thresholds.map((t) => (
          <g key={t.level}>
            <line x1={L} x2={W - R} y1={y(t.value)} y2={y(t.value)} stroke={LEVEL_LINE[t.level]} strokeDasharray="5 4" />
            <text x={W - R + 6} y={y(t.value) + 4} fontSize="11" fill={LEVEL_LINE[t.level]}>{t.name} {t.value}</text>
          </g>
        ))}
        {pts.map((p, i) => (p.alarms > 0 ? <rect key={`a${i}`} x={x(i) - 2} y={H - B + 4} width="4" height={Math.min(10, 3 + p.alarms * 2)} fill="#6b7178" /> : null))}
        <path d={path} fill="none" stroke="#3f4a52" strokeWidth="1.6" />
        {pts.map((p, i) => (p.v == null ? null : (
          <circle key={i} cx={x(i)} cy={y(p.v)} r={p.level ? 3 : 2} fill={p.level ? LEVEL_LINE[p.level] : '#3f4a52'}>
            <title>{`${p.t}  ${p.v}${isIso ? '' : '%'}  ${LEVEL_NAME[p.level] || '정상'}  알람 ${p.alarms}건${p.label != null ? `  사건 ${p.label ? '예' : '아니오'}` : ''}`}</title>
          </circle>
        )))}
        {pts.map((p, i) => (i % every === 0 ? <text key={`t${i}`} x={x(i)} y={H - 4} textAnchor="middle" fontSize="10" fill="#333">{p.t.slice(5, 13)}</text> : null))}
        <text x={W - R + 6} y={H - B + 12} fontSize="10" fill="#333">알람 수</text>
      </svg>
      <div className="aim-legend">
        <span><i className="sw-line" />{ALGO_INFO[res.algo]?.valueName ?? '값'}</span>
        <span><i className="sw-stop" />정지(판정 안 함)</span>
        <span><i className="sw-rst" />재가동 직후(판정 안 함)</span>
        <span><i className="sw-alarm" />알람 난 시간</span>
      </div>
    </div>
  );
}
