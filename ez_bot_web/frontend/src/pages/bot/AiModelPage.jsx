import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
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
import { ADV_HELP, ALERT_COUNT_HELP, ALGO_INFO, ALGO_USE, CHECK_HELP, FEATURE_HELP, FEATURE_PICK, LABEL_HELP, OPER_HELP, RESULT_HELP, SCOPE_HELP, STOP_HELP, TH_GUIDE, TH_LATER, TEST_RESULT_HELP, TRAIN_HELP, USAGE_HELP, VALUE_HELP } from './aiModelHelp';
import { MarginInputs, ValueDefBlock, ValueFeatureBlock, ValueOperPanel, ValueStatusModal, ValueTestResult, ValueVersionTable, valueCheckText } from './AiValueParts';
import { HelpTip, LevelText } from './detCommon';
import AiFeatureDiagram, { DIAGRAMS } from './AiFeatureDiagram';
import { BoostTestResult, EventResultTable, TestHistory, eventSummary, expectText } from './AiBoostTest';
import AutoPickPanel from './AiAutoPick';
import ParamFeatureBlock, { facOfCode, paramFacility } from './AiParamFeatures';
import './DetPage.css';   // ? 도움말(HelpTip) 모양 — det- 로 시작하는 규칙만 있음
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

const LEVEL_NAME = { OBSERVE: '주의', CAUTION: '경고', WARNING: '심각' };
const LEVEL_LINE = { OBSERVE: '#8a8f94', CAUTION: '#b7791f', WARNING: '#b42318' };
const LEVELS = ['OBSERVE', 'CAUTION', 'WARNING'];
const EVENT_FEATS = ['DEV_MEAN', 'DEV_STD', 'DEV_SLOPE'];   // 문제 발생 예측 신규 기본 지표

function emptyScope(defs) {
  const s = {};
  (defs?.trainScope ?? []).forEach((p) => { s[p.code] = p.default ?? ''; });
  return s;
}

function emptyForm(algo, defs) {
  const params = {};
  (defs?.params ?? []).forEach((p) => { params[p.code] = p.default ?? ''; });
  return {
    modelId: null, modelName: '', algoType: algo, predKind: defs?.predKindDefault ?? 'EVENT', targetId: '', stateCond: 'HOLD',
    horizonDays: algo === 'ISOLATION' ? '' : (defs?.horizonDefault ?? 7),
    eventTypes: algo === 'ISOLATION' ? [] : ['PLC_ALARM'],
    // 12-31 부스팅 문제 발생 예측은 파라미터별 지표(대상 칸 없음) — 처음엔 비워 두고 설비를 보며 고른다
    features: algo === 'BOOSTING' ? [] : [...EVENT_FEATS], params, trainScope: emptyScope(defs),
    value: { measure: '' },   // 값 예측(12-29 파트 4) — 맞힐 값
    thresholds: { OBSERVE: '', CAUTION: '', WARNING: '' },
    // 운영 예측 알림 시작·해제(연속 시간, 12-28 후속 3) — 부스팅만
    alert: { persist: String(defs?.alertDefaults?.persist ?? 2), release: String(defs?.alertDefaults?.release ?? 3) },
    // 자동 추천에만 쓰는 항상 포함·항상 제외(12-29 후속 F3) — 부스팅만, 재학습 필요 아님
    autoPick: { include: [], exclude: [] },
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

/** 학습 데이터 범위 중 지금 방식에서 쓰지 않는 칸(화면에서 비활성, 보내지 않음) */
function scopeOff(code, s) {
  return (code === 'train_window_days' && s.train_window_type !== 'recent_days')
    || (code === 'train_since_date' && s.train_window_type !== 'since_date')
    || (code === 'recency_half_life_days' && !s.recency_weight);
}

/** 값이 기본값과 같은지 — 기본값은 서버 /defaults 한 곳만 기준(화면에 따로 복사해 두지 않음) */
function sameAsDefault(v, d, type) {
  if (type === 'bool') return !!v === !!d;
  const a = v == null ? '' : String(v).trim();
  const b = d == null ? '' : String(d);
  if (a === b) return true;
  return a !== '' && b !== '' && !Number.isNaN(Number(a)) && Number(a) === Number(b);
}

/** 고급 설정(설정값 + 학습 데이터 범위) 중 기본값과 다른 항목 수 (2026-12-28 통합 요청서 B-1) */
function advChanges(form, defs) {
  let n = 0;
  (defs?.params ?? []).forEach((p) => { if (!sameAsDefault(form.params[p.code], p.default, p.type)) n += 1; });
  const s = form.trainScope ?? {};
  (defs?.trainScope ?? []).forEach((p) => {
    if (scopeOff(p.code, s)) return;
    const v = p.type === 'choice' ? (s[p.code] || 'all') : s[p.code];
    if (!sameAsDefault(v, p.default, p.type)) n += 1;
  });
  return n;
}

const ADV_FIELD = (k) => k.startsWith('params.') || k.startsWith('trainScope.');

/** 재학습이 필요한 영역(B 사건·C 지표·D 설정값·D-2 학습 범위)이 바뀌었는지 — 저장 전 확인 문구용 */
function retrainKey(form, algo) {
  const b = toBody(form, algo);
  return JSON.stringify([b.eventTypes, String(b.horizonDays ?? ''), [...b.features].sort(), b.value ?? null,
    b.predKind === 'VALUE' ? b.targetId : null,
    Object.entries(b.params).map(([k, v]) => [k, String(v ?? '')]).sort(),
    Object.entries(b.trainScope).map(([k, v]) => [k, String(v ?? '')]).sort()]);
}

function toForm(m, algo, defs) {
  const f = emptyForm(algo, defs);
  const th = { OBSERVE: '', CAUTION: '', WARNING: '' };
  (m.thresholds ?? []).forEach((t) => {
    const v = m.predKind === 'VALUE' ? t.margin : (algo === 'ISOLATION' ? t.score : t.prob);
    th[t.level] = v == null ? '' : String(v);
  });
  return {
    ...f, modelId: m.modelId, modelName: m.modelName, predKind: m.predKind ?? 'EVENT', targetId: m.targetId, stateCond: m.stateCond,
    horizonDays: m.horizonDays ?? '', eventTypes: m.eventTypes ?? [], features: m.features ?? [],
    params: { ...f.params, ...(m.params ?? {}) }, thresholds: th,
    trainScope: Object.fromEntries(Object.entries({ ...f.trainScope, ...(m.trainScope ?? {}) })
      .map(([k, v]) => [k, v == null && f.trainScope[k] != null ? f.trainScope[k] : (v ?? '')])),
    alert: m.alert ? { persist: String(m.alert.persist), release: String(m.alert.release) } : f.alert,
    value: { measure: m.value?.measure ?? '' },
    autoPick: { include: m.autoPick?.include ?? [], exclude: m.autoPick?.exclude ?? [] },
    description: m.description ?? '', useYn: m.useYn ?? 'Y',
  };
}

function toBody(form, algo) {
  const col = algo === 'ISOLATION' ? 'score' : 'prob';
  const params = {};
  Object.entries(form.params).forEach(([k, v]) => { params[k] = v; });
  if (algo === 'BOOSTING' && form.predKind === 'VALUE') {
    // 값 예측 — 대상 = 제품 × 설비, 비교 상태·사건 정의·예측 기간 없음, 알림 기준 = 여유선(margin)
    return {
      modelId: form.modelId, modelName: form.modelName.trim(), algoType: algo, predKind: 'VALUE', targetId: form.targetId,
      value: { measure: form.value?.measure ?? '' }, stateCond: 'HOLD', horizonDays: null, eventTypes: [],
      features: form.features, params, trainScope: scopeBody(form.trainScope, algo),
      thresholds: LEVELS.map((lv) => ({ level: lv, margin: form.thresholds[lv] === '' ? null : form.thresholds[lv] })),
      autoPick: form.autoPick, description: form.description, useYn: form.useYn,
    };
  }
  return {
    modelId: form.modelId, modelName: form.modelName.trim(), algoType: algo, targetId: form.targetId,
    // 예측 종류(2026-12-28 통합 요청서 A) — 부스팅 화면에서만 고른다. 다른 알고리즘은 보내지 않음(서버 기본 = 문제 발생 예측)
    ...(algo === 'BOOSTING' ? { predKind: form.predKind, alert: form.alert, autoPick: form.autoPick } : {}),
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
  const isValue = algo === 'BOOSTING' && form.predKind === 'VALUE';
  const isParam = algo === 'BOOSTING' && !isValue;     // 12-31 대상 설비 = 체크한 지표의 설비
  if (!isParam && !form.targetId) e.targetId = '대상을 선택하세요.';
  if (!form.features.length) e.features = '사용 지표를 1개 이상 선택하십시오.';
  else if (isParam && paramFacility(form.features).mixed) e.features = '서로 다른 설비의 지표가 섞여 있습니다. 한 설비의 지표만 고르십시오.';
  if (isValue) {
    if (!form.targetId) e.targetId = '대상 제품을 선택하세요.';
    if (!form.value?.measure) e['value.measure'] = '맞힐 값을 선택하세요.';
  } else if (algo !== 'ISOLATION') {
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
    if (isValue) {   // 여유선: 0 이상, 주의 > 경고 > 심각
      if (Number.isNaN(n) || n < 0) { e[`thresholds.${lv}.margin`] = '0 이상의 숫자로 입력하세요.'; return; }
      if (prev != null && n >= prev) e[`thresholds.${lv}.margin`] = '앞 단계 여유선보다 작아야 합니다.';
      prev = n;
      return;
    }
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
  const [valueTargets, setValueTargets] = useState([]);    // 값 예측 대상(제품 × 설비)
  const [valueFeatures, setValueFeatures] = useState({});  // 설비별 배치 요약 지표
  const [paramFeats, setParamFeats] = useState([]);        // 12-31 설비별 파라미터 지표 [{facCode, facName, items}]
  const [pView, setPView] = useState('');                  // 12-31 "설비 보기" 필터(저장 안 함)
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
  // 부스팅 등록 화면(2026-12-28 통합 요청서 3단계 B) — 고급 설정 접기, 학습 가능 여부 점검
  const isBoost = algo === 'BOOSTING';
  const [advOpen, setAdvOpen] = useState(false);
  const [chk, setChk] = useState({ state: 'idle' });  // idle | need | busy | done | fail
  const chkSeq = useRef(0);
  // 학습·버전(4단계 C) — 고른 버전의 지표 사용 현황, 다시 예측 결과
  const [training, setTraining] = useState(false);
  const [selVer, setSelVer] = useState(null);
  const [pred, setPred] = useState(null);
  const [operKey, setOperKey] = useState(0);   // 운영 예측 칸 다시 읽기(12-28 후속 3)

  const [helpOpen, setHelpOpen] = useState(false);
  const [statusOpen, setStatusOpen] = useState(false);   // 값 예측 제품별 현황(12-29 파트 4 5c)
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
  const [testFor, setTestFor] = useState(null);  // 테스트할 모델 본문(저장 전 폼 값 또는 목록 행) — 격리·랜덤
  // 부스팅 테스트 실행(12-29 6단계 B) — 저장 학습과 같은 코드, 저장 안 함. 직전 결과(prev)와 나란히 비교, 창이 열려 있는 동안만
  const [bt, setBt] = useState({ busy: false, err: null, cur: null, prev: null });
  // 알림 기준 예상 결과에 쓰는 표 — 이력에서 고른 버전(없으면 최근 버전)의 저장된 표(ValidTable 과 같은 버전)
  const thVer = extra.versions?.find((x) => x.versionNo === selVer) ?? extra.versions?.[0];
  const thTable = thVer?.status !== 'NO_EVAL' ? thVer?.valid?.table : null;
  useEffect(() => { setBt({ busy: false, err: null, cur: null, prev: null }); }, [modal, form.predKind]);
  // 12-31 부스팅 문제 발생 예측 — 대상 설비는 체크한 지표에서(섞이면 비움 → 서버도 저장을 막음)
  const isParamMode = algo === 'BOOSTING' && form.predKind !== 'VALUE';
  const featKey = form.features.join(',');
  useEffect(() => {
    if (!isParamMode) return;
    const { fac } = paramFacility(form.features);
    setForm((f) => (f.targetId === (fac ?? '') ? f : { ...f, targetId: fac ?? '' }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isParamMode, featKey]);
  useEffect(() => {      // 창을 열면 설비 보기 = 고른 지표의 설비, 없으면 첫 설비
    if (!modal) return;
    const fac = form.features.map(facOfCode).find(Boolean);
    setPView(fac || paramFeats[0]?.facCode || '');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [modal, paramFeats]);
  // 자동 추천 지표(12-29 후속 F2) — 저장 안 함. 창·예측 종류·대상이 바뀌면 지운다
  const [ap, setAp] = useState({ busy: false, err: null, res: null, at: '' });
  useEffect(() => { setAp({ busy: false, err: null, res: null, at: '' }); }, [modal, form.predKind, form.targetId]);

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
      .then(([d, f, t]) => {
        setDefs(d); setFeatures(f?.items ?? []); setTargets(t?.items ?? []);
        setValueTargets(t?.valueTargets ?? []); setValueFeatures(t?.valueFeatures ?? {}); setParamFeats(t?.paramFeatures ?? []);
      })
      .catch((e) => toast.error(getErrorMessage(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [algo]);

  // ===== 등록/수정 =====
  const openAdd = () => {
    setForm(emptyForm(algo, defs));
    setErrors({});
    setExtra({ versions: [], audits: [], status: null });
    setOriginKey(null);
    setAdvOpen(false);
    setModal('add');
  };

  const openEdit = useStableCallback(async (row) => {
    try {
      const [d, v] = await Promise.all([aiModelApi.detail(row.modelId), aiModelApi.versions(row.modelId)]);
      const f = toForm(d.model, algo, defs);
      setForm(f);
      setOriginKey(retrainKey(f, algo));
      setExtra({ versions: v?.items ?? [], audits: d.audits ?? [], status: d.model.statusName });
      setSelVer(v?.items?.[0]?.versionNo ?? null);
      setPred(null);
      setErrors({});
      setAdvOpen(false);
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
    setErrors((e) => ({ ...e, [`thresholds.${lv}.score`]: undefined, [`thresholds.${lv}.prob`]: undefined, [`thresholds.${lv}.margin`]: undefined }));
  };
  const toggleIn = (name, code) => {
    setForm((f) => ({ ...f, [name]: f[name].includes(code) ? f[name].filter((x) => x !== code) : [...f[name], code] }));
    setErrors((e) => ({ ...e, [name]: undefined }));
  };

  /** 예측 종류를 바꾸면(신규만) 대상·지표가 다른 종류라 비운다 */
  const setKind = (k) => {
    setForm((f) => ({ ...f, predKind: k, targetId: '', features: [], value: { measure: '' },
      thresholds: { OBSERVE: '', CAUTION: '', WARNING: '' } }));
    setErrors({});
  };
  /** 값 예측 대상 제품 — 지금 맞힐 값이 그 제품에 없으면 첫 값으로. 설비가 바뀌면 지표를 비운다 */
  const setValueTarget = (tid) => {
    const t = valueTargets.find((x) => x.targetId === tid);
    setForm((f) => {
      const ms = t?.measures ?? [];
      const keep = ms.some((m) => m.code === f.value?.measure);
      const sameFac = (f.targetId || '').split(':')[0] === (tid || '').split(':')[0];
      return { ...f, targetId: tid, value: { measure: keep ? f.value.measure : (ms[0]?.code ?? '') }, features: sameFac ? f.features : [] };
    });
    setErrors((e) => ({ ...e, targetId: undefined, 'value.measure': undefined, features: undefined }));
  };

  /** 고급 설정 칸에 오류가 있으면 펼치고 그 칸으로 스크롤(B-1) */
  const openAdvOnError = (errs) => {
    if (!isBoost || !Object.keys(errs).some((k) => ADV_FIELD(k) && errs[k])) return;
    setAdvOpen(true);
    setTimeout(() => document.querySelector('.aim-adv-body .has-error')?.scrollIntoView({ block: 'center' }), 0);
  };

  // 학습 가능 여부 점검(B-3) — 조건이 바뀌면 0.5초 뒤 한 번. 새 입력이 오면 앞 요청의 응답은 버린다(chkSeq)
  const checkKey = isBoost && modal ? JSON.stringify({
    algoType: algo, predKind: form.predKind, targetId: form.targetId, stateCond: form.stateCond,
    eventTypes: form.eventTypes, horizonDays: form.horizonDays, features: form.features,
    trainScope: scopeBody(form.trainScope, algo), value: form.predKind === 'VALUE' ? form.value : undefined,
  }) : null;
  useEffect(() => {
    if (!checkKey) { setChk({ state: 'idle' }); return undefined; }
    const b = JSON.parse(checkKey);
    if (b.predKind === 'VALUE') {
      if (!b.targetId || !b.value?.measure) { setChk({ state: 'need', msg: '대상 제품과 맞힐 값을 선택하면 점검합니다' }); return undefined; }
    } else if (!b.targetId || !b.eventTypes.length) { setChk({ state: 'need', msg: '대상과 문제 기록 종류를 선택하면 점검합니다' }); return undefined; }
    if (!b.features.length) { setChk({ state: 'need', msg: '사용 지표를 1개 이상 고르면 점검합니다' }); return undefined; }
    chkSeq.current += 1;
    const my = chkSeq.current;
    setChk({ state: 'busy' });
    const t = setTimeout(async () => {
      try {
        const r = await aiModelApi.check(b);
        if (my === chkSeq.current) setChk({ state: 'done', r: r?.check ?? {} });
      } catch {
        if (my === chkSeq.current) setChk({ state: 'fail' });
      }
    }, 500);
    return () => { clearTimeout(t); chkSeq.current += 1; };
  }, [checkKey]);

  /** [테스트 실행](부스팅) — 지금 입력으로 학습만(저장 안 함). 모델명·알림 기준은 보지 않는다 */
  const runBoostTest = async () => {
    const e = checkForm(form, algo);
    const need = Object.keys(e).filter((k) => k !== 'modelName' && !k.startsWith('thresholds'));
    if (need.length) {
      setErrors(e);
      toast.error(e.targetId ? '대상과 지표를 먼저 고르세요.' : e[need[0]]);
      return;
    }
    setBt((b) => ({ ...b, busy: true, err: null }));
    try {
      const r = await aiModelApi.testRun(toBody(form, algo));
      setBt((b) => ({ busy: false, err: null, prev: b.cur, cur: r?.result ?? null }));
      setTimeout(() => document.querySelector('.aim-btest')?.scrollIntoView({ block: 'nearest' }), 50);
    } catch (err) {
      setBt((b) => ({ ...b, busy: false, err: getErrorMessage(err) }));
    }
  };

  /** [자동 추천](부스팅, 후속 F2) — 고를 수 있는 지표 전체(항상 제외 빼고)로 한 번 학습해 추천만 받는다(저장 안 함) */
  const runAutoPick = async (cands) => {
    const e = checkForm(form, algo);
    const need = Object.keys(e).filter((k) => k !== 'modelName' && k !== 'features' && !k.startsWith('thresholds'));
    if (need.length) {
      setErrors(e);
      toast.error(e.targetId ? '대상을 먼저 고르세요.' : e[need[0]]);
      return;
    }
    setAp((a) => ({ ...a, busy: true, err: null }));
    try {
      const r = await aiModelApi.autoPick({ ...toBody(form, algo), features: cands });
      const now = new Date();
      const at = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
      setAp({ busy: false, err: null, res: r?.pick ?? null, at });
    } catch (err) {
      setAp((a) => ({ ...a, busy: false, err: getErrorMessage(err) }));
    }
  };
  const setPins = (p) => setForm((f) => ({ ...f, autoPick: p }));

  /** [학습] — 저장된 설정으로 학습해 새 버전(4단계 C). 바꾼 설정이 있으면 먼저 저장하게 한다 */
  const trainNow = async () => {
    if (originKey !== null && retrainKey(form, algo) !== originKey) { toast.error('바꾼 설정을 먼저 저장한 뒤 학습하세요.'); return; }
    if (!(await confirm(`${form.predKind === 'VALUE' ? VALUE_HELP.train : TRAIN_HELP}\n진행할까요?`))) return;
    setTraining(true);
    try {
      const r = await aiModelApi.train(form.modelId);
      const t = r?.train ?? {};
      if (t.trained) toast.success(`v${t.versionNo} 학습했습니다.`);
      else toast.error(`v${t.versionNo} 평가 불가 — ${t.evalNote ?? ''}`);
      const [d, v] = await Promise.all([aiModelApi.detail(form.modelId), aiModelApi.versions(form.modelId)]);
      setExtra({ versions: v?.items ?? [], audits: d.audits ?? [], status: d.model.statusName });
      setSelVer(t.versionNo ?? v?.items?.[0]?.versionNo ?? null);
      setPred(null);
      setOperKey((k) => k + 1);
      load(page);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setTraining(false);
    }
  };

  /** [운영 적용]/[운영 해제](12-28 후속 3) — 운영 버전은 모델마다 하나. 정시마다 직전 1시간을 예측해 감지 알림 표에 넣는다 */
  const setOper = async (vno) => {
    const on = vno != null;
    const help = form.predKind === 'VALUE' ? VALUE_HELP.apply : OPER_HELP.apply;
    const msg = on ? `v${vno}을(를) 운영에 적용할까요?\n${help}` : `운영을 해제할까요?\n${OPER_HELP.release}`;
    if (!(await confirm(msg))) return;
    try {
      if (on) {
        const r = await aiModelApi.activate(form.modelId, vno);
        toast.success(r?.activate?.message ?? '운영에 적용했습니다.');
        (r?.activate?.warnings ?? []).forEach((w) => toast.error(w));
      } else {
        const r = await aiModelApi.deactivate(form.modelId);
        toast.success(`운영을 해제했습니다.${r?.deactivate?.closedAlerts ? ` 열린 알림 ${r.deactivate.closedAlerts}건을 닫았습니다.` : ''}`);
      }
      const [d, v] = await Promise.all([aiModelApi.detail(form.modelId), aiModelApi.versions(form.modelId)]);
      setExtra({ versions: v?.items ?? [], audits: d.audits ?? [], status: d.model.statusName });
      setOperKey((k) => k + 1);
      load(page);
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  /** [다시 예측] — 저장된 버전 파일로 최근 시간 1개(저장 안 함). 입력 항목 불일치면 모델 상태가 바뀐다 */
  const predictVer = async (vno) => {
    setPred({ v: vno, busy: true });
    try {
      const r = await aiModelApi.versionPredict(form.modelId, vno);
      setPred({ v: vno, r: r?.predict ?? {} });
      if (r?.predict?.status === 'INPUT_MISMATCH') {
        const d = await aiModelApi.detail(form.modelId);
        setExtra((x) => ({ ...x, status: d.model.statusName }));
        load(page);
      }
    } catch (e) {
      setPred({ v: vno, err: getErrorMessage(e) });
    }
  };

  const save = async () => {
    const e = checkForm(form, algo);
    setErrors(e);
    if (Object.keys(e).length) { openAdvOnError(e); toast.error('입력값을 확인하세요.'); return; }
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
      if (f) { setErrors(f); openAdvOnError(f); }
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
    { title: '비교 상태', field: 'stateName', width: 90, hozAlign: 'center', formatter: (c) => (c.getRow().getData().predKind === 'VALUE' ? '-' : c.getValue()) },
    { title: '운영 버전', field: 'activeVersion', width: 90, hozAlign: 'center', formatter: (c) => (c.getValue() ? `v${c.getValue()}` : '없음') },
    { title: '상태', field: 'statusName', width: 100, hozAlign: 'center' },
    ...(algo === 'BOOSTING' ? [
      { title: '최근 예측', field: 'lastValue', width: 150, hozAlign: 'center', headerSort: false, formatter: (c) => operCell(c.getRow().getData()) },
      { title: '알림', field: 'alertLevel', width: 70, hozAlign: 'center', headerSort: false, formatter: (c) => lvHtml(c.getValue()) || '-' },
    ] : []),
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
  ], [openEdit, testRow, remove, algo]);

  const filterFields = [
    { name: 'target', label: '대상', type: 'select', width: 200,
      options: [{ value: '', label: '전체' },
        ...(algo === 'BOOSTING' ? paramFeats.map((x) => ({ value: x.facCode, label: `${x.facName} (설비)` })) : []),
        ...targets.map((t) => ({ value: t.targetId, label: t.label }))] },
    { name: 'useYn', label: '사용 여부', type: 'select', options: [{ value: '', label: '전체' }, { value: 'Y', label: '사용' }, { value: 'N', label: '미사용' }] },
    { name: 'q', label: '모델명', placeholder: '모델명 검색', width: 220 },
  ];
  const pages = Math.max(1, Math.ceil((list.total || 0) / (list.size || 20)));
  const isIso = algo === 'ISOLATION';
  const thCol = isIso ? 'score' : 'prob';
  const isValue = isBoost && form.predKind === 'VALUE';
  // 12-29 6단계 A — 문제 발생 예측 지표: 수집 중만 고를 수 있고, 미수집은 맨 아래
  const evOn = new Set(features.filter((f) => f.collected).map((f) => f.code));
  const evRec = features.filter((f) => f.collected && f.recommended).map((f) => f.code);
  const evSorted = [...features.filter((f) => f.collected), ...features.filter((f) => !f.collected)];
  const autoSet = new Set(ap.res?.trained ? ap.res.codes ?? [] : []);
  const pViewItems = paramFeats.find((x) => x.facCode === pView)?.items ?? [];
  const evCands = isParamMode
    ? pViewItems.filter((i) => i.collected).map((i) => ({ code: i.code, name: i.name }))
    : features.filter((f) => f.collected).map((f) => ({ code: f.code, name: f.name }));
  const pFacName = (code) => paramFeats.find((x) => x.facCode === code)?.facName ?? code;
  /** 지표 설명 칸(그림 미리보기 포함) — 예전 표와 파라미터별 표가 같이 쓴다. code = 틀 코드 */
  const descCell = (code, text) => (
    <td className="aim-fdesc"
      onMouseEnter={(e) => { const el = e.currentTarget; setDg((d) => (d.pinned || !DIAGRAMS[code] ? d : dgAt(el, code, false))); }}
      onMouseLeave={() => setDg((d) => (d.pinned ? d : { code: null, pinned: false }))}
      onClick={(e) => {
        if (!DIAGRAMS[code]) return;
        e.stopPropagation();
        const el = e.currentTarget;
        setDg((d) => (d.code === code && d.pinned ? { code: null, pinned: false } : dgAt(el, code, true)));
      }}>
      {DIAGRAMS[code] && <span className="aim-fdesc-hint">그림</span>}
      <span className={DIAGRAMS[code] ? 'aim-fdesc-t' : ''}>{text}</span>
    </td>
  );
  const dgPop = dg.code && createPortal(
    <div className="aim-dg-pop" style={{ left: dg.x, top: dg.y }} onClick={(e) => e.stopPropagation()}>
      <AiFeatureDiagram code={dg.code} name={features.find((x) => x.code === dg.code)?.name ?? dg.code} />
      {dg.pinned && (
        <div className="aim-dg-close">
          <button type="button" className="ui-btn ui-btn-sm" onClick={() => setDg({ code: null, pinned: false })}>닫기</button>
        </div>
      )}
    </div>,
    document.body,
  );
  const setFeats = (list) => { setForm((f) => ({ ...f, features: list })); setErrors((e) => ({ ...e, features: undefined })); };
  const vTarget = isValue ? valueTargets.find((t) => t.targetId === form.targetId) : null;
  const vCatalog = vTarget ? (valueFeatures[vTarget.facCode] ?? []) : [];
  const vMeasure = vTarget?.measures?.find((m) => m.code === form.value?.measure);
  const vByFac = useMemo(() => {
    const g = {};
    valueTargets.forEach((t) => { (g[t.facCode] = g[t.facCode] || []).push(t); });
    return g;
  }, [valueTargets]);
  const advN = isBoost ? advChanges(form, defs) : 0;
  // 알림 기준 입력칸 — 학습 버전이 있는 모델의 수정이거나, 이미 저장된 기준이 있을 때(값을 숨긴 채 두지 않음)
  const thShow = modal === 'edit' && (extra.versions.length > 0 || LEVELS.some((lv) => form.thresholds[lv] !== ''));
  const byTarget = useMemo(() => {
    const g = {};
    targets.forEach((t) => { (g[t.facName] = g[t.facName] || []).push(t); });
    return g;
  }, [targets]);

  // 조회 줄 위 설명 — 회색 머리말 대신 검정 글씨로 잘 보이게(2026-12-21 사용자 요청)
  const intro = (
    <div className="aim-intro">
      <div className="aim-intro-title">{info.name}{info.eng && <> <span>{info.eng}</span></>}</div>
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
            {algo === 'BOOSTING' && <button type="button" className="ui-btn" onClick={() => setStatusOpen(true)}>제품별 현황</button>}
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
        busy={saving || training}
        width={1180}
        footer={(
          <>
            {isBoost && <CheckLine chk={chk} value={isValue} />}
            {isBoost && modal === 'edit' && (
              <button type="button" className="ui-btn" onClick={trainNow} disabled={training} title={TRAIN_HELP}>{training ? '학습 중…' : '학습'}</button>
            )}
            {isBoost && <button type="button" className="ui-btn" onClick={runBoostTest} disabled={bt.busy}>{bt.busy ? '테스트 실행 중…' : '테스트 실행'}</button>}
            {!isBoost && <button type="button" className="ui-btn" onClick={() => {
              const e = checkForm(form, algo);
              const need = ['targetId', 'features'].filter((k) => e[k]);
              if (need.length) { setErrors(e); toast.error(e.targetId ? '대상과 지표를 먼저 고르세요.' : '사용 지표를 1개 이상 선택하십시오.'); return; }
              setTestFor(toBody(form, algo));
            }}>테스트 실행</button>}
            <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={saving}>{saving ? '저장 중…' : '저장'}</button>
          </>
        )}
      >
        <div className="aim-form">
          <Block title="기본 정보" desc={modal === 'edit' && extra.status ? `현재 상태: ${extra.status}` : (info.eng ? `${info.name} (${info.eng})` : info.name)}>
            <div className="aim-grid2">
              <FormField label="모델명" required error={errors.modelName}>
                <input value={form.modelName} maxLength={100} onChange={(e) => setField('modelName', e.target.value)} placeholder="예) 메쉬 Q1 유지 구간" />
              </FormField>
              {algo === 'BOOSTING' && (
                <FormField label="예측 종류" required error={errors.predKind}
                  hint={modal === 'edit' ? '등록한 뒤에는 바꿀 수 없습니다' : '등록할 때만 고릅니다. 저장한 뒤에는 바꿀 수 없습니다'}>
                  <select value={form.predKind} disabled={modal === 'edit'} onChange={(e) => setKind(e.target.value)}>
                    {(defs?.predKinds ?? [{ code: 'EVENT', name: '문제 발생 예측', available: true }]).map((k) => (
                      <option key={k.code} value={k.code} disabled={!k.available}>{k.available ? k.name : `${k.name} (준비 중)`}</option>
                    ))}
                  </select>
                </FormField>
              )}
              {isValue ? (
                <FormField label={<>대상 제품<HelpTip text={VALUE_HELP.kind} label="값 예측" /></>} required error={errors.targetId} hint="제품 × 설비마다 모델 하나">
                  <select value={form.targetId} onChange={(e) => setValueTarget(e.target.value)}>
                    <option value="">선택</option>
                    {Object.entries(vByFac).map(([fac, ts]) => (
                      <optgroup key={fac} label={fac}>
                        {ts.map((t) => <option key={t.targetId} value={t.targetId}>{t.prodCode}{t.prodName ? ` ${t.prodName}` : ''}</option>)}
                      </optgroup>
                    ))}
                  </select>
                </FormField>
              ) : (<>
              {isParamMode ? (
                <FormField label="대상 설비" hint="체크한 사용 지표의 설비로 정해집니다(읽기 전용)">
                  <input type="text" readOnly
                    value={paramFacility(form.features).mixed ? '설비가 섞여 있습니다' : (form.targetId ? pFacName(form.targetId) : '지표를 고르면 정해집니다')} />
                </FormField>
              ) : (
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
              )}
              <FormField label="비교 상태" error={errors.stateCond}
                hint={isParamMode ? '고른 파라미터 설정값 변화로 나눔(모두 ±2 이내 = 유지, 아니면 가장 크게 바뀐 쪽). 정지 시간은 자동으로 뺌'
                  : '한 시간 동안 설정값 변화로 나눔(±2℃ 이내 = 유지). 정지 시간은 자동으로 뺌'}>
                <select value={form.stateCond} onChange={(e) => setField('stateCond', e.target.value)}>
                  {(defs?.states ?? []).map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}
                </select>
              </FormField>
              </>)}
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

          {isValue && (
            <Block title="값 예측 정의" desc="무엇을 맞힐지와 정답·판정 기준. 정답과 규격은 기록에서 읽어 옵니다(입력칸 없음)">
              <ValueDefBlock target={vTarget} measure={form.value?.measure ?? ''} error={errors['value.measure']}
                onMeasure={(v) => { setForm((f) => ({ ...f, value: { measure: v } })); setErrors((e) => ({ ...e, 'value.measure': undefined })); }} />
            </Block>
          )}

          {!isIso && !isValue && (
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
                <FormField label="예측 기간(일)" required error={errors.horizonDays}
                  hint={isBoost ? '1~30일. 앞으로 이 기간 안에 새 문제 기록이 시작될지 맞힙니다(이어지는 알람은 1건)' : '1~30일'}>
                  <input type="number" min={1} max={30} value={form.horizonDays} onChange={(e) => setField('horizonDays', e.target.value)} />
                </FormField>
              </div>
              <div className="aim-note">{LABEL_HELP} 랜덤과 부스팅은 확정된 사건 기록이 충분히 쌓인 뒤에 학습할 수 있습니다.</div>
            </Block>
          )}

          {isValue ? (
            <Block title="사용 지표" desc="배치 시작~종료 동안의 온도 기록을 요약한 값(배치 요약 지표)만 보입니다">
              <ValueFeatureBlock catalog={vCatalog} selected={form.features} error={errors.features} autoSet={autoSet}
                onToggle={(c) => toggleIn('features', c)}
                onSet={(list) => { setForm((f) => ({ ...f, features: list })); setErrors((e) => ({ ...e, features: undefined })); }} />
              {vCatalog.length > 0 && (
                <AutoPickPanel candidates={vCatalog.filter((c) => c.hasData).map((c) => ({ code: c.code, name: c.name }))}
                  pins={form.autoPick} onPins={setPins} ap={ap} selected={form.features}
                  onRun={() => runAutoPick(vCatalog.filter((c) => c.hasData).map((c) => c.code))} onApply={setFeats} />
              )}
            </Block>
          ) : isParamMode ? (
            <Block title="사용 지표" desc="설비 파라미터(온도·CP·속도)별로 한 시간마다 계산하는 값과 설비 알람. 모두 그 시간 이전 기록만 씁니다">
              <ParamFeatureBlock catalog={paramFeats} view={pView} onView={setPView} selected={form.features}
                onToggle={(c) => toggleIn('features', c)} onSet={setFeats} autoSet={autoSet} error={errors.features}
                renderDesc={(i) => descCell(i.tpl, FEATURE_HELP[i.tpl] || i.description || '')}>
                <AutoPickPanel candidates={evCands} pins={form.autoPick} onPins={setPins} ap={ap} selected={form.features}
                  onRun={() => runAutoPick(evCands.map((c) => c.code))} onApply={setFeats} />
              </ParamFeatureBlock>
              {dgPop}
            </Block>
          ) : (
          <Block title="사용 지표" desc="한 시간마다 계산해 모델에 넣는 값. 모두 그 시간 이전 기록만 씁니다">
            {/* 12-29 6단계 A — 안내 한 줄·선택 개수·추천/전체 선택/전체 해제. 미수집은 맨 아래, 개수에 넣지 않음 */}
            <div className="aim-note" style={{ marginTop: 0, marginBottom: 6 }}>{FEATURE_PICK.guide} <HelpTip text={FEATURE_PICK.help} label="사용 지표" /></div>
            <div className="aim-vf-bar">
              <span>선택 <b>{form.features.filter((c) => evOn.has(c)).length}</b>개 / 전체 {features.length}개 (수집 중 {evOn.size}개)</span>
              <button type="button" className="ui-btn ui-btn-sm" disabled={!evRec.length} title={evRec.length ? '' : '추천으로 지정된 지표가 없습니다'}
                onClick={() => setFeats(evRec)}>추천 지표 선택</button>
              <button type="button" className="ui-btn ui-btn-sm" onClick={() => setFeats([...evOn])}>전체 선택</button>
              <button type="button" className="ui-btn ui-btn-sm" onClick={() => setFeats([])}>전체 해제</button>
            </div>
            {isBoost && (
              <AutoPickPanel candidates={evCands} pins={form.autoPick} onPins={setPins} ap={ap} selected={form.features}
                onRun={() => runAutoPick(evCands.map((c) => c.code))} onApply={setFeats} />
            )}
            <div className="det-scroll aim-fixbox aim-box-l">
            <table className="ui-grid-table aim-table aim-ftable">
              <thead><tr><th style={{ width: 44 }}>사용</th><th style={{ width: 210 }}>지표</th><th>설명</th><th style={{ width: 72 }}>수집 상태</th></tr></thead>
              <tbody>
                {evSorted.map((f) => (
                  <tr key={f.code} className={f.collected ? '' : 'is-off'} onClick={() => f.collected && toggleIn('features', f.code)}>
                    <td className="c"><input type="checkbox" disabled={!f.collected} checked={form.features.includes(f.code)}
                      onClick={(e) => e.stopPropagation()} onChange={() => toggleIn('features', f.code)} /></td>
                    <td><b>{f.name}</b>{f.recommended && <span className="aim-rec">추천</span>}{autoSet.has(f.code) && <span className="aim-rec">자동</span>}
                      <span onClick={(e) => e.stopPropagation()}><HelpTip text={aggText(f)} label={f.name} /></span></td>
                    {descCell(f.code, FEATURE_HELP[f.code] || f.description || '')}
                    <td className="c">{f.collected ? '수집 중' : '미수집'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
            {errors.features && <div className="ui-form-error">{errors.features}</div>}
            {dgPop}
          </Block>
          )}

          {isBoost ? (
            <>
              {/* 고급 설정(B-1) — 기본은 접힘, 즉시 전환. 접어도 값은 그대로 보낸다 */}
              <section className="aim-block">
                <div className="aim-block-head">
                  <b>고급 설정 <HelpTip text={ADV_HELP} label="고급 설정" /></b>
                  <p>설정값과 학습 데이터 범위</p>
                </div>
                <div className="aim-block-body aim-adv-head">
                  <span className="aim-adv-state">{advN === 0 ? '기본값 사용 중' : `변경 ${advN}건`}</span>
                  <button type="button" className="ui-btn ui-btn-sm" aria-expanded={advOpen} onClick={() => setAdvOpen((o) => !o)}>
                    {advOpen ? '접기' : '펼치기'}
                  </button>
                </div>
              </section>
              {advOpen && <div className="aim-adv-body">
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

              <Block title="학습 데이터 범위" desc={isValue ? '학습에 쓸 배치의 범위(작업 종료 시각 기준). 최소 학습 건수 = 최소 배치 수' : SCOPE_HELP}>
                <table className="aim-ptable">
                  <tbody>
                    {(defs?.trainScope ?? []).filter((p) => !(isValue && ['min_events', 'recency_weight', 'recency_half_life_days', 'out_of_range_flag'].includes(p.code))).map((p) => {
                      const s = form.trainScope ?? {};
                      const off = scopeOff(p.code, s);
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
              </div>}
            </>
          ) : (
            <>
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
                    const off = scopeOff(p.code, s);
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
            </>
          )}

          {isBoost && (bt.busy || bt.cur || bt.err || form.targetId) && (
            <Block title="테스트 결과" desc="[테스트 실행]은 지금 입력으로 학습만 합니다(저장 학습과 같은 방식, 모델·버전은 저장 안 함). 결과는 테스트 이력에 남습니다.">
              {(bt.busy || bt.cur || bt.err)
                ? <BoostTestResult bt={bt} isValue={isValue} nameOf={(c) => features.find((f) => f.code === c)?.name}
                    renderValue={(v) => <ValueTestResult v={v} thresholds={form.thresholds} />}
                    renderUsage={(v) => <UsagePanel v={v} />} />
                : <div className="aim-note" style={{ marginTop: 0 }}>아직 테스트하지 않았습니다. 아래 [테스트 실행]을 누르거나 테스트 이력에서 고르십시오.</div>}
              <TestHistory targetId={form.targetId} predKind={isValue ? 'VALUE' : 'EVENT'} reloadKey={bt.cur?.runId ?? 0}
                onLoad={(v) => setBt((b) => ({ busy: false, err: null, prev: b.cur, cur: v }))}
                onCompare={(older, newer) => setBt({ busy: false, err: null, prev: older, cur: newer })} />
            </Block>
          )}

          {isValue ? (
            <Block title="여유선" desc="예측값이 규격 경계에서 이 값 이내(또는 규격 밖)이면 그 단계">
              {!thShow ? <div className="aim-note">여유선은 학습 후에 시험 결과를 보고 정합니다. 정하기 전에는 알림이 나가지 않습니다.</div> : (
                <MarginInputs values={form.thresholds} onChange={setTh} errors={errors} unit={vMeasure?.unit} example={defs?.marginExample} />
              )}
            </Block>
          ) : (
          <Block title="알림 기준" desc={isIso ? '격리 점수(0~1)가 이 값 이상이면 그 단계' : '고장 확률(%)이 이 값 이상이면 그 단계'}>
            {/* 부스팅(B-2): 신규 등록·학습 전에는 입력칸 대신 안내. 저장된 값이 있으면 그대로 보이고 그대로 보낸다(지우지 않음) */}
            {isBoost && !thShow ? <div className="aim-note">{TH_LATER}</div> : (<>
            {/* 6단계 C(12-29): 기준 확률별 결과 표를 입력칸 바로 위에. 입력값의 예상 결과는 저장된 표의 가까운 줄로(서버 호출 없음) */}
            {isBoost && <ValidTable versions={extra.versions} selVer={selVer} onPick={(lv, th) => setTh(lv, String(th))} />}
            {isBoost && <div className="aim-note" style={{ marginTop: 8, marginBottom: 8 }}>{TH_GUIDE}</div>}
            <div className="aim-grid3">
              {LEVELS.map((lv, i) => (
                <FormField key={lv} label={LEVEL_NAME[lv]} error={errors[`thresholds.${lv}.${thCol}`]}
                  hint={`예) ${defs?.thresholdExample?.[i] ?? ''} · 비우면 안 씀`}>
                  <input type="number" step="any" value={form.thresholds[lv]} onChange={(e) => setTh(lv, e.target.value)} />
                  {isBoost && thTable && <div className="aim-th-exp">{expectText(thTable, form.thresholds[lv])}</div>}
                </FormField>
              ))}
            </div>
            {isBoost && (
              <div className="aim-grid3 aim-alertcnt">
                <FormField label={<>알림 시작<HelpTip text={ALERT_COUNT_HELP.persist} label="알림 시작" /></>} error={errors['alert.persist']} hint="연속 N시간 주의 이상이면 알림 · 1~24">
                  <input type="number" step="1" min="1" max="24" value={form.alert.persist} onChange={(e) => setForm((f) => ({ ...f, alert: { ...f.alert, persist: e.target.value } }))} />
                </FormField>
                <FormField label={<>알림 해제<HelpTip text={ALERT_COUNT_HELP.release} label="알림 해제" /></>} error={errors['alert.release']} hint="연속 N시간 정상이면 닫음 · 1~24">
                  <input type="number" step="1" min="1" max="24" value={form.alert.release} onChange={(e) => setForm((f) => ({ ...f, alert: { ...f.alert, release: e.target.value } }))} />
                </FormField>
              </div>
            )}
            </>)}
          </Block>
          )}

          {modal === 'edit' && isValue && extra.versions.length > 0 && (
            <Block title={<>시험 결과<HelpTip text={VALUE_HELP.test} label="시험 결과" /></>} desc={`이력에서 고른 버전(v${selVer ?? '-'})의 시험 배치로 계산합니다. 위 여유선을 바꾸면 바로 다시 계산합니다.`}>
              <ValueTestResult v={extra.versions.find((x) => x.versionNo === selVer)} thresholds={form.thresholds} />
            </Block>
          )}

          {modal === 'edit' && isValue && (
            <Block title={<>운영 예측<HelpTip text={VALUE_HELP.oper} label="운영 예측" /></>} desc="배치가 끝나면 운영 버전으로 경도를 예측합니다. 알림은 감지 모델 현황의 알림 이력에도 함께 보입니다.">
              <ValueOperPanel modelId={form.modelId} reloadKey={operKey} />
            </Block>
          )}

          {modal === 'edit' && isBoost && !isValue && (
            <Block title="운영 예측" desc="운영 버전으로 정시마다 직전 1시간을 예측합니다. 알림은 감지 모델 현황의 알림 이력에도 함께 보입니다.">
              <OperPanel modelId={form.modelId} reloadKey={operKey} />
            </Block>
          )}

          {modal === 'edit' && (
            <Block title="이력" desc="학습 버전과 최근 변경">
              {extra.versions.length === 0 ? (
                <div className="aim-empty">{isBoost ? '학습한 버전이 없습니다. 아래 [학습]을 누르면 만듭니다.' : '학습한 버전이 없습니다. (학습·버전 생성은 다음 단계)'}</div>
              ) : isValue ? (
                <>
                <ValueVersionTable versions={extra.versions} selVer={selVer} onSel={setSelVer} onOper={setOper} />
                <UsagePanel v={extra.versions.find((x) => x.versionNo === selVer)} />
                </>
              ) : isBoost ? (
                <>
                <div className="det-scroll aim-fixbox aim-box-s">
                <table className="ui-grid-table aim-table aim-ver">
                  <thead><tr><th style={{ width: 54 }}>버전</th><th>학습 기간</th><th>검증 기간</th><th style={{ width: 92 }}>주당 오경보</th><th style={{ width: 80 }}>놓친 사건</th><th style={{ width: 76 }}>상태</th><th>평가 메모</th><th style={{ width: 172 }}>관리</th></tr></thead>
                  <tbody>{extra.versions.map((v) => (
                    <tr key={v.versionNo} className={selVer === v.versionNo ? 'is-sel' : ''} onClick={() => setSelVer(v.versionNo)}>
                      <td>v{v.versionNo}</td><td>{dt16(v.trainFrom)} ~ {dt16(v.trainTo)}</td><td>{v.validFrom ? `${dt16(v.validFrom)} ~ ${dt16(v.validTo)}` : '-'}</td>
                      <td>{v.falseAlarmPerWeek ?? '-'}</td><td>{v.missedEvents ?? '-'}</td><td>{v.statusName}</td>
                      <td className="aim-audit">{v.evalNote ?? '-'}</td>
                      <td>{v.status !== 'NO_EVAL' && (<span className="aim-ver-acts">
                        <button type="button" className="ui-btn ui-btn-sm" onClick={(e) => { e.stopPropagation(); predictVer(v.versionNo); }}>다시 예측</button>
                        {v.status === 'ACTIVE'
                          ? <button type="button" className="ui-btn ui-btn-sm" onClick={(e) => { e.stopPropagation(); setOper(null); }}>운영 해제</button>
                          : <button type="button" className="ui-btn ui-btn-sm" onClick={(e) => { e.stopPropagation(); setOper(v.versionNo); }}>운영 적용</button>}
                      </span>)}</td></tr>
                  ))}</tbody>
                </table>
                </div>
                {pred && <PredLine pred={pred} />}
                <UsagePanel v={extra.versions.find((x) => x.versionNo === selVer)} />
                </>
              ) : (
                <div className="det-scroll aim-fixbox aim-box-s">
                <table className="ui-grid-table aim-table">
                  <thead><tr><th>버전</th><th>학습 기간</th><th>검증 기간</th><th>주당 오경보</th><th>놓친 사건</th><th>상태</th></tr></thead>
                  <tbody>{extra.versions.map((v) => (
                    <tr key={v.versionNo}><td>v{v.versionNo}</td><td>{v.trainFrom} ~ {v.trainTo}</td><td>{v.validFrom} ~ {v.validTo}</td>
                      <td>{v.falseAlarmPerWeek ?? '-'}</td><td>{v.missedEvents ?? '-'}</td><td>{v.statusName}</td></tr>
                  ))}</tbody>
                </table>
                </div>
              )}
              {extra.audits.length > 0 && (
                <div className="det-scroll aim-fixbox aim-box-s">
                <table className="ui-grid-table aim-table" style={{ marginTop: 8 }}>
                  <thead><tr><th style={{ width: 150 }}>일시</th><th style={{ width: 70 }}>구분</th><th style={{ width: 80 }}>사용자</th><th>내용</th></tr></thead>
                  <tbody>{extra.audits.map((a, i) => (
                    <tr key={i}><td>{a.changedAt}</td><td>{({ CREATE: '등록', UPDATE: '수정', DELETE: '삭제', TRAIN: '학습', ACTIVATE: '운영 적용', DEACTIVATE: '운영 해제' })[a.action] || a.action}</td><td>{a.changedBy}</td>
                      <td className="aim-audit">{a.summary}</td></tr>
                  ))}</tbody>
                </table>
                </div>
              )}
            </Block>
          )}
        </div>
      </Modal>

      <HelpModal open={helpOpen} algo={algo} onClose={() => setHelpOpen(false)} />
      {algo === 'BOOSTING' && <ValueStatusModal open={statusOpen} onClose={() => setStatusOpen(false)} />}
      {testFor && <TestModal algo={algo} body={testFor} targets={targets} features={features} onClose={() => setTestFor(null)} />}
    </Page>
  );
}

const pct = (v) => `${Number(Number(v).toFixed(2))}%`;   // 근거 문구와 같은 자릿수(소수 둘째 자리까지)
const LV_TEXT = { NORMAL: '정상', OBSERVE: '주의', CAUTION: '경고', WARNING: '심각', NODATA: '데이터 부족', SKIP: '대상 외' };
function lvHtml(lv) {
  return lv && LV_TEXT[lv] ? `<span class="det-lv det-lv-${lv}">${LV_TEXT[lv]}</span>` : '';
}
/** 목록 "최근 예측" — 확률 + 단계(글자). 운영 예측이 없으면 '-' */
function operCell(d) {
  if (!d.lastLevel) return '-';
  if (d.lastUnit !== undefined) {   // 값 예측(5b) — 마지막 배치 예측값 + 단위
    const v = d.lastValue == null ? '' : `${Number(Number(d.lastValue).toFixed(2))} ${d.lastUnit ?? ''} `;
    return d.lastLevel === 'NODATA' ? '예측 못 함' : `${v}${lvHtml(d.lastLevel)}`;
  }
  const v = d.lastValue == null ? '' : `${pct(d.lastValue)} `;
  return `${v}${lvHtml(d.lastLevel)}`;
}

/** 운영 예측(12-28 후속 3) — 최근 48시간 결과와 최근 알림. 감지 판정 루프가 정시마다 저장한다 */
function OperPanel({ modelId, reloadKey }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => {
    let alive = true;
    setErr(null);
    aiModelApi.oper(modelId).then((r) => { if (alive) setD(r?.oper ?? null); }).catch((e) => { if (alive) setErr(getErrorMessage(e)); });
    return () => { alive = false; };
  }, [modelId, reloadKey]);
  if (err) return <div className="aim-empty">{err}</div>;
  if (!d) return <div className="aim-empty">불러오는 중…</div>;
  const open = d.alerts.find((a) => !a.closedAt);
  return (
    <div className="aim-oper">
      <div className="aim-oper-head">
        <span><b>운영 버전</b>{d.activeVersion ? `v${d.activeVersion}` : '없음'}</span>
        <span><b>알림</b>연속 {d.alert?.persist ?? 2}시간 주의 이상이면 시작 · 연속 {d.alert?.release ?? 3}시간 정상이면 해제</span>
        <span><b>지금 알림</b>{open ? <><LevelText level={open.level} /> {open.openedAt.slice(0, 16)}부터</> : '없음'}</span>
      </div>
      {!d.activeVersion && <div className="aim-note">{OPER_HELP.none}</div>}
      {d.activeVersion && d.useYn !== 'Y' && <div className="aim-note">사용 여부가 미사용이라 예측하지 않습니다.</div>}
      {d.results.length === 0 ? (
        <div className="aim-empty">{d.activeVersion ? '아직 운영 예측 결과가 없습니다. 다음 정시에 첫 결과가 생깁니다.' : '운영 예측 결과가 없습니다.'}</div>
      ) : (
        <div className="det-scroll aim-fixbox aim-box-s">
          <table className="ui-grid-table aim-table aim-oper-t">
            <thead><tr><th style={{ width: 130 }}>시각</th><th style={{ width: 54 }}>버전</th><th style={{ width: 80 }}>고장 확률</th><th style={{ width: 90 }}>단계</th><th>근거</th></tr></thead>
            <tbody>{d.results.map((r) => (
              <tr key={r.t}><td>{r.t.slice(0, 16)}</td><td>{r.versionNo ? `v${r.versionNo}` : '-'}</td>
                <td>{r.value == null ? '-' : pct(r.value)}</td><td><LevelText level={r.level} /></td>
                <td className="aim-audit">{r.detail ?? '-'}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {d.alerts.length > 0 && (
        <div className="det-scroll aim-fixbox aim-box-s" style={{ marginTop: 8 }}>
          <table className="ui-grid-table aim-table">
            <thead><tr><th style={{ width: 130 }}>발생</th><th style={{ width: 130 }}>해제</th><th style={{ width: 70 }}>지금</th><th style={{ width: 70 }}>최고</th><th style={{ width: 90 }}>마지막 확률</th><th>자동 판정</th></tr></thead>
            <tbody>{d.alerts.map((a) => (
              <tr key={a.alertId}><td>{a.openedAt.slice(0, 16)}</td><td>{a.closedAt ? a.closedAt.slice(0, 16) : '열림'}</td>
                <td><LevelText level={a.level} /></td><td><LevelText level={a.peak} /></td>
                <td>{a.lastValue == null ? '-' : pct(a.lastValue)}</td><td>{a.judgeName}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <div className="aim-note">{OPER_HELP.judge}</div>
    </div>
  );
}

/** 시험 결과 표(12-28 후속 2) — 저장된 검증 구간 예측값으로 기준마다 계산(학습 데이터를 다시 읽지 않음).
 *  잡은/놓친 = 정답 1 이 한 시간 간격으로 이어진 구간마다 알림이 한 번이라도 났는지(서버 ai_model_train._missed 와 같은 규칙) */
/** 시험 결과(6단계 B) — 학습 때 저장한 기준 확률별 결과 표를 그대로 보여 준다(화면에서 다시 계산하지 않음) */
function ValidTable({ versions, selVer, onPick }) {
  const v = versions.find((x) => x.versionNo === selVer) ?? versions[0];
  if (!v) return null;
  if (v.status === 'NO_EVAL') return <div className="aim-empty" style={{ marginTop: 8 }}>v{v.versionNo}은 평가 불가 버전이라 시험 결과가 없습니다.</div>;
  if (!v.valid?.table) return <div className="aim-empty" style={{ marginTop: 8 }}>이 버전에는 시험 결과가 없습니다. 재학습하면 표시됩니다.</div>;
  return (
    <div className="aim-usage">
      <div className="aim-usage-title"><b>시험 결과 (v{v.versionNo} · 예측 기간 {v.valid.horizonDays}일)</b><HelpTip text={TEST_RESULT_HELP} label="시험 결과" /></div>
      <div className="aim-note" style={{ marginTop: 0, marginBottom: 6 }}>{eventSummary(v.valid.summary)}</div>
      <EventResultTable valid={v.valid} maxHeight={260} onPick={onPick} />
    </div>
  );
}

/** 다시 예측 결과 한 줄 — 입력 항목 불일치면 그 문구만(내부 정보 없음) */
function PredLine({ pred }) {
  const r = pred.r;
  let t;
  if (pred.busy) t = '예측 중…';
  else if (pred.err) t = pred.err;
  else if (r?.status === 'OK') t = `${r.t} 고장 확률 ${r.value}% — ${r.levelName}`;
  else t = r?.message ?? '예측하지 않았습니다.';
  return <div className="aim-pred"><b>v{pred.v} 다시 예측</b> · {t}</div>;
}

const dt16 = (s) => (s ? String(s).slice(0, 16) : '');
const fmtV = (v) => (v == null ? '-' : String(Math.round(Number(v) * 1000) / 1000));

/** 지표 사용 현황(4단계 C) — 표만. 행을 누르면 구간별 문제 발생 비율을 펼친다 */
function UsagePanel({ v }) {
  const [open, setOpen] = useState(null);
  useEffect(() => { setOpen(null); }, [v?.versionNo]);
  if (!v) return null;
  if (v.status === 'NO_EVAL') return <div className="aim-note">v{v.versionNo} 평가 불가 — {v.evalNote || '사유 없음'}</div>;
  if (!v.usage) return <div className="aim-empty" style={{ marginTop: 8 }}>이 버전에는 사용 현황이 없습니다. 재학습하면 표시됩니다.</div>;
  const u = v.usage;
  const H = USAGE_HELP;
  return (
    <div className="aim-usage">
      <div className="aim-usage-title"><b>지표 사용 현황 ({v.label ?? `v${v.versionNo}`} · 학습 기록 {u.rows}건 기준)</b><span>미사용 이유는 자동 추정, 확정 아님 · 행을 누르면 구간별 값</span></div>
      <table className="ui-grid-table aim-table">
        <thead><tr>
          <th>지표</th>
          <th style={{ width: 70 }}>사용<HelpTip text={H.used} label="사용" /></th>
          <th style={{ width: 80 }}>중요도<HelpTip text={H.importance} label="중요도" /></th>
          <th style={{ width: 150 }}>값 범위<HelpTip text={H.range} label="값 범위" /></th>
          <th style={{ width: 140 }}>값이 바뀐 {u.rowWord ?? '시간'}<HelpTip text={H.changed} label="값이 바뀐 시간" /></th>
          <th style={{ width: 170 }}>같이 움직이는 지표<HelpTip text={H.corr} label="같이 움직이는 지표" /></th>
          <th style={{ width: 160 }}>미사용 이유<HelpTip text={H.reason} label="미사용 이유" /></th>
        </tr></thead>
        <tbody>{u.features.map((f) => (
          <Fragment key={f.code}>
            <tr className={`aim-usage-row${open === f.code ? ' is-sel' : ''}`} onClick={() => setOpen((o) => (o === f.code ? null : f.code))}>
              <td><b>{f.name}</b></td>
              <td>{f.used ? '사용' : '미사용'}</td>
              <td className="is-num">{f.importance}%</td>
              <td>{fmtV(f.min)} ~ {fmtV(f.max)}</td>
              <td className="is-num">{f.changedRows}건</td>
              <td>{f.corrWith ? `${f.corrWith.name} (${f.corrWith.rho})` : '-'}</td>
              <td>{f.used ? '' : (<>{f.reason}<HelpTip text={(f.reasons ?? []).map((r) => `${r.text}: ${r.detail}`).join(' / ')} label="미사용 이유" /></>)}</td>
            </tr>
            {open === f.code && (
              <tr><td colSpan={7}>
                <div className="aim-usage-title" style={{ margin: '2px 0 0 18px' }}><b>{f.name} 구간별 {u.valueLabel}</b><HelpTip text={H.bins} label="구간별 값" />
                  {f.bins.length <= 1 && <span>값 변화 없음 — 구간이 하나입니다</span>}</div>
                <table className="ui-grid-table aim-table aim-bins">
                  <thead><tr><th>구간</th><th>{u.rowWord ?? '시간'} 수</th><th>{u.valueLabel}</th></tr></thead>
                  <tbody>{f.bins.map((b, i) => (
                    <tr key={i}><td>{b.from === b.to ? fmtV(b.from) : `${fmtV(b.from)} ~ ${fmtV(b.to)}${b.last ? '' : ' 미만'}`}</td>
                      <td className="is-num">{b.rows}건</td><td className="is-num">{b.rate ?? '-'}{u.valueUnit ?? '%'}</td></tr>
                  ))}</tbody>
                </table>
              </td></tr>
            )}
          </Fragment>
        ))}</tbody>
      </table>
    </div>
  );
}

/** 학습 가능 여부 한 줄(B-3) — 안내용이며 저장을 막지 않는다 */
const VERDICT = { OK: '학습 가능', LACK_ROWS: (r) => `학습 기록이 부족합니다 (최소 ${r.minRows}건)`, LACK_EVENTS: (r) => `문제 기록이 부족합니다 (최소 ${r.minEvents}건)` };
function CheckLine({ chk, value }) {
  let body;
  if (chk.state === 'need') body = <span>{chk.msg}</span>;
  else if (chk.state === 'busy') body = <span>점검 중…</span>;
  else if (value && chk.state === 'done' && ['OK', 'LACK_ROWS'].includes(chk.r.verdict)) {
    const t = valueCheckText(chk.r);
    body = <span>{t.head} → <span className="aim-check-v">{t.v}</span></span>;
  } else if (chk.state === 'done' && VERDICT[chk.r.verdict]) {
    const v = VERDICT[chk.r.verdict];
    body = (
      <span>이 설정으로 조회된 기록: 학습 기록 {chk.r.rows}건, 문제 기록 {chk.r.events}건 → <span className="aim-check-v">{typeof v === 'function' ? v(chk.r) : v}</span></span>
    );
  } else if (chk.state === 'done' || chk.state === 'fail') body = <span className="aim-check-v">확인할 수 없습니다</span>;
  else return <span className="aim-check" />;
  return (
    <div className="aim-check" aria-live="polite">
      <b>학습 가능 여부</b><HelpTip text={value ? VALUE_HELP.check : CHECK_HELP} label="학습 가능 여부" />{body}
    </div>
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
  const isBoost = algo === 'BOOSTING';   // 부스팅은 모델의 예측 기간으로 정답(12-28) — 판정 구간·최소 알람 수 입력 없음
  const [period, setPeriod] = useState(null);
  const [errors, setErrors] = useState({});
  const [running, setRunning] = useState(false);
  const [res, setRes] = useState(null);
  const target = targets.find((t) => t.targetId === body.targetId);
  const fname = Object.fromEntries(features.map((f) => [f.code, f.name]));

  useEffect(() => {
    const empty = { trainFrom: '', trainTo: '', testFrom: '', testTo: '', labelHours: 1, minAlarms: '', restartHours: 2 };
    aiModelApi.testPeriods(body.targetId, isBoost ? body.horizonDays : undefined)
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
              {isBoost && (
                <div className="aim-rule">정답: 앞으로 <b>{body.horizonDays}일</b> 안에 새 문제 기록이 시작되면 1 (모델의 예측 기간). 테스트 종료 뒤 {body.horizonDays}일의 알람까지 보고 판정하며, 아직 모르는 끝부분은 뺍니다.</div>
              )}
              {!isIso && !isBoost && (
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
            <div className="det-scroll aim-fixbox aim-box-m">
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
            </div>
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
    items.push(['사건 기준', m.labelRule === 'START' ? `앞으로 ${m.horizonDays}일 안 새 문제 기록 시작`
      : `${m.labelHours}시간 안 알람 ${m.minAlarms}건 이상${m.minAlarmsAuto ? ' (자동)' : ''}`]);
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

/** 지표의 집계 구간·방식(지표 정의, 읽기 전용) — 표 열 대신 ? 도움말로(6단계 A, 설명 열이 잘리지 않게) */
function aggText(f) {
  const decay = f.decayHalfLifeHr ? ` (반감기 ${f.decayHalfLifeHr}시간)` : '';
  return `집계 구간: ${f.aggWindowName || '-'} · 집계 방식: ${f.aggMethodName || '-'}${decay}. 지표 정의에서 정합니다(읽기 전용).`;
}
