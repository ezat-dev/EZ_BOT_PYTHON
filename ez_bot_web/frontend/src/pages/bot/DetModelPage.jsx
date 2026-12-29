import { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { IconPlus, IconRefresh } from '@tabler/icons-react';
import detApi, { LEVEL_NAME, fmtHours, fmtNum, localInput } from '../../api/bot/detApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { gridFormatters } from '../../components/common/DataGrid';
import FilterBar from '../../components/common/FilterBar';
import Modal from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import useStableCallback from '../../hooks/useStableCallback';
import { DbPicker, HelpTip, KIND_NAME, Lab, LevelText, TagPicker, TrendPicker, fieldError } from './detCommon';
import { HoverPop, IsoScoreView, fmtPct, perDayText, scoreAtTop, shareAtLeast } from './DetIsoScore';
import { IsoScoreDiagram } from './AiFeatureDiagram';
import { HELP, T, TREND_TH_NOTE } from './detText';
import { modelTitle } from '../../constants/modelNames';
import './DetPage.css';

/**
 * 추론모델관리 › 규칙 모델 / 추세 모델 / 격리 모델 (2026-12-23) — 감지 모델 운영. 방식마다 한 화면(사용자 요청 순서: 규칙·추세·격리·부스팅).
 * 요청서: ez_bot/fererence/추론모델/claude-code-prompt-detection-model.md
 *
 *   목록(최근 판정 단계·값·열린 알림) → [모델 등록]/[수정] 모달(기본 · 대상 구간 · 지표/감시 값 · 방식별 설정 · 알림 기준)
 *   [결과·이력] 최근 판정 결과와 변경 이력 / 격리는 [평소 기간·학습] (기간 지정 → 학습 실행 → 점수 분포 표)
 * 검증·저장·판정은 서버(Python)가 한다. 입력 오류는 칸 옆에 보인다.
 * ⚠️ 그래프·애니메이션 없음, 표 중심. 화면 문구에 "나무"를 쓰지 않는다(요청서 0·5번).
 * 12-24 명명 규칙(claude-code-prompt-ui-naming.md): 용어·라벨 도움말은 detText.js 한 곳. 구역 제목 = 단계 표시줄 이름.
 */

const LEVELS = ['OBSERVE', 'CAUTION', 'WARNING'];
const INFO = {
  RULE: {
    name: `${modelTitle('RULE')} 모델`,
    what: '사람이 정한 조건표로 판정합니다. 결과값 = 성립한 조건 수 ÷ 전체 조건 수(0~1). 조건이 하나면 0 또는 1입니다.',
    use: '알람이 켜지기 전 조건(알람 근접 규칙)을 조건표로 적어 두면, 조건이 몇 개나 맞아 가는지 미리 봅니다. 래더를 자동으로 해석하지 않습니다.',
    value: '성립 비율',
    th: '예: 주의 ≥ 0.34 · 경고 ≥ 0.66 · 심각 = 1 (결과값 0~1)',
  },
  TREND: {
    name: `${modelTitle('TREND')} 모델`,
    what: '감시 값이 정상 범위(상·하한: 패턴·제품 규격·설정값 ± 허용폭·직접 입력) 안에서 어느 쪽으로 얼마나 빨리 가는지 보고, 한계에 닿기까지 남은 시간을 계산합니다. 한계에서 멀어지거나 거의 움직이지 않으면 정상입니다.',
    use: '예: 침탄 온도(감시 값)가 지금 작업 패턴의 하한~상한 안에 있어야 할 때, 경도(감시 값)가 제품 규격 안에 있어야 할 때. LOT·제품이 바뀌면 상·하한도 그때 값으로 바뀝니다. 이미 벗어난 것 자체는 규칙 모델로 봅니다.',
    value: '남은 시간',
    th: '예: 주의 24시간 이내 · 경고 8시간 이내 · 심각 1시간 30분 이내 (남은 시간, 이미 벗어나면 0 = 심각)',
  },
  ISOLATION: {
    name: `${modelTitle('ISOLATION')} 모델`,
    what: '기준선이 없는 여러 값의 조합이 평소와 얼마나 다른지 0~1 점수로 냅니다(클수록 평소와 다름).',
    use: '평소 모습은 사람이 고른 "평소 기간"에서만 배웁니다. 모델이 평소 기간을 스스로 찾지 않습니다. 학습은 [평소 기간·학습]에서 버튼을 눌렀을 때만 합니다.',
    value: '점수(0~1)',
    th: '처음에는 예시 값(이상 0.55 · 0.62 · 0.70)이 채워져 있습니다. 며칠 점수가 쌓인 뒤 [평소 기간·학습]의 점수 분포 표를 보고 고칩니다.',
  },
};

// 등록 예시 (12-23 요청: 모델마다 지표·조건표·알림 기준 예시) — 보여 주기만, 저장되지 않는다. 주소는 PLC마다 다르다.
//   지표 행: [종류, 주소, 이름, 집계 방식, 구간, 설정값 주소]
const EX = {
  RULE: {
    inds: [['워드', 'D820', '로 내 온도', '평균', '10분', '-'], ['비트', 'B502', '자동운전', 'ON 비율', '10분', '-'], ['알람', '전체', '알람 전체', '발생 횟수', '1시간', '-']],
    conds: [['1. 로 내 온도 · 평균', '초과(>)', '179'], ['2. 자동운전 · ON 비율', '이상(≥)', '0.5'], ['3. 알람 전체 · 발생 횟수', '이상(≥)', '1']],
    condNote: '세 조건 중 두 개가 맞으면 결과값 0.667 → 아래 알림 기준으로 "경고"',
    th: { OBSERVE: '이상(≥) 0.34', CAUTION: '이상(≥) 0.66', WARNING: '이상(≥) 1' },
    thNote: '알림 시작 3회 · 알림 해제 3회 → 판정 주기 10분이면 30분 연속 넘을 때 알림이 열리고, 30분 연속 정상이면 닫힙니다.',
  },
  TREND: {
    inds: [['온도', 'temp_val_001', '침탄 현재값 (온도 이력)', '패턴 · 침탄 하한~상한', '지금 LOT 패턴 920 ~ 940'],
      ['경도', 'surf_hrc_avg', '표면경도 평균 (경도 검사)', '제품 규격 · 표면경도', '검사 행 규격 52 ~ 58'],
      ['PLC 워드', 'D820', '로 내 온도', '설정값 · D2000 ± 5', '설정값 930 → 925 ~ 935']],
    indNote: '셋 중 하나만 넣습니다. [감시 값 설정]에서 왼쪽 감시 값, 오른쪽 상·하한을 고릅니다. 온도·경도를 고르면 일치하는 패턴·제품 규격을 먼저 골라 둡니다.',
    setting: '온도: 변화 구간 60분 · 최소 데이터 수 5 · 최소 변화 0.5℃/시간(범위 920~940 폭 20 × 2.5%) / 경도(검사 때만 생김): 변화 구간 20개 · 최소 데이터 수 5',
    th: { OBSERVE: '8시간 초과 ~ 24시간 이내', CAUTION: '1시간 30분 초과 ~ 8시간 이내', WARNING: '0분 이상 ~ 1시간 30분 이내' },
    thNote: '단계마다 남은 시간 하나만 넣습니다(주의 24시간 · 경고 8시간 · 심각 1시간 30분). 24시간 이내면 주의, 8시간 이내면 경고, 1시간 30분 이내면(이미 벗어나면 0) 심각. 알림 시작 2회 · 알림 해제 3회.',
  },
  ISOLATION: {
    inds: [['워드', 'D820', '로 내 온도', '평균', '10분', '-'], ['워드', 'D820', '로 내 온도 흔들림', '변동폭(표준편차)', '30분', '-'],
      ['워드', 'D1100', '가스 유량', '평균', '10분', '-'], ['비트', 'B502', '자동운전', 'ON 비율', '10분', '-']],
    setting: '처음에는 기본값 그대로 두세요 (판정 단계 100 · 표본 256 · 난수 1 · 최소 학습 200행).',
    th: { OBSERVE: '이상(≥) 0.55', CAUTION: '이상(≥) 0.62', WARNING: '이상(≥) 0.70' },
    thNote: '새 모델에는 위 예시 값이 채워져 있습니다. 학습 뒤 점수 분포 표의 상위 5%·1%·0.1% 정도로 고칩니다.',
  },
};

// 구역별 등록 방법 (12-23 요청: 설명은 구역 이름 옆 ? 로) — 구역 설명 아래에 붙는다
const HOWTO = {
  기본: ['모델 이름을 입력합니다.', '대상 PLC를 고릅니다(저장 뒤에는 바꿀 수 없습니다).', '사용이면 판정 주기(알림 목록 화면에서 설정, 기본 10분)마다 판정합니다. 만들어 두고 미사용으로 둘 수도 있습니다.'],
  '대상 구간': {
    RULE: ['보통은 "전체"로 둡니다.', '온도가 안정된 때만 보려면 "유지 구간만"을 고르고 PV·설정값 주소와 허용값을 넣습니다.'],
    ISOLATION: ['보통은 "전체"로 둡니다.', '온도가 안정된 때만 보려면 "유지 구간만"을 고르고 PV·설정값 주소와 허용값을 넣습니다.'],
    TREND: ['"유지 구간만"을 권장합니다.', '자동운전 비트와 온도변경(진행) 비트를 고릅니다.', '온도변경이 끝난 뒤 기다릴 안정 대기(분)를 넣습니다(기본 10분).'],
  },
  지표: {
    RULE: ['[주소 추가]로 워드·비트 주소를 여러 개 고릅니다.', 'PLC 알람을 셀 때는 [알람 지표 추가]. 주소가 "전체(알람별)"이면 표에는 1행이지만 알람마다 따로 세고 판정·알림도 알람별로 남깁니다(주소 칸을 눌러 알람 하나만 고를 수도 있습니다).', '행마다 집계 방식과 구간을 고릅니다.'],
    ISOLATION: ['[주소 추가]로 함께 볼 워드·비트 주소를 여러 개 고릅니다.', '행마다 집계 방식과 구간을 고릅니다.', '저장 뒤 목록의 [평소 기간·학습]에서 학습해야 판정합니다.'],
  },
  '감시 값': ['[감시 값 설정]을 누릅니다.', '왼쪽에서 감시 값 1개(PLC 워드 / 경도 / 온도)를 고릅니다.', '오른쪽에서 상·하한(패턴 / 제품 규격 / 설정값 ± 허용폭 / 직접 입력)을 고르고 [적용].'],
  조건표: ['[조건 추가]를 누릅니다.', '조건마다 지표·비교·값을 넣습니다.', '맞은 조건 수 ÷ 전체 조건 수가 결과값(0~1)입니다.'],
  '변화 설정': ['상·하한은 2번에서 고른 것이 나옵니다([상·하한 설정]으로 바꿀 수 있습니다).', '구간 방식을 고릅니다 (계속 모이는 값은 최근 N분, 경도처럼 검사 때만 생기는 값은 최근 N개 값).', '최소 데이터 수를 넣습니다.', '최소 변화는 상·하한을 고르면 범위 폭 × 2.5%/시간으로 채워집니다. 이보다 느리게 움직이면 정상입니다.'],
  '격리 설정': ['처음에는 기본값 그대로 둡니다.', '저장 → 목록의 [평소 기간·학습]에서 평소 기간 지정 → [학습 실행].'],
  '평소 기간': ['먼저 이 창에서 [저장]합니다.', '목록의 [평소 기간·학습]에서 문제없이 가동된 기간을 추가합니다.', '[학습 실행]을 누르면 운영 중이 되어 판정을 시작합니다.'],
  '알림 기준': {
    RULE: ['단계마다 비교와 값을 넣습니다 (쓰지 않는 단계는 사용안함).', '알림 시작 횟수만큼 연속으로 넘으면 알림이 열리고, 알림 해제 횟수만큼 연속 정상이면 닫힙니다.'],
    ISOLATION: ['단계마다 비교와 값을 넣습니다 (쓰지 않는 단계는 사용안함).', '알림 시작 횟수만큼 연속으로 넘으면 알림이 열리고, 알림 해제 횟수만큼 연속 정상이면 닫힙니다.'],
    TREND: ['주의·경고·심각마다 남은 시간을 넣습니다(세 단계 모두, 심각 < 경고 < 주의). 분만 넣어도 됩니다(예: 0시간 30분).', '[미리보기]로 지금 값이면 어느 단계인지 확인합니다(저장되지 않음).', '알림 시작 횟수만큼 연속으로 넘으면 알림이 열리고, 알림 해제 횟수만큼 연속 정상이면 닫힙니다.'],
  },
};

/** 구역 이름 + ? (누르면 설명·등록 방법). 모달 밖으로 나가도 잘리지 않게 body 에 띄운다. */
// 구역 → 등록 순서 번호 (모달 위 순서와 같다). 대상 구간은 고르는 경우만이라 번호 없음
const STEP_NO = {
  RULE: { 기본: 1, 지표: 2, 조건표: 3, '알림 기준': 4 },
  TREND: { 기본: 1, '감시 값': 2, '변화 설정': 3, '알림 기준': 4 },
  ISOLATION: { 기본: 1, 지표: 2, '격리 설정': 3, '평소 기간': 4, '알림 기준': 5 },
};

function BlockHead({ method, title, help, exHead, exRows, exNote }) {
  const [pos, setPos] = useState(null);
  const btn = useRef(null);
  const pop = useRef(null);
  const how = Array.isArray(HOWTO[title]) ? HOWTO[title] : HOWTO[title]?.[method];
  useEffect(() => {
    if (!pos) return undefined;
    const off = (ev) => {
      if (btn.current?.contains(ev.target) || pop.current?.contains(ev.target)) return;
      setPos(null);
    };
    document.addEventListener('mousedown', off);
    return () => document.removeEventListener('mousedown', off);
  }, [pos]);
  const toggle = () => {
    if (pos) { setPos(null); return; }
    const r = btn.current.getBoundingClientRect();
    const w = exRows && exHead.length > 4 ? 720 : exRows && exHead.length > 3 ? 560 : 400;
    setPos({ top: r.bottom + 6, left: Math.max(8, Math.min(r.left, window.innerWidth - w - 16)), width: w });
  };
  return (
    <div className="det-bh">
      {STEP_NO[method]?.[title] ? <span className="det-bh-no">{STEP_NO[method][title]}</span> : null}
      <b>{title}</b>{title === T.scope && method !== 'TREND' && <span className="det-sub">(선택)</span>}
      <button type="button" ref={btn} className="det-help-btn" aria-expanded={!!pos} aria-label={`${title} 설명 보기`} onClick={toggle}>?</button>
      {pos && createPortal(
        <div ref={pop} className="det-help-pop" role="note" style={{ top: pos.top, left: pos.left, width: pos.width }}>
          <div className="det-help-title">{title}</div>
          <div>{help}</div>
          {how && (
            <>
              <div className="det-help-title" style={{ marginTop: 8 }}>등록 방법</div>
              <ol>{how.map((h) => <li key={h}>{h}</li>)}</ol>
            </>
          )}
          {(exRows || exNote) && <div className="det-help-title" style={{ marginTop: 8 }}>예시</div>}
          {exRows && (
            <table className="det-table det-help-ex">
              <thead><tr>{exHead.map((h) => <th key={h}>{h}</th>)}</tr></thead>
              <tbody>{exRows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{v}</td>)}</tr>)}</tbody>
            </table>
          )}
          {exNote && <div style={{ marginTop: 4 }}>{exNote}</div>}
        </div>,
        document.body,
      )}
    </div>
  );
}

// 추세 기준 (12-23) — 새 모델은 기준 없음(설정 창에서 고른다)
const EMPTY_BASIS = { basis: '', limitHi: '', limitLo: '', patternType: null, patternLo: null, patternHi: null, patternCol: null,
  specKey: null, setAddr: null, tolLo: '', tolHi: '', basisLabel: '' };

// 12-24 추세 알림 기준 — 단계마다 "남은 시간 N시간 M분 이내" 하나(서버 저장 op '<=', 값은 시간 소수). 3단계 필수, 0 < 심각 < 경고 < 주의
//   화면은 시간(h)·분(m) 두 칸, value = h + m/60 (분 단위로 반올림한 시간)
const filled = (v) => v !== '' && v !== null && v !== undefined && Number.isFinite(Number(v));
// 12-28 파트 2 수정 4 — 최근 N분이면 최소 변화를 "변화 구간 동안"으로 입력받고, 저장은 지금처럼 시간당(minSlope)
const r4 = (v) => Math.round(Number(v) * 1e4) / 1e4;
const r6 = (v) => Math.round(Number(v) * 1e6) / 1e6;
const perWin = (hourly, win) => (filled(hourly) && Number(win) > 0 ? r4((Number(hourly) * Number(win)) / 60) : '');
/** 저장할 시간당 값 — 구간 값을 고치지 않았으면 원래 값 그대로(다시 열고 저장해도 바뀌지 않게) */
const hourlyOf = (t) => {
  if (t.windowType === 'COUNT' || !t.slopeEdited) return t.minSlope;
  if (!filled(t.slopeWin)) return '';
  return Number(t.windowMin) > 0 ? r6((Number(t.slopeWin) * 60) / Number(t.windowMin)) : t.minSlope;
};
const isWhole = (v) => v === '' || (filled(v) && Number(v) >= 0 && Number.isInteger(Number(v)));
function splitHM(v) {
  if (!filled(v)) return { h: '', m: '' };
  const t = Math.max(0, Math.round(Number(v) * 60));
  return { h: String(Math.floor(t / 60)), m: String(t % 60) };
}
function joinHM(h, m) {
  if (h === '' && m === '') return '';
  if (!isWhole(h) || !isWhole(m)) return NaN;
  return Number(((Number(h || 0) * 60 + Number(m || 0)) / 60).toFixed(6));
}
function trendThError(ths) {
  for (const t of ths) {
    if (!isWhole(t.h ?? '')) return `${LEVEL_NAME[t.level]}: 시간은 0 이상의 정수로 넣으세요.`;
    if (!isWhole(t.m ?? '') || Number(t.m || 0) > 59) return `${LEVEL_NAME[t.level]}: 분은 0~59 사이 정수로 넣으세요.`;
  }
  const v = Object.fromEntries(ths.map((t) => [t.level, t.value]));
  if (!LEVELS.every((lv) => filled(v[lv]))) return '주의·경고·심각 남은 시간을 모두 넣으세요.';
  if (LEVELS.some((lv) => Number(v[lv]) <= 0)) return '남은 시간은 0보다 커야 합니다(최소 1분).';
  if (!(Number(v.WARNING) < Number(v.CAUTION) && Number(v.CAUTION) < Number(v.OBSERVE))) return '남은 시간은 심각 < 경고 < 주의 순서여야 합니다 (예: 심각 1시간 30분 · 경고 8시간 · 주의 24시간).';
  return null;
}
// 예시 칸 자동 계산 — 주의 "8시간 초과 ~ 24시간 이내" · 경고 "2시간 초과 ~ 8시간 이내" · 심각 "0분 이상 ~ 2시간 이내"
function trendThExample(ths, level) {
  const v = Object.fromEntries(ths.map((t) => [t.level, t.value]));
  const lower = { OBSERVE: 'CAUTION', CAUTION: 'WARNING' }[level];
  if (!filled(v[level])) return '-';
  if (!lower) return `0분 이상 ~ ${fmtHours(v[level])} 이내`;
  return filled(v[lower]) ? `${fmtHours(v[lower])} 초과 ~ ${fmtHours(v[level])} 이내` : `${fmtHours(v[level])} 이내`;
}
// 12-24 요청: 새 추세 모델은 예시 값 — 주의 24시간 · 경고 8시간 · 심각 1시간 30분, 알림 시작 2회 · 해제 3회
const TREND_TH_DEFAULT = { OBSERVE: 24, CAUTION: 8, WARNING: 1.5 };
// 12-24 요청: 새 모델은 예시 값으로 채워 둔다 — 규칙 이상 0.34 / 0.66 / 1, 격리 이상 0.55 / 0.62 / 0.70
const OP_TH_DEFAULT = {
  RULE: { OBSERVE: '0.34', CAUTION: '0.66', WARNING: '1' },
  ISOLATION: { OBSERVE: '0.55', CAUTION: '0.62', WARNING: '0.70' },
};
const trendTh = (level, value) => ({ level, op: '<=', value: filled(value) ? Number(value) : '', ...splitHM(value) });

function emptyForm(method, meta, plcCode) {
  const d = meta?.defaults ?? {};
  return {
    modelId: null, method, modelName: '', plcCode: plcCode || '', description: '', useYn: 'Y',
    // 12-24 추세 새 모델은 "유지 구간만(상태 비트)"가 기본 (요청서 수정 2)
    state: { cond: method === 'TREND' ? 'HOLD_BIT' : 'ALL', pv: '', sv: '', band: d.state?.band ?? 2, slopeMax: d.state?.slopeMax ?? 10,
      autoBit: '', changeBit: '', stableMin: d.state?.stableMin ?? 10 },
    alert: { persist: method === 'TREND' ? 2 : (d.alert?.persist ?? 3), release: d.alert?.release ?? 3 },
    indicators: [], conds: [],
    trend: { ...(d.trend ?? { windowType: 'MINUTES', windowMin: 60, windowCount: 20, minPoints: 5 }), ...EMPTY_BASIS, minSlope: '', slopeWin: '', slopeEdited: false },
    iso: { ...(d.iso ?? { n_estimators: 100, max_samples: 256, random_state: 1, min_train_rows: 200 }) },
    // 12-28 파트 3 R1 — Rule 비교 방식(COND 조건표 = 예전 그대로 / SETPOINT 설정값 ± 허용폭)
    rule: { ruleType: 'COND', setAddr: '', tol: 0, stableMin: d.rule?.stableMin ?? 10, unit: '',
      setTimeAddr: '', gapMin: d.rule?.gapMin ?? 2, arrivePv: '', arriveSv: '', arriveLevel: 'CAUTION', items: [], waitMin: d.rule?.waitMin ?? 60,
      combine: 'OR', minMin: d.rule?.minMin ?? 5, mergeMin: d.rule?.mergeMin ?? 10, endMin: d.rule?.endMin ?? 3, plans: [] },   // 12-29 파트 5 비가동 감지
    thresholds: LEVELS.map((level) => (method === 'TREND' ? trendTh(level, TREND_TH_DEFAULT[level])
      : OP_TH_DEFAULT[method] ? { level, op: '>=', value: OP_TH_DEFAULT[method][level] } : { level, op: '', value: '' })),
  };
}

// 12-29 파트 5 — 새 비가동 신호의 조건 기본값: 이름에 운전·자동·RUN·AUTO 가 있으면 OFF일 때, 아니면 ON일 때(사람이 바꿀 수 있음)
const DT_DAYS = ['월', '화', '수', '목', '금', '토', '일'];   // 0 = 월 … 6 = 일 (서버와 같음)
const dtWhen = (s) => (/RUN|AUTO|운전|자동/i.test(s || '') ? 'OFF' : 'ON');

function fromModel(m, meta) {
  const f = emptyForm(m.method, meta, m.plcCode);
  return {
    ...f, modelId: m.modelId, modelName: m.modelName, description: m.description || '', useYn: m.useYn, status: m.status,
    state: { ...f.state, ...m.state, pv: m.state?.pv || '', sv: m.state?.sv || '', autoBit: m.state?.autoBit || '', changeBit: m.state?.changeBit || '',
      stableMin: m.state?.stableMin ?? 10 },
    alert: { ...f.alert, ...m.alert },
    indicators: m.indicators.map((x, i) => ({ ...x, refAddress: x.refAddress || '', when: m.rule?.signals?.[i]?.when || '' })),
    conds: (m.conds ?? []).filter((c) => c.indicatorNo !== null && c.indicatorNo !== undefined)
      .map((c) => ({ indicatorNo: c.indicatorNo, op: c.op, value: c.value })),
    trend: m.trend ? { ...f.trend, ...m.trend, basis: m.trend.basis || 'FIXED', limitHi: m.trend.limitHi ?? '', limitLo: m.trend.limitLo ?? '',
      tolLo: m.trend.tolLo ?? '', tolHi: m.trend.tolHi ?? '', basisLabel: m.trend.basisLabel || '', minSlope: m.trend.minSlope ?? '',
      unit: m.trend.unit || '', slopeWin: perWin(m.trend.minSlope, m.trend.windowMin), slopeEdited: false } : f.trend,
    iso: m.iso ? { ...f.iso, ...m.iso } : f.iso,
    rule: m.rule ? { ...f.rule, ...m.rule, setAddr: m.rule.setAddr || '', tol: m.rule.tol ?? 0, stableMin: m.rule.stableMin ?? 10, unit: m.rule.unit || '',
      setTimeAddr: m.rule.setTimeAddr || '', gapMin: m.rule.gapMin ?? 2, arrivePv: m.rule.arrivePv || '', arriveSv: m.rule.arriveSv || '',
      arriveLevel: m.rule.arriveLevel || 'CAUTION', waitMin: m.rule.waitMin ?? 60,
      items: (m.rule.items || []).map((x) => ({ ...x, col: x.col || '', svAddr: x.svAddr || '', watch: x.watch || '', th: { ...(x.th || {}) } })) } : f.rule,
    thresholds: LEVELS.map((level) => {
      const t = (m.thresholds ?? []).find((x) => x.level === level);
      return m.method === 'TREND' ? trendTh(level, t?.value) : { level, op: t?.op || '', value: t?.value ?? '' };
    }),
  };
}

export default function DetModelPage({ method }) {
  const info = INFO[method];
  const toast = useToast();
  const confirm = useConfirm();
  const [meta, setMeta] = useState(null);
  const [plcs, setPlcs] = useState([]);
  const [filters, setFilters] = useState({ plc: '', useYn: '', q: '' });
  const [list, setList] = useState({ items: [], total: 0 });
  const [loading, setLoading] = useState(false);
  const [form, setForm] = useState(null);
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const [picker, setPicker] = useState(null);
  const [detail, setDetail] = useState(null);
  const [periods, setPeriods] = useState(null);

  useEffect(() => {
    detApi.meta().then(setMeta).catch((e) => toast.error(getErrorMessage(e)));
    detApi.plcs().then((d) => setPlcs(d?.items ?? [])).catch((e) => toast.error(getErrorMessage(e)));
  }, [toast]);

  const load = useStableCallback(async () => {
    setLoading(true);
    try {
      const d = await detApi.models({ method, plc: filters.plc || undefined, useYn: filters.useYn || undefined, q: filters.q || undefined });
      setList({ items: d?.items ?? [], total: d?.total ?? 0 });
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setLoading(false);
    }
  });
  useEffect(() => { load(); }, [method, load]);

  const openNew = () => { setErrors({}); setForm(emptyForm(method, meta, filters.plc || plcs[0]?.plcCode)); };
  const openEdit = useStableCallback(async (row) => {
    try {
      const d = await detApi.model(row.modelId);
      setErrors({});
      setForm(fromModel(d.model, meta));
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });
  const openDetail = useStableCallback(async (row) => {
    try {
      setDetail(await detApi.model(row.modelId));
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });
  const openPeriods = useStableCallback((row) => setPeriods({ modelId: row.modelId, name: row.modelName }));
  const remove = useStableCallback(async (row) => {
    if (!(await confirm(`'${row.modelName}' 모델을 삭제할까요? 판정 결과와 알림 이력은 남습니다.`))) return;
    try {
      await detApi.remove(row.modelId);
      toast.success('삭제했습니다.');
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });

  const columns = useMemo(() => [
    { title: 'No', field: 'no', width: 56, hozAlign: 'center', headerSort: false },
    { title: '모델명', field: 'modelName', minWidth: 200, formatter: gridFormatters.bold },
    { title: '대상 PLC', field: 'plcName', width: 150 },
    { title: '지표', field: 'indicatorCount', width: 60, hozAlign: 'center' },
    { title: '상태', field: 'statusName', width: 96, hozAlign: 'center' },
    { title: '최근 판정', field: 'lastBase', width: 130, hozAlign: 'center', formatter: (c) => c.getValue() || '-' },
    { title: info.value, field: 'lastValue', width: 110, hozAlign: 'right', formatter: (c) => fmtNum(c.getValue()) },
    { title: '단계', field: 'lastLevel', width: 90, hozAlign: 'center', formatter: (c) => LEVEL_NAME[c.getValue()] || '-' },
    { title: '열린 알림', field: 'alertLevel', width: 84, hozAlign: 'center', formatter: (c) => (c.getValue() ? LEVEL_NAME[c.getValue()] : '-') },
    { title: '사용', field: 'useYn', width: 72, hozAlign: 'center', formatter: gridFormatters.useYn, formatterParams: { labels: ['사용', '미사용'] } },
    { title: '수정일', field: 'updatedAt', width: 130, hozAlign: 'center' },
    {
      title: '관리', width: method === 'ISOLATION' ? 300 : 210, hozAlign: 'center', headerSort: false,
      formatter: gridFormatters.actions(() => [
        { label: '수정', onClick: openEdit },
        method === 'ISOLATION' && { label: T.periodTrain, onClick: openPeriods },
        { label: '결과·이력', onClick: openDetail },
        { label: '삭제', variant: 'red', onClick: remove },
      ]),
    },
  ], [info.value, method, openEdit, openPeriods, openDetail, remove]);

  // ===== 폼 편집 =====
  const set = (path, v) => setForm((f) => {
    const n = { ...f };
    const [a, b] = path.split('.');
    if (b) n[a] = { ...f[a], [b]: v }; else n[a] = v;
    return n;
  });
  const setInd = (i, key, v) => setForm((f) => ({ ...f, indicators: f.indicators.map((x, j) => (j === i ? { ...x, [key]: v } : x)) }));
  const addInds = (tags) => {
    setForm((f) => {
      const add = tags.map((t) => ({
        sourceType: t.kind === 'BIT' || t.kind === 'ALARM' ? 'BIT' : 'WORD', address: t.address, refAddress: '',   // 12-29 비가동 신호는 알람 비트도 된다
        aggMethod: t.kind === 'BIT' || t.kind === 'ALARM' ? 'ON_RATIO' : 'MEAN', aggWindowMin: 10, label: t.comment || t.address,
      }));
      if (method === 'TREND' || f.rule?.ruleType === 'SETPOINT') return { ...f, indicators: add.filter((x) => method === 'TREND' || x.sourceType === 'WORD').slice(0, 1) };
      if (f.rule?.ruleType === 'PROGRESS') return { ...f, indicators: add.filter((x) => x.sourceType === 'BIT').slice(0, 1) };
      if (f.rule?.ruleType === 'DOWNTIME') {
        const more = add.filter((x) => x.sourceType === 'BIT' && !f.indicators.some((y) => y.address === x.address)).map((x) => ({ ...x, when: dtWhen(x.label) }));
        return { ...f, indicators: [...f.indicators, ...more].slice(0, 10) };
      }
      return { ...f, indicators: [...f.indicators, ...add], conds: withConds(f, add.length) };
    });
    setPicker(null);
  };
  // 12-23 사용자 요청: 규칙은 넣은 지표가 조건표에도 똑같이 한 행씩 나온다(비교·값은 사람이 채운다)
  const withConds = (f, n) => (method === 'RULE'
    ? [...f.conds, ...Array.from({ length: n }, (_, j) => ({ indicatorNo: f.indicators.length + j, op: '>', value: '' }))]
    : f.conds);
  const addAlarm = () => setForm((f) => ({
    ...f, indicators: [...f.indicators, { sourceType: 'ALARM', address: null, refAddress: '', aggMethod: 'COUNT', aggWindowMin: 60, label: '알람 전체' }],
    conds: withConds(f, 1),
  }));
  const removeInd = (i) => setForm((f) => ({
    ...f,
    indicators: f.indicators.filter((_, j) => j !== i),
    conds: f.conds.filter((c) => Number(c.indicatorNo) !== i).map((c) => ({ ...c, indicatorNo: Number(c.indicatorNo) > i ? Number(c.indicatorNo) - 1 : c.indicatorNo })),
  }));
  // DB 칸(경도·온도 이력) — 추세는 지표 1개라 바꿔 넣는다. 검사할 때만 생기는 값이라 '최근 N개 값'으로, 한계가 비었으면 기준값으로
  const addDb = (t, c) => {
    setPicker(null);
    setForm((f) => {
      const tr = { ...f.trend };
      if (tr.limitHi === '' && tr.limitLo === '' && (c.limitLo != null || c.limitHi != null)) {
        tr.limitLo = c.limitLo ?? '';
        tr.limitHi = c.limitHi ?? '';
      }
      if (t.table === 'bot_prc_spc' && tr.windowType !== 'COUNT') {
        tr.windowType = 'COUNT';
        tr.windowCount = tr.windowCount || 20;
      }
      return {
        ...f, trend: tr,
        indicators: [{ sourceType: 'DB', address: c.column, refAddress: t.table, aggMethod: 'LAST', aggWindowMin: 1440, label: `${c.label} (${t.name})` }],
      };
    });
  };
  // 추세 감시 값 + 기준 (12-23) — 지표 1개를 바꿔 넣고 기준을 추세 설정에 담는다. 경도(검사 때만 생김)는 '최근 N개 값'으로
  const setTrend = (ind, t, isSpc, width) => {
    setPicker(null);
    setForm((f) => {
      const tr = { ...f.trend, ...t };
      // 12-24 최소 기울기 기본값 = 범위 폭 × 2.5%/시간 (기준을 고를 때마다 다시 채운다, 바꿔 넣을 수 있음)
      if (width > 0) {
        tr.minSlope = Math.round(width * 0.025 * 10000) / 10000;
        tr.slopeWin = perWin(tr.minSlope, tr.windowMin);
        tr.slopeEdited = false;
      }
      if (isSpc && tr.windowType !== 'COUNT') { tr.windowType = 'COUNT'; tr.windowCount = tr.windowCount || 20; }
      return { ...f, trend: tr, indicators: [ind] };
    });
  };
  const pickOne = (t) => {
    const p = picker;
    setPicker(null);
    if (!p || !t) return;
    // 12-23: 추세 [주소 추가]는 한 개 고르기 창 — 대상(target)이 없으면 지표로 넣는다(전에는 여기서 오류가 나 안 들어갔다)
    if (!p.target) { addInds([t]); return; }
    if (['setAddr', 'setTimeAddr', 'arrivePv', 'arriveSv'].includes(p.target)) { set(`rule.${p.target}`, t.address); return; }
    if (p.target.startsWith('itemWatch:') || p.target.startsWith('itemSv:')) {      // 12-28 파트 3 R3 패턴 규칙 항목
      const i = Number(p.target.split(':')[1]);
      const key = p.target.startsWith('itemWatch:') ? 'watch' : 'svAddr';
      setForm((f) => ({ ...f, rule: { ...f.rule, items: f.rule.items.map((x, j) => (j === i
        ? { ...x, [key]: t.address, label: key === 'watch' && !x.label ? (t.comment || t.address).slice(0, 50) : x.label } : x)) } }));
      return;
    }
    if (p.target === 'pv' || p.target === 'sv' || p.target === 'autoBit' || p.target === 'changeBit') set(`state.${p.target}`, t.address);
    else if (p.target.startsWith('ref:')) setInd(Number(p.target.slice(4)), 'refAddress', t.address);
    else if (p.target.startsWith('alarm:')) {
      const i = Number(p.target.slice(6));
      setForm((f) => ({ ...f, indicators: f.indicators.map((x, j) => (j === i ? { ...x, address: t.address, label: t.comment || t.address } : x)) }));
    }
  };

  const bodyOf = () => ({
    ...form,
    // 12-28 파트 2 수정 2 — Limit Approach 대상 구간은 고르지 않는다: 최근 N분 = 유지 구간만, 최근 N개 값(검사 값) = 해당 없음(전체). 서버도 같게 정한다
    ...(method === 'TREND' ? (() => {
      const { slopeWin, slopeEdited, ...tr } = form.trend;
      return { state: { ...form.state, cond: tr.windowType === 'COUNT' ? 'ALL' : 'HOLD_BIT' }, trend: { ...tr, minSlope: hourlyOf(form.trend) } };
    })() : {}),
    indicators: form.indicators.map((x) => ({ ...x, refAddress: x.refAddress || null })),
    thresholds: method === 'TREND'
      ? form.thresholds.filter((t) => filled(t.value)).map(({ level, value }) => ({ level, op: '<=', value }))
      : form.thresholds.filter((t) => t.op || t.value !== '').map(({ level, op, value }) => ({ level, op, value })),
    // 12-28 파트 3 R1 — 설정값 비교: 조건표 없음, 대상 구간 '전체', 단계 기준 = 차이 ≥ N (단위는 서버가 수집기 표에서 정한다)
    ...(method === 'RULE' && form.rule?.ruleType === 'SETPOINT' ? {
      conds: [], state: { ...form.state, cond: 'ALL' }, rule: { ...form.rule, unit: '' },
      thresholds: form.thresholds.filter((t) => filled(t.value)).map(({ level, value }) => ({ level, op: '>=', value })),
    } : {}),
    ...(method === 'RULE' && form.rule?.ruleType === 'PATTERN' ? {
      conds: [], thresholds: [], state: { ...form.state, cond: 'ALL' },
      indicators: form.rule.items.map((x) => ({ sourceType: 'WORD', address: x.watch || null, refAddress: null, aggMethod: 'LAST', aggWindowMin: 10, label: x.label || x.watch || '' })),
      rule: { ruleType: 'PATTERN', waitMin: form.rule.waitMin, items: form.rule.items.map((x) => ({ ...x, unit: undefined })) },
    } : {}),
    ...(method === 'RULE' && form.rule?.ruleType === 'PROGRESS' ? {
      conds: [], state: { ...form.state, cond: 'ALL' }, rule: { ...form.rule, unit: '' },
      thresholds: form.thresholds.filter((t) => filled(t.value)).map(({ level, value }) => ({ level, op: '>', value })),
    } : {}),
    // 12-29 파트 5 — 비가동 감지: 조건표·단계 없음, 신호(비트)마다 비가동 조건
    ...(method === 'RULE' && form.rule?.ruleType === 'DOWNTIME' ? {
      conds: [], thresholds: [], state: { ...form.state, cond: 'ALL' },
      indicators: form.indicators.map((x) => ({ indicatorId: x.indicatorId, sourceType: 'BIT', address: x.address, refAddress: null, aggMethod: 'ON_RATIO', aggWindowMin: 10, label: x.label || x.address })),
      rule: { ruleType: 'DOWNTIME', signals: form.indicators.map((x) => ({ when: x.when || '' })), combine: form.rule.combine,
        minMin: form.rule.minMin, mergeMin: form.rule.mergeMin, endMin: form.rule.endMin, plans: form.rule.plans },
    } : {}),
  });
  // 화면에서도 같은 규칙으로 먼저 막는다(서버가 최종 검증)
  const clientCheck = () => {
    if (method !== 'TREND') return true;
    const msg = trendThError(form.thresholds);
    if (msg) { setErrors({ thresholds: msg }); toast.error(msg); return false; }
    return true;
  };
  const [preview, setPreview] = useState(null);
  const runPreview = async () => {
    setErrors({});
    if (!clientCheck()) return;
    setBusy(true);
    try {
      setPreview(await detApi.trendPreview(bodyOf()));
    } catch (e) {
      const f = e?.data?.fields;
      if (f) setErrors(f);
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    setErrors({});
    if (!clientCheck()) return;
    setBusy(true);
    try {
      const body = bodyOf();
      const r = await detApi.save(body);
      toast.success(r?.created ? `등록했습니다. 다음 판정(${meta?.stepMin ?? 10}분 주기)부터 결과가 쌓입니다.` : (r?.retrainNeeded ? '저장했습니다. 지표·설정이 바뀌어 재학습이 필요합니다.' : '저장했습니다.'));
      setForm(null);
      load();
    } catch (e) {
      const f = e?.data?.fields;
      if (f) setErrors(f);
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const intro = (
    <div className="det-intro">
      <div className="det-intro-title">{info.name}</div>
      <div className="det-intro-row"><b>무엇</b><span>{info.what}</span></div>
      <div className="det-intro-row"><b>언제</b><span>{info.use}</span></div>
      <div className="det-intro-row"><b>공통</b><span>{meta?.stepMin ?? 10}분마다(판정 주기) 판정해 결과를 모두 저장합니다. 주의·경고·심각 기준을 연속으로 넘으면 알림이 열리고, 알림 뒤 문제(PLC 알람 등)가 발생했는지 자동으로 판정합니다.</span></div>
    </div>
  );
  const filterFields = [
    { name: 'plc', label: '대상 PLC', type: 'select', width: 200, options: [{ value: '', label: '전체' }, ...plcs.map((p) => ({ value: p.plcCode, label: `${p.plcName} (${p.plcCode})` }))] },
    { name: 'useYn', label: '사용 여부', type: 'select', options: [{ value: '', label: '전체' }, { value: 'Y', label: '사용' }, { value: 'N', label: '미사용' }] },
    { name: 'q', label: '모델명', type: 'text', width: 180, placeholder: '모델명' },
  ];

  return (
    <Page>
      <PageHeader
        actions={(
          <>
            <button type="button" className="ui-btn" onClick={load}><IconRefresh size={15} />새로고침</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={openNew} disabled={!meta || !plcs.length}><IconPlus size={15} />모델 등록</button>
          </>
        )}
      />
      <FilterBar intro={intro} fields={filterFields} values={filters}
        onChange={(name, v) => setFilters((f) => ({ ...f, [name]: v }))} onSearch={load} />
      <Panel title={`${info.name} 목록`} count={list.total}>
        <DataGrid columns={columns} data={list.items} loading={loading} index="modelId" onRowDblClick={openEdit} />
      </Panel>

      {form && (
        <ModelForm method={method} info={info} meta={meta} plcs={plcs} form={form} errors={errors} busy={busy}
          set={set} setInd={setInd} setForm={setForm} addAlarm={addAlarm} removeInd={removeInd}
          openPicker={setPicker} onSave={save} onPreview={runPreview} onClose={() => setForm(null)} />
      )}
      {preview && <PreviewModal data={preview} onClose={() => setPreview(null)} />}
      {picker?.db && form && <DbPicker plcCode={form.plcCode} onClose={() => setPicker(null)} onPick={addDb} />}
      {picker?.trend && form && (
        <TrendPicker plcCode={form.plcCode} indicator={form.indicators[0]} trend={form.trend} onClose={() => setPicker(null)} onPick={setTrend} />
      )}
      {picker && !picker.db && !picker.trend && form && (
        <TagPicker plcCode={form.plcCode} multi={picker.multi} kinds={picker.kinds} title={picker.title}
          onClose={() => setPicker(null)} onPick={(tags) => (picker.multi ? addInds(tags) : pickOne(tags[0]))} />
      )}
      {detail && <DetailModal data={detail} info={info} onClose={() => setDetail(null)} />}
      {periods && <PeriodModal target={periods} onClose={() => { setPeriods(null); load(); }} />}
    </Page>
  );
}

function ModelForm({ method, info, meta, plcs, form, errors, busy, set, setInd, setForm, addAlarm, removeInd, openPicker, onSave, onPreview, onClose }) {
  const trend = method === 'TREND';
  const stepMin = meta?.stepMin ?? 10;
  const condCodes = meta?.stateByMethod?.[method];
  const stateConds = (meta?.stateConds ?? []).filter((s) => !condCodes || condCodes.includes(s.code));
  const mins = (n) => (Number(n) >= 1 ? `= ${Number(n) * stepMin}분` : '');
  // 12-28 파트 2 수정 4 — 최소 변화(구간 동안) ↔ 시간당
  const unit = form.trend.unit || '';
  const setTr = (patch) => setForm((f) => ({ ...f, trend: { ...f.trend, ...patch } }));
  const onWindowType = (v) => setForm((f) => {
    const h = hourlyOf(f.trend);
    return { ...f, trend: { ...f.trend, windowType: v, windowCount: f.trend.windowCount || 20, minSlope: h, slopeWin: perWin(h, f.trend.windowMin), slopeEdited: false } };
  });
  // 구간 길이를 바꾸면 "구간 동안 변화" 값은 그대로 두고 시간당 값이 다시 계산된다
  const onWindowMin = (v) => setForm((f) => ({ ...f, trend: { ...f.trend, windowMin: v, slopeEdited: f.trend.slopeEdited || filled(f.trend.slopeWin) } }));
  const hourNow = hourlyOf(form.trend);
  // 12-24 추세 알림 기준 시간·분 칸 → value(시간 소수)
  const setHM = (i, key, raw) => setForm((f) => ({ ...f, thresholds: f.thresholds.map((y, j) => {
    if (j !== i) return y;
    const nx = { ...y, op: '<=', [key]: raw };
    return { ...nx, value: joinHM(nx.h ?? '', nx.m ?? '') };
  }) }));
  const e = errors;
  // 12-24 격리 점수 분포 — 수정 화면에서만 불러온다. 입력값을 바꾸면 선·상위 %만 다시 계산(서버 안 부름)
  const iso = method === 'ISOLATION';
  const [distSrc, setDistSrc] = useState('operate');
  const [distDays, setDistDays] = useState(7);
  const [dist, setDist] = useState(null);
  const [distLoading, setDistLoading] = useState(false);
  const [inMode, setInMode] = useState('score');
  useEffect(() => {
    if (!iso || !form.modelId) { setDist(null); return undefined; }
    let live = true;
    setDistLoading(true);
    detApi.scoreDist(form.modelId, distDays, distSrc).then((d) => { if (live) setDist(d); })
      .catch(() => { if (live) setDist(null); })
      .finally(() => { if (live) setDistLoading(false); });
    return () => { live = false; };
  }, [iso, form.modelId, distDays, distSrc]);
  const pctOn = inMode === 'pct' && !!dist?.count;
  const setTh = (i, patch) => setForm((f) => ({ ...f, thresholds: f.thresholds.map((y, j) => (j === i ? { ...y, ...patch } : y)) }));
  // 상위 % 입력 → 그 분포의 점수로 환산해 value 에 넣는다(저장은 늘 점수)
  const setPct = (i, raw) => {
    const sc = raw !== '' && Number(raw) > 0 && Number(raw) <= 100 ? scoreAtTop(dist, Number(raw) / 100) : null;
    setTh(i, { pct: raw, ...(sc !== null ? { value: String(Number(sc.toFixed(3))), op: form.thresholds[i].op || '>=' } : {}) });
  };
  const isoPreview = (
    <HoverPop label={T.preview} width={720} ariaLabel="점수 분포 미리보기">
      <IsoScoreView dist={dist} loading={distLoading} thresholds={form.thresholds} src={distSrc} setSrc={setDistSrc}
        days={distDays} setDays={setDistDays} saved={!!form.modelId} />
    </HoverPop>
  );
  const ops = meta?.ops ?? [];
  const agg = meta?.agg ?? {};
  const windows = meta?.windows ?? {};
  const editing = !!form.modelId;
  const st = form.state;
  // 12-28 파트 3 R1 — 설정값 ± 허용폭
  const sp = method === 'RULE' && form.rule?.ruleType === 'SETPOINT';
  const pg = method === 'RULE' && form.rule?.ruleType === 'PROGRESS';     // 12-28 파트 3 R2 진행 비트
  const pt = method === 'RULE' && form.rule?.ruleType === 'PATTERN';      // 12-28 파트 3 R3 패턴 규칙(LOT 단위)
  const dt = method === 'RULE' && form.rule?.ruleType === 'DOWNTIME';      // 12-29 파트 5 비가동 감지
  const fixedScope = sp || pg || pt || dt;
  const dtOk = dt && form.indicators.length > 0 && form.indicators.every((x) => x.when);
  const setPlan = (i, patch) => setForm((f) => ({ ...f, rule: { ...f.rule, plans: f.rule.plans.map((p, j) => (j === i ? { ...p, ...patch } : p)) } }));
  const togglePlanDay = (i, d) => setForm((f) => ({ ...f, rule: { ...f.rule, plans: f.rule.plans.map((p, j) => (j === i
    ? { ...p, days: p.days.includes(d) ? p.days.filter((x) => x !== d) : [...p.days, d].sort() } : p)) } }));
  const addPlan = () => setForm((f) => ({ ...f, rule: { ...f.rule, plans: [...(f.rule.plans || []), { days: [0, 1, 2, 3, 4], from: '12:00', to: '13:00' }] } }));
  const delPlan = (i) => setForm((f) => ({ ...f, rule: { ...f.rule, plans: f.rule.plans.filter((_, j) => j !== i) } }));
  const setWhen = (i, v) => setInd(i, 'when', v);
  const [pcols, setPcols] = useState([]);
  useEffect(() => {
    if (!pt || !form.plcCode) { setPcols([]); return undefined; }
    let on = true;
    detApi.patternCols(form.plcCode).then((d) => { if (on) setPcols(d?.items ?? []); }).catch(() => { if (on) setPcols([]); });
    return () => { on = false; };
  }, [pt, form.plcCode]);
  const setItem = (i, patch) => setForm((f) => ({ ...f, rule: { ...f.rule, items: f.rule.items.map((x, j) => (j === i ? { ...x, ...patch } : x)) } }));
  const setItemTh = (i, lv, v) => setForm((f) => ({ ...f, rule: { ...f.rule, items: f.rule.items.map((x, j) => (j === i ? { ...x, th: { ...x.th, [lv]: v } } : x)) } }));
  const addItem = () => setForm((f) => ({ ...f, rule: { ...f.rule, items: [...f.rule.items, { label: '', watch: '', source: 'PATTERN', col: '', svAddr: '', tol: '', th: { OBSERVE: '', CAUTION: '', WARNING: '' } }] } }));
  const delItem = (i) => setForm((f) => ({ ...f, rule: { ...f.rule, items: f.rule.items.filter((_, j) => j !== i) } }));
  const ptOk = pt && form.rule.items.length > 0 && form.rule.items.every((x) => x.watch && (x.source === 'PATTERN' ? x.col : x.svAddr));
  const ptTh = pt && form.rule.items.length > 0 && form.rule.items.every((x) => Object.values(x.th || {}).some((v) => filled(v)));
  const ruleTypes = meta?.ruleTypes ?? [{ code: 'COND', name: '조건표' }, { code: 'SETPOINT', name: '설정값 ± 허용폭' }, { code: 'PROGRESS', name: '진행 비트(승온·강온)' }];
  const watchAddr = sp ? form.indicators[0]?.address : pg ? form.rule.arrivePv : null;
  const svAddr = sp ? form.rule.setAddr : pg ? form.rule.arriveSv : null;
  const stAddr = pg ? form.rule.setTimeAddr : null;
  const [cur, setCur] = useState(null);
  useEffect(() => {
    if (!fixedScope || !form.plcCode || (!watchAddr && !svAddr && !stAddr)) { setCur(null); return undefined; }
    let on = true;
    detApi.tagValues(form.plcCode, [watchAddr, svAddr, stAddr].filter(Boolean).join(','))
      .then((d) => { if (on) setCur(d); }).catch(() => { if (on) setCur(null); });
    return () => { on = false; };
  }, [fixedScope, form.plcCode, watchAddr, svAddr, stAddr]);
  const uW = cur?.units?.[watchAddr] || '';
  const uS = cur?.units?.[svAddr] || '';
  const unitR = uW || uS || form.rule?.unit || '';
  const vW = cur?.values?.[watchAddr];
  const vS = cur?.values?.[svAddr];
  const curText = !watchAddr || !svAddr ? '감시 값과 설정값 태그를 고르면 지금 값이 보입니다.'
    : `지금 감시 값 ${vW == null ? '-' : fmtNum(vW)} · 설정값 ${vS == null ? '읽을 수 없음' : fmtNum(vS)}${unitR ? ` ${unitR}` : ''}`
      + (vW != null && vS != null ? ` · 차이 ${vW - vS > 0 ? '+' : ''}${fmtNum(vW - vS)}` : '')
      + (uW && uS && uW !== uS ? ` — 단위가 다릅니다(${uW} / ${uS}). 저장할 수 없습니다.` : '');
  const vT = cur?.values?.[stAddr];
  const pgText = `지금 설정시간 ${!stAddr ? '-' : vT == null ? '읽을 수 없음' : `${fmtNum(vT)}분`}`
    + (watchAddr && svAddr ? ` · 도달 확인 감시 값 ${vW == null ? '-' : fmtNum(vW)} / 목표 ${vS == null ? '-' : fmtNum(vS)}${unitR ? ` ${unitR}` : ''}` : ' · 도달 확인 안 함');
  const shortMargin = pg && form.thresholds.some((t) => filled(t.value) && Number(t.value) < stepMin);
  const PG_TH = { OBSERVE: 10, CAUTION: 30, WARNING: 60 };
  const setRuleType = (v) => setForm((f) => ({
    ...f, rule: { ...f.rule, ruleType: v },
    indicators: v === 'PATTERN' ? [] : v === 'SETPOINT' ? f.indicators.filter((x) => x.sourceType === 'WORD').slice(0, 1)
      : v === 'PROGRESS' ? f.indicators.filter((x) => x.sourceType === 'BIT').slice(0, 1)
      : v === 'DOWNTIME' ? f.indicators.filter((x) => x.sourceType === 'BIT').slice(0, 10).map((x) => ({ ...x, when: x.when || dtWhen(x.label) })) : f.indicators,
    conds: v !== 'COND' ? [] : f.indicators.map((_, j) => ({ indicatorNo: j, op: '>', value: '' })),
    thresholds: LEVELS.map((level) => (v === 'SETPOINT' ? { level, op: '>=', value: '' }
      : v === 'PROGRESS' ? { level, op: '>', value: PG_TH[level] } : { level, op: '>=', value: OP_TH_DEFAULT.RULE[level] })),
  }));
  const isCount = form.trend.windowType === 'COUNT';
  const firstMin = Number(st.stableMin || 0) + Number(form.trend.windowMin || 0);
  const ex = EX[method];
  // 표가 비었을 때는 표 안에 회색 예시 행. 예시는 구역 이름 옆 ? 안에도 늘 있다(채운 뒤에도 참고)
  const exInd = !form.indicators.length;
  const exCond = !form.conds.length;
  const thRows = LEVELS.map((lv) => [LEVEL_NAME[lv], ex.th[lv]]);
  // 등록 순서 (12-23 요청: 모달 위에 모델별 순서) — 채운 단계는 ✓ (12-24 명명 규칙: 단어 하나씩)
  const hasTh = method === 'TREND' ? !trendThError(form.thresholds) : pt ? ptTh : form.thresholds.some((t) => t.op && t.value !== '');
  const steps = {
    RULE: dt ? [[T.basic, !!form.modelName.trim()], [T.dtSignals, dtOk], [T.ruleType, true]] : [[T.basic, !!form.modelName.trim()], pt ? [T.patternItems, ptOk] : [T.indicator, form.indicators.length > 0], (sp ? [T.ruleType, !!form.rule.setAddr] : pg ? [T.ruleType, !!form.rule.setTimeAddr] : pt ? [T.ruleType, true] : [T.condTable, form.conds.length > 0]), [T.alertRule, hasTh]],
    TREND: [[T.basic, !!form.modelName.trim()], [T.watch, form.indicators.length === 1 && !!form.trend.basis],
      [T.trend, form.indicators.length === 1 && !!form.trend.basis], [T.alertRule, hasTh]],
    ISOLATION: [[T.basic, !!form.modelName.trim()], [T.indicator, form.indicators.length > 0], [T.isoSet, form.indicators.length > 0],
      [T.period, form.status === 'ACTIVE'], [T.alertRule, hasTh]],
  }[method];
  return (
    <Modal open title={`${info.name} ${editing ? '수정' : '등록'}`} onClose={onClose} width={1600} busy={busy} fit
      footer={<>
        {trend && <button type="button" className="ui-btn" onClick={onPreview} disabled={busy || form.indicators.length !== 1 || !form.trend.basis}
          title={`${HELP.preview} (저장하지 않음)`}>{T.preview}</button>}
        <button type="button" className="ui-btn ui-btn-primary" onClick={onSave} disabled={busy}>저장</button>
      </>}>
      <ol className="det-steps" aria-label="등록 순서">
        {steps.map(([label, done], i) => (
          <li key={label} className={done ? 'is-done' : ''}><b>{i + 1}</b>{label}{done && <span className="det-step-done" aria-label="완료">✓</span>}</li>
        ))}
      </ol>
      <div className="det-form">
        <div className="det-cols">
          {/* 등록 순서대로: 왼쪽 위 1 기본 → 그 아래 2 지표 → 오른쪽 위 3 방식별(조건표/추세/격리) → 그 아래 알림 기준 */}
          <div className="det-col">
            <div className="det-block">
              <BlockHead method={method} title="기본" help={<>대상은 수집기에서 값을 모으는 PLC입니다. 감지 방식과 대상은 만든 뒤 바꿀 수 없습니다.</>} />
              <div className="det-block-body det-grid2">
                <label className="det-f"><span>모델 이름 *</span>
                  <input value={form.modelName} maxLength={100} onChange={(x) => set('modelName', x.target.value)} />{fieldError(e, 'modelName')}</label>
                <label className="det-f"><span>대상 PLC *</span>
                  <select value={form.plcCode} disabled={editing} onChange={(x) => setForm((f) => ({ ...f, plcCode: x.target.value, indicators: [], conds: [], state: { ...f.state, pv: '', sv: '' } }))}>
                    {plcs.map((p) => <option key={p.plcCode} value={p.plcCode}>{p.plcName} ({p.plcCode})</option>)}
                  </select>{fieldError(e, 'plcCode')}</label>
                <label className="det-f"><span>설명</span>
                  <input value={form.description} maxLength={500} onChange={(x) => set('description', x.target.value)} />{fieldError(e, 'description')}</label>
                <label className="det-f"><span>사용 여부</span>
                  <select value={form.useYn} onChange={(x) => set('useYn', x.target.value)}><option value="Y">사용({stepMin}분마다 판정)</option><option value="N">미사용</option></select></label>
              </div>
            </div>
            <div className="det-block">
              <BlockHead method={method} title={T.scope} help={trend
                ? <>{HELP.scope} 승온·강온 중에는 값이 크게 움직여 한계에 곧 닿는 것처럼 보이기 때문입니다.<br /><br /><b>유지 구간만</b>: 자동운전 비트가 ON 이고 온도변경(진행) 비트가 OFF 이며, 온도변경이 끝난 뒤 안정 대기 시간이 지났을 때만 판정합니다. 유지 구간에 들어간 뒤 변화 구간(최근 N분)이 다 차야 첫 판정을 하고, 그 전에는 "대상 외"입니다. PV 값으로 유지 여부를 정하지 않습니다.<br /><br />Limit Approach는 대상 구간을 고르지 않습니다. 최근 N분이면 <b>유지 구간만</b>, 경도처럼 검사할 때만 생기는 값(최근 N개 값)이면 <b>해당 없음</b>입니다.</>
                : <>어느 운전 상태일 때만 판정할지 정합니다. 승온·강온 중이면 판정하지 않고 "대상 외"로 남깁니다. 유지 구간만: 최근 10분 동안 설정값의 최대−최소가 허용 안이고, PV 기울기(시간당) 절댓값이 허용 안이면 유지로 봅니다.</>} />
              <div className="det-block-body">
                {trend || fixedScope ? (
                  <div className="det-scope-fixed"><b>{fixedScope ? '해당 없음' : isCount ? '해당 없음(검사 값)' : T.scopeHold}</b></div>
                ) : (
                  <div className="det-radio">
                    {stateConds.map((s) => (
                      <label key={s.code}><input type="radio" checked={st.cond === s.code} onChange={() => set('state.cond', s.code)} />{s.name}</label>
                    ))}
                  </div>
                )}
                {sp && <div className="det-sub">설정값 비교는 대상 구간 대신 "설정값이 바뀐 뒤 안정 대기"를 씁니다.</div>}
                {pg && <div className="det-sub">진행 비트가 ON 인 동안의 시간과 꺼진 직후의 도달만 봅니다.</div>}
                {pt && <div className="det-sub">작업(LOT) 진행 중에만 판정합니다. 작업 시작 후 대기 시간 동안은 판정하지 않습니다.</div>}
                {dt && <div className="det-sub">비가동 신호만 봅니다. {stepMin}분마다 지난 신호 변화를 읽어 비가동 시작·종료 시각을 잡습니다.</div>}
                {trend && isCount && (
                  <div className="det-sub">검사할 때만 생기는 값이라 운전 상태와 관계없이 최근 {form.trend.windowCount || 'N'}개 값으로 판정합니다.</div>
                )}
                {(trend ? !isCount : st.cond === 'HOLD_BIT') && (
                  <div className="det-grid2" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
                    <div className="det-f"><Lab text={T.autoBit} help={HELP.autoBit} req />
                      <div className="det-addrbtn"><code>{st.autoBit || '-'}</code><button type="button" className="ui-btn ui-btn-sm" onClick={() => openPicker({ target: 'autoBit', kinds: ['BIT'], title: '자동운전 비트 설정 (ON = 자동운전)' })}>설정</button></div>
                      {fieldError(e, 'state.autoBit')}</div>
                    <div className="det-f"><Lab text={T.changeBit} help={HELP.changeBit} req />
                      <div className="det-addrbtn"><code>{st.changeBit || '-'}</code><button type="button" className="ui-btn ui-btn-sm" onClick={() => openPicker({ target: 'changeBit', kinds: ['BIT'], title: '온도변경(진행) 비트 설정 (ON = 변경 중)' })}>설정</button></div>
                      {fieldError(e, 'state.changeBit')}</div>
                    <label className="det-f"><Lab text={T.stableMin} help={HELP.stableMin} />
                      <input type="number" min={0} max={120} value={st.stableMin} onChange={(x) => set('state.stableMin', x.target.value)} />{fieldError(e, 'state.stableMin')}</label>
                  </div>
                )}
                {trend && !isCount && (
                  <div className="det-sub">유지 구간에 들어간 뒤 안정 대기 {st.stableMin || 0}분 + 변화 구간 {form.trend.windowMin || 'N'}분{firstMin > 0 ? ` = ${firstMin}분` : ''}이 지나야 첫 판정을 합니다. 그 전에는 "대상 외"입니다.</div>
                )}
                {fieldError(e, 'state.cond')}
                {!fixedScope && st.cond === 'HOLD' && (
                  <div className="det-grid2">
                    <div className="det-f"><span>PV 주소 *</span>
                      <div className="det-addrbtn"><code>{st.pv || '-'}</code><button type="button" className="ui-btn ui-btn-sm" onClick={() => openPicker({ target: 'pv', kinds: ['WORD'], title: 'PV(현재값) 주소 설정' })}>설정</button></div>
                      {fieldError(e, 'state.pv')}</div>
                    <div className="det-f"><span>설정값 주소 *</span>
                      <div className="det-addrbtn"><code>{st.sv || '-'}</code><button type="button" className="ui-btn ui-btn-sm" onClick={() => openPicker({ target: 'sv', kinds: ['WORD'], title: '설정값 주소 설정' })}>설정</button></div>
                      {fieldError(e, 'state.sv')}</div>
                    <label className="det-f"><span>설정값 변화 허용</span>
                      <input type="number" value={st.band} onChange={(x) => set('state.band', x.target.value)} />{fieldError(e, 'state.band')}</label>
                    <label className="det-f"><span>PV 기울기 허용(시간당)</span>
                      <input type="number" value={st.slopeMax} onChange={(x) => set('state.slopeMax', x.target.value)} />{fieldError(e, 'state.slopeMax')}</label>
                  </div>
                )}
              </div>
            </div>
            {pt && (
              <div className="det-block det-grow">
                <BlockHead method={method} title={T.patternItems} help={HELP.patternItems} />
                <div className="det-block-body">
                  <div className="det-tools">
                    <button type="button" className="ui-btn" onClick={addItem} disabled={form.rule.items.length >= 10 || !form.plcCode}><IconPlus size={15} />항목 추가</button>
                    <span className="det-sub">감시 항목 {form.rule.items.length}/10 · 패턴 값은 패턴 관리(패턴 DB)에서 읽습니다</span>
                  </div>
                  <div className="det-tscroll det-h-ind">
                  <table className="det-table det-edit det-items" style={{ tableLayout: 'fixed' }}>
                    <thead><tr><th style={{ width: 120 }}>항목</th><th style={{ width: 110 }}>감시 값</th><th style={{ width: 92 }}>설정값 출처</th><th>설정값</th>
                      <th style={{ width: 70 }}>허용폭</th><th style={{ width: 62 }}>주의</th><th style={{ width: 62 }}>경고</th><th style={{ width: 62 }}>심각</th><th style={{ width: 52 }} /></tr></thead>
                    <tbody>
                      {!form.rule.items.length && <tr><td colSpan={9} className="det-empty">감시 항목이 없습니다. [항목 추가]로 넣으세요 (예: 소입 온도 · 소려 온도 · CP).</td></tr>}
                      {form.rule.items.map((x, i) => {
                        const k = `rule.items.${i}`;
                        const pc = pcols.find((y) => y.col === x.col);
                        return (
                          <tr key={i} className={Object.keys(e).some((key) => key.startsWith(`${k}.`)) ? 'is-err' : ''}>
                            <td><input value={x.label} maxLength={50} placeholder="소입 온도" onChange={(v) => setItem(i, { label: v.target.value })} />{fieldError(e, `${k}.label`)}</td>
                            <td><button type="button" className="ui-btn ui-btn-sm" onClick={() => openPicker({ target: `itemWatch:${i}`, kinds: ['WORD'], title: '감시 값(현재값) 설정' })}>{x.watch || '설정'}</button></td>
                            <td><select value={x.source} onChange={(v) => setItem(i, { source: v.target.value })}><option value="PATTERN">패턴 DB</option><option value="TAG">PLC 태그</option></select>{fieldError(e, `${k}.source`)}</td>
                            <td>{x.source === 'PATTERN'
                              ? <select value={x.col} onChange={(v) => setItem(i, { col: v.target.value })}><option value="">패턴 값 칸 선택</option>
                                {pcols.map((y) => <option key={y.col} value={y.col}>{y.label}{y.unit ? ` (${y.unit})` : ''}</option>)}</select>
                              : <button type="button" className="ui-btn ui-btn-sm" onClick={() => openPicker({ target: `itemSv:${i}`, kinds: ['WORD'], title: '설정값 태그 설정' })}>{x.svAddr || '설정'}</button>}
                              {fieldError(e, `${k}.col`)}{fieldError(e, `${k}.svAddr`)}</td>
                            <td><input type="number" min={0} step="any" value={x.tol} placeholder={pc?.unit || ''} onChange={(v) => setItem(i, { tol: v.target.value })} />{fieldError(e, `${k}.tol`)}</td>
                            {LEVELS.map((lv) => <td key={lv}><input type="number" min={0} step="any" value={x.th?.[lv] ?? ''} aria-label={`${x.label || i + 1} ${LEVEL_NAME[lv]} 차이`}
                              onChange={(v) => setItemTh(i, lv, v.target.value)} /></td>)}
                            <td className="c"><button type="button" className="ui-btn ui-btn-sm" onClick={() => delItem(i)}>삭제</button></td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                  </div>
                  {form.rule.items.map((x, i) => (e[`rule.items.${i}.th`] ? <div key={i}>{`${x.label || i + 1} 단계 기준: `}{fieldError(e, `rule.items.${i}.th`)}</div> : null))}
                  {fieldError(e, 'rule.items')}{fieldError(e, 'indicators')}
                  <div className="det-sub">단계 기준은 설정값과의 차이(절댓값)이며 허용폭 이상으로 넣습니다. 비운 단계는 쓰지 않습니다.</div>
                </div>
              </div>
            )}
            {dt && (
              <div className="det-block det-grow">
                <BlockHead method={method} title={T.dtSignals} help={HELP.dtSignals} />
                <div className="det-block-body">
                  <div className="det-tools">
                    <button type="button" className="ui-btn" onClick={() => openPicker({ kinds: ['BIT', 'ALARM'], title: '비가동 신호(비트) 추가 — 한 번에 하나씩' })}
                      disabled={form.indicators.length >= 10 || !form.plcCode}><IconPlus size={15} />신호 추가</button>
                    <span className="det-sub">{T.dtSignals} {form.indicators.length}/10</span>
                  </div>
                  <div className="det-tscroll det-h-ind">
                  <table className="det-table det-edit" style={{ tableLayout: 'fixed' }}>
                    <thead><tr><th style={{ width: 36 }}>No</th><th style={{ width: 92 }}>주소</th><th>이름</th><th style={{ width: 150 }}>{T.dtWhen}</th><th style={{ width: 52 }} /></tr></thead>
                    <tbody>
                      {!form.indicators.length && <tr><td colSpan={5} className="det-empty">비가동 신호가 없습니다. [신호 추가]로 고르세요 (예: 자동운전 중 비트 OFF, 비상정지 비트 ON).</td></tr>}
                      {form.indicators.map((x, i) => (
                        <tr key={`${x.address}-${i}`} className={e[`rule.signals.${i}.when`] || Object.keys(e).some((key) => key.startsWith(`indicators.${i}.`)) ? 'is-err' : ''}>
                          <td className="c">{i + 1}</td>
                          <td className="det-addr">{x.address}{fieldError(e, `indicators.${i}.address`)}</td>
                          <td><input value={x.label || ''} title={x.label || ''} maxLength={100} onChange={(v) => setInd(i, 'label', v.target.value)} /></td>
                          <td><select value={x.when || ''} aria-label={`${x.label || x.address} ${T.dtWhen}`} onChange={(v) => setWhen(i, v.target.value)}>
                            <option value="">선택</option><option value="ON">ON일 때 비가동</option><option value="OFF">OFF일 때 비가동</option></select>
                            {fieldError(e, `rule.signals.${i}.when`)}</td>
                          <td className="c"><button type="button" className="ui-btn ui-btn-sm" onClick={() => removeInd(i)}>삭제</button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  </div>
                  {fieldError(e, 'indicators')}
                  <div className="det-sub">{HELP.dtWhen.replace('\n', ' ')}</div>
                </div>
              </div>
            )}
            {!pt && !dt && (
            <div className={trend ? 'det-block' : 'det-block det-grow'}>
              <BlockHead method={method} title={method === 'TREND' ? T.watch : T.indicator} exHead={method === 'TREND' ? ['감시 값', '칸·주소', '이름', '상·하한', '범위'] : ['종류', '주소', '이름', '집계 방식', '구간', '설정값 주소']} exRows={ex.inds} exNote={ex.indNote} help={method === 'TREND' ? <>{HELP.watch} 감시 값은 정상 범위 안에 있어야 하는 값 1개(PLC 워드·경도·온도), 상·하한은 그 범위를 어디서 가져올지(패턴·제품 규격·설정값 ± 허용폭·직접 입력)입니다. 패턴·제품 규격은 판정 시각마다 그때 작업 중인 LOT 의 값을 씁니다. 기울기는 ③ 변화 설정의 <b>변화 구간</b>(최근 N분 또는 최근 N개 값)으로 계산합니다.</> : <>수집기에서 모으는 태그를 구간으로 요약한 값입니다. 워드는 1분 평균으로 읽고, 비트는 바뀐 때를 이어 붙여 ON 비율·변화 횟수를 셉니다.
                {method === 'ISOLATION' && ' 격리에는 알람 지표를 넣을 수 없습니다.'}</>} />
              <div className="det-block-body">
                <div className="det-tools">
                  {method === 'TREND'
                    ? <button type="button" className="ui-btn" onClick={() => openPicker({ trend: true })} disabled={!form.plcCode}><IconPlus size={15} />{T.watchSet}</button>
                    : <button type="button" className="ui-btn" onClick={() => openPicker({ multi: true, kinds: ['WORD', 'BIT'], title: '지표 주소 설정' })} disabled={!form.plcCode}>
                      <IconPlus size={15} />주소 추가</button>}
                  {method === 'RULE' && !fixedScope && <button type="button" className="ui-btn" onClick={addAlarm}><IconPlus size={15} />알람 지표 추가</button>}
                  <span className="det-sub">{trend ? T.watch : T.indicator} {form.indicators.length}/{method === 'TREND' || fixedScope ? 1 : (meta?.limits?.maxIndicators ?? 30)}</span>
                </div>
                <div className={`det-tscroll ${method === 'TREND' ? 'det-h-one' : 'det-h-ind'}`}>
                <table className="det-table det-edit" style={{ tableLayout: 'fixed' }}>
                  <thead><tr><th style={{ width: 36 }}>No</th><th style={{ width: 46 }}>종류</th><th style={{ width: trend ? 150 : 92 }}>주소</th><th>이름</th>
                    {!trend && <><th style={{ width: 132 }}>집계 방식</th><th style={{ width: 78 }}>구간</th><th style={{ width: 96 }}>설정값 주소</th></>}<th style={{ width: 52 }} /></tr></thead>
                  <tbody>
                    {exInd && <tr><td colSpan={trend ? 5 : 8} className="det-empty">{method === 'TREND' ? '감시 값이 없습니다. [감시 값 설정]으로 고르세요 (예시는 ? 안에).' : '지표가 없습니다. [주소 추가]로 고르세요 (예시는 ? 안에).'}</td></tr>}
                    {form.indicators.map((x, i) => {
                      const k = `indicators.${i}`;
                      const bad = Object.keys(e).some((key) => key.startsWith(`${k}.`));
                      return (
                        <tr key={`${x.address}-${i}`} className={bad ? 'is-err' : ''}>
                          <td className="c">{i + 1}</td>
                          <td className="c">{KIND_NAME[x.sourceType]}{fieldError(e, `${k}.sourceType`)}</td>
                          <td className="det-addr">
                            {x.sourceType === 'ALARM'
                              ? <button type="button" className="ui-btn ui-btn-sm" onClick={() => openPicker({ target: `alarm:${i}`, kinds: ['ALARM'], title: '알람 태그 설정' })}>{x.address || '전체(알람별)'}</button>
                              : <span title={x.sourceType === 'DB' ? `${x.refAddress}.${x.address}` : undefined}>{x.address}</span>}
                            {fieldError(e, `${k}.address`)}
                          </td>
                          <td><input value={x.label || ''} title={x.label || ''} maxLength={100} onChange={(v) => setInd(i, 'label', v.target.value)} /></td>
                          {!trend && <><td><select value={x.aggMethod} onChange={(v) => setInd(i, 'aggMethod', v.target.value)}>
                            {(agg[x.sourceType] ?? []).map((m) => <option key={m.code} value={m.code}>{m.name}</option>)}
                          </select>{fieldError(e, `${k}.aggMethod`)}</td>
                          <td><select value={x.aggWindowMin} onChange={(v) => setInd(i, 'aggWindowMin', Number(v.target.value))}>
                            {(windows[x.sourceType] ?? []).map((w) => <option key={w.code} value={w.code}>{w.name}</option>)}
                          </select>{fieldError(e, `${k}.aggWindowMin`)}</td>
                          <td className="c">{x.aggMethod === 'DEV_MEAN'
                            ? <button type="button" className="ui-btn ui-btn-sm" onClick={() => openPicker({ target: `ref:${i}`, kinds: ['WORD'], title: '설정값 주소 설정' })}>{x.refAddress || '설정'}</button>
                            : '-'}{fieldError(e, `${k}.refAddress`)}</td></>}
                          <td className="c"><button type="button" className="ui-btn ui-btn-sm" onClick={() => removeInd(i)}>삭제</button></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                </div>
                {trend && (
                  <div className="det-sub" style={{ marginTop: 4 }}>
                    {form.trend.windowType === 'COUNT'
                      ? `최근 ${form.trend.windowCount || 'N'}개 값으로 기울기를 계산합니다.`
                      : `최근 ${form.trend.windowMin || 'N'}분의 값으로 기울기를 계산합니다.`}
                  </div>
                )}
                {fieldError(e, 'indicators')}
              </div>
            </div>
            )}
          </div>
          <div className="det-col">
            {method === 'RULE' && (
              <div className={fixedScope ? 'det-block det-grow' : 'det-block'}>
                <BlockHead method={method} title={T.ruleType} help={HELP.ruleType} />
                <div className="det-block-body">
                  <div className="det-radio">
                    {ruleTypes.map((r) => (
                      <label key={r.code}><input type="radio" checked={(form.rule?.ruleType || 'COND') === r.code} disabled={editing && (form.rule?.ruleType || 'COND') !== r.code}
                        onChange={() => setRuleType(r.code)} />{r.name}</label>
                    ))}
                  </div>
                  {editing && <div className="det-sub">비교 방식은 만든 뒤 바꿀 수 없습니다.</div>}
                  {fieldError(e, 'rule.ruleType')}
                  {dt && (
                    <>
                      <div className="det-grid2" style={{ gridTemplateColumns: 'repeat(4, minmax(0, 1fr))' }}>
                        <label className="det-f"><Lab text={T.combine} help={HELP.combine} />
                          <select value={form.rule.combine} onChange={(x) => set('rule.combine', x.target.value)}>
                            <option value="OR">하나라도 만족</option><option value="AND">모두 만족</option></select>{fieldError(e, 'rule.combine')}</label>
                        <label className="det-f"><Lab text={T.minMin} help={HELP.minMin} />
                          <input type="number" min={1} max={240} value={form.rule.minMin} onChange={(x) => set('rule.minMin', x.target.value)} />{fieldError(e, 'rule.minMin')}</label>
                        <label className="det-f"><Lab text={T.mergeMin} help={HELP.mergeMin} />
                          <input type="number" min={0} max={240} value={form.rule.mergeMin} onChange={(x) => set('rule.mergeMin', x.target.value)} />{fieldError(e, 'rule.mergeMin')}</label>
                        <label className="det-f"><Lab text={T.endMin} help={HELP.endMin} />
                          <input type="number" min={0} max={60} value={form.rule.endMin} onChange={(x) => set('rule.endMin', x.target.value)} />{fieldError(e, 'rule.endMin')}</label>
                      </div>
                      <div className="det-sub">비가동 조건이 {form.rule.minMin || 'N'}분 이상 이어지면 비가동 이력에 한 건 기록합니다. 조건이 풀린 뒤 {form.rule.endMin === '' ? 'N' : form.rule.endMin}분 유지되면 종료하고,
                        종료 뒤 {form.rule.mergeMin === '' ? 'N' : form.rule.mergeMin}분 안에 다시 시작되면 같은 건으로 잇습니다. 수집이 끊긴 구간은 비가동으로 기록하지 않습니다.</div>
                      <div className="det-sub-block">
                        <div className="det-tools">
                          <Lab text={T.plans} help={HELP.plans} />
                          <button type="button" className="ui-btn ui-btn-sm" onClick={addPlan} disabled={(form.rule.plans || []).length >= 10}><IconPlus size={14} />시간대 추가</button>
                          <span className="det-sub">{(form.rule.plans || []).length}/10 · 선택</span>
                        </div>
                        {(form.rule.plans || []).length > 0 && (
                          <table className="det-table det-edit" style={{ tableLayout: 'fixed' }}>
                            <thead><tr><th>요일</th><th style={{ width: 90 }}>시작</th><th style={{ width: 90 }}>끝</th><th style={{ width: 52 }} /></tr></thead>
                            <tbody>
                              {form.rule.plans.map((p, i) => (
                                <tr key={i} className={Object.keys(e).some((key) => key.startsWith(`rule.plans.${i}.`)) ? 'is-err' : ''}>
                                  <td><span className="det-days">{DT_DAYS.map((d, k) => (
                                    <label key={d}><input type="checkbox" checked={p.days.includes(k)} onChange={() => togglePlanDay(i, k)} />{d}</label>))}</span>
                                    {fieldError(e, `rule.plans.${i}.days`)}</td>
                                  <td><input value={p.from} maxLength={5} placeholder="08:00" aria-label={`계획 정지 ${i + 1} 시작`} onChange={(v) => setPlan(i, { from: v.target.value })} />{fieldError(e, `rule.plans.${i}.from`)}</td>
                                  <td><input value={p.to} maxLength={5} placeholder="17:00" aria-label={`계획 정지 ${i + 1} 끝`} onChange={(v) => setPlan(i, { to: v.target.value })} />{fieldError(e, `rule.plans.${i}.to`)}</td>
                                  <td className="c"><button type="button" className="ui-btn ui-btn-sm" onClick={() => delPlan(i)}>삭제</button></td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        )}
                        {fieldError(e, 'rule.plans')}
                      </div>
                      <div className="det-sub">비가동 감지는 주의·경고·심각 단계와 알림을 쓰지 않습니다. 기록된 비가동은 비가동 이력 화면에서 사람이 원인과 조치를 입력합니다.</div>
                    </>
                  )}
                  {sp && (
                    <>
                      <div className="det-grid2" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
                        <div className="det-f"><Lab text={T.setAddr} help={HELP.setAddr} req />
                          <div className="det-addrbtn"><code>{form.rule.setAddr || '-'}</code><button type="button" className="ui-btn ui-btn-sm" disabled={!form.plcCode}
                            onClick={() => openPicker({ target: 'setAddr', kinds: ['WORD'], title: '설정값 태그 설정' })}>설정</button></div>
                          {fieldError(e, 'rule.setAddr')}</div>
                        <label className="det-f"><Lab text={`${T.tol}${unitR ? ` (${unitR})` : ''}`} help={HELP.tol} />
                          <input type="number" min={0} step="any" value={form.rule.tol} onChange={(x) => set('rule.tol', x.target.value)} />{fieldError(e, 'rule.tol')}</label>
                        <label className="det-f"><Lab text={T.svStableMin} help={HELP.svStableMin} />
                          <input type="number" min={0} max={120} value={form.rule.stableMin} onChange={(x) => set('rule.stableMin', x.target.value)} />{fieldError(e, 'rule.stableMin')}</label>
                      </div>
                      <div className="det-sub">{curText}</div>
                    </>
                  )}
                  {pt && (
                    <>
                      <div className="det-grid2" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
                        <label className="det-f"><Lab text={T.waitMin} help={HELP.waitMin} />
                          <input type="number" min={0} max={1440} value={form.rule.waitMin} onChange={(x) => set('rule.waitMin', x.target.value)} />{fieldError(e, 'rule.waitMin')}</label>
                      </div>
                      <div className="det-sub">운전 1회 = 작업(LOT) 시작 ~ 종료입니다. 운전이 끝나면 결과가 한 줄 기록되고(패턴 운전 결과 화면), 정상이 아니면 종합 알림이 남습니다.
                        패턴 DB에 스텝(승온·유지·강온) 정보가 없어 스텝별 평가는 하지 않습니다.</div>
                    </>
                  )}
                  {pg && (
                    <>
                      <div className="det-grid2" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
                        <div className="det-f"><Lab text={T.setTimeAddr} help={HELP.setTimeAddr} req />
                          <div className="det-addrbtn"><code>{form.rule.setTimeAddr || '-'}</code><button type="button" className="ui-btn ui-btn-sm" disabled={!form.plcCode}
                            onClick={() => openPicker({ target: 'setTimeAddr', kinds: ['WORD'], title: '설정시간 태그 설정 (분)' })}>설정</button></div>
                          {fieldError(e, 'rule.setTimeAddr')}</div>
                        <label className="det-f"><Lab text={T.gapMin} help={HELP.gapMin} />
                          <input type="number" min={0} max={60} value={form.rule.gapMin} onChange={(x) => set('rule.gapMin', x.target.value)} />{fieldError(e, 'rule.gapMin')}</label>
                        <label className="det-f"><Lab text={T.arriveLevel} help={HELP.arriveLevel} />
                          <select value={form.rule.arriveLevel} onChange={(x) => set('rule.arriveLevel', x.target.value)}>
                            {LEVELS.map((lv) => <option key={lv} value={lv}>{LEVEL_NAME[lv]}</option>)}</select>{fieldError(e, 'rule.arriveLevel')}</label>
                        <div className="det-f"><Lab text={T.arrivePv} help={HELP.arrivePv} />
                          <div className="det-addrbtn"><code>{form.rule.arrivePv || '-'}</code><button type="button" className="ui-btn ui-btn-sm" disabled={!form.plcCode}
                            onClick={() => openPicker({ target: 'arrivePv', kinds: ['WORD'], title: '도달 확인 감시 값 설정' })}>설정</button>
                            {form.rule.arrivePv && <button type="button" className="ui-btn ui-btn-sm" onClick={() => setForm((f) => ({ ...f, rule: { ...f.rule, arrivePv: '', arriveSv: '' } }))}>비우기</button>}</div>
                          {fieldError(e, 'rule.arrivePv')}</div>
                        <div className="det-f"><Lab text={T.arriveSv} help={HELP.arriveSv} />
                          <div className="det-addrbtn"><code>{form.rule.arriveSv || '-'}</code><button type="button" className="ui-btn ui-btn-sm" disabled={!form.plcCode}
                            onClick={() => openPicker({ target: 'arriveSv', kinds: ['WORD'], title: '도달 확인 목표 값 설정' })}>설정</button></div>
                          {fieldError(e, 'rule.arriveSv')}</div>
                        <label className="det-f"><Lab text={`${T.tol}${unitR ? ` (${unitR})` : ''}`} help={HELP.tol} />
                          <input type="number" min={0} step="any" value={form.rule.tol} onChange={(x) => set('rule.tol', x.target.value)} />{fieldError(e, 'rule.tol')}</label>
                      </div>
                      <div className="det-sub">{pgText}</div>
                      {shortMargin && <div className="det-warn">여유가 판정 주기({stepMin}분)보다 짧습니다. 지연은 최대 {stepMin}분 늦게 잡힐 수 있습니다.</div>}
                    </>
                  )}
                </div>
              </div>
            )}
            {method === 'RULE' && !fixedScope && (
              <div className="det-block det-grow">
                <BlockHead method={method} title="조건표" exHead={['지표', '비교', '값']} exRows={ex.conds} exNote={ex.condNote} help={<>조건마다 지표·비교·값. 결과값 = 성립 조건 수 ÷ 전체 조건 수. 조건을 바꾸면 새 버전으로 저장되고 예전 조건표는 남습니다.</>} />
                <div className="det-block-body">
                  <div className="det-tools">
                    <button type="button" className="ui-btn" disabled={!form.indicators.length}
                      onClick={() => setForm((f) => ({ ...f, conds: [...f.conds, { indicatorNo: 0, op: '>', value: '' }] }))}><IconPlus size={15} />조건 추가</button>
                  </div>
                  <div className="det-tscroll det-h-cond">
                  <table className="det-table det-edit" style={{ tableLayout: 'fixed' }}>
                    <thead><tr><th style={{ width: 44 }}>조건</th><th>지표</th><th style={{ width: 104 }}>비교</th><th style={{ width: 90 }}>값</th><th style={{ width: 56 }} /></tr></thead>
                    <tbody>
                      {exCond && <tr><td colSpan={5} className="det-empty">조건이 없습니다. [조건 추가]로 넣으세요 (예시는 ? 안에).</td></tr>}
                      {form.conds.map((c, i) => (
                        <tr key={i}>
                          <td className="c">{i + 1}</td>
                          <td><select value={c.indicatorNo} onChange={(v) => setForm((f) => ({ ...f, conds: f.conds.map((y, j) => (j === i ? { ...y, indicatorNo: Number(v.target.value) } : y)) }))}>
                            {form.indicators.map((x, j) => <option key={j} value={j}>{j + 1}. {x.label} · {(agg[x.sourceType] ?? []).find((m) => m.code === x.aggMethod)?.name}</option>)}
                          </select>{fieldError(e, `conds.${i}.indicatorNo`)}</td>
                          <td><select value={c.op} onChange={(v) => setForm((f) => ({ ...f, conds: f.conds.map((y, j) => (j === i ? { ...y, op: v.target.value } : y)) }))}>
                            {ops.map((o) => <option key={o.code} value={o.code}>{o.name}</option>)}
                          </select>{fieldError(e, `conds.${i}.op`)}</td>
                          <td><input type="number" value={c.value} onChange={(v) => setForm((f) => ({ ...f, conds: f.conds.map((y, j) => (j === i ? { ...y, value: v.target.value } : y)) }))} />{fieldError(e, `conds.${i}.value`)}</td>
                          <td className="c"><button type="button" className="ui-btn ui-btn-sm" onClick={() => setForm((f) => ({ ...f, conds: f.conds.filter((_, j) => j !== i) }))}>삭제</button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  </div>
                  {fieldError(e, 'conds')}
                </div>
              </div>
            )}
            {method === 'TREND' && (
              <div className="det-block">
                <BlockHead method={method} title={T.trend} exNote={ex.setting} help={<>값마다 그 시각 상·하한 안 위치(하한 0% ~ 상한 100%)로 바꾼 뒤, 변화 구간의 기울기(최소제곱)로 한계에 닿기까지 남은 시간을 계산합니다. 그래서 변화 구간 안에서 LOT·제품이 바뀌어 상·하한이 달라져도 같은 잣대로 봅니다. 상·하한이 없는 시각(작업 사이 등)의 값은 빼고, 남은 값이 최소 데이터 수보다 적으면 "데이터 부족"입니다. 경도처럼 검사할 때만 생기는 값은 "최근 N개 값"으로 보세요.<br /><br /><b>계산</b>: v = 구간의 마지막 값, 기울기 s = 시간당. v 가 이미 범위 밖이면 0시간(심각). |s| 가 최소 변화보다 작으면 정상. s &gt; 0 이면 (상한 − v) ÷ s, s &lt; 0 이면 (v − 하한) ÷ |s|.</>} />
                <div className="det-block-body">
                <div className="det-basis-line"><Lab text={T.limits} help={HELP.limits} />
                  <span className="det-ell" style={{ flex: 1 }} title={form.trend.basisLabel || ''}>{form.trend.basis ? (form.trend.basisLabel || form.trend.basis) : '아직 없음 — [상·하한 설정]에서 고르세요'}</span>
                  <button type="button" className="ui-btn ui-btn-sm" onClick={() => openPicker({ trend: true })} disabled={!form.plcCode}>{T.limitsSet}</button>
                </div>
                {fieldError(e, 'trend.basis')}{fieldError(e, 'trend.setAddr')}{fieldError(e, 'trend.tolLo')}{fieldError(e, 'trend.tolHi')}
                <div className="det-grid4" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
                  <label className="det-f"><Lab text={T.windowType} help={HELP.windowType} />
                    <select value={form.trend.windowType} onChange={(x) => onWindowType(x.target.value)}>
                      <option value="MINUTES">최근 N분</option><option value="COUNT">최근 N개 값</option></select></label>
                  {form.trend.windowType === 'COUNT'
                    ? <label className="det-f"><Lab text={T.windowCount} help={HELP.windowCount} req /><input type="number" value={form.trend.windowCount ?? ''} onChange={(x) => set('trend.windowCount', x.target.value)} />{fieldError(e, 'trend.windowCount')}</label>
                    : <label className="det-f"><Lab text={T.windowMin} help={HELP.windowMin} req /><input type="number" value={form.trend.windowMin ?? ''} onChange={(x) => onWindowMin(x.target.value)} />{fieldError(e, 'trend.windowMin')}</label>}
                  <label className="det-f"><Lab text={T.minPoints} help={HELP.minPoints} req /><input type="number" value={form.trend.minPoints} onChange={(x) => set('trend.minPoints', x.target.value)} />{fieldError(e, 'trend.minPoints')}</label>
                  {isCount
                    ? <label className="det-f"><Lab text={`${T.minSlope}${unit ? ` ${unit}` : ''}`} help={HELP.minSlope} /><input type="number" min={0} value={form.trend.minSlope} placeholder="0 = 제한 없음"
                      onChange={(x) => setTr({ minSlope: x.target.value, slopeEdited: false })} />{fieldError(e, 'trend.minSlope')}</label>
                    : <label className="det-f"><Lab text={`${T.minSlopeWin} (${form.trend.windowMin || 'N'}분 동안${unit ? ` ${unit}` : ''})`} help={HELP.minSlopeWin} />
                      <input type="number" min={0} value={form.trend.slopeWin} placeholder="0 = 제한 없음"
                        onChange={(x) => setTr({ slopeWin: x.target.value, slopeEdited: true })} />
                      <span className="det-sub">{filled(hourNow) && Number(hourNow) > 0 ? `= 시간당 ${fmtNum(hourNow)}${unit ? ` ${unit}` : ''}` : '= 제한 없음'}</span>
                      {fieldError(e, 'trend.minSlope')}</label>}
                  {form.trend.basis === 'FIXED' && <>
                    <label className="det-f"><span>상한{unit ? ` (${unit})` : ''}</span><input type="number" value={form.trend.limitHi} onChange={(x) => set('trend.limitHi', x.target.value)} />{fieldError(e, 'trend.limitHi')}</label>
                    <label className="det-f"><span>하한{unit ? ` (${unit})` : ''}</span><input type="number" value={form.trend.limitLo} onChange={(x) => set('trend.limitLo', x.target.value)} />{fieldError(e, 'trend.limitLo')}</label>
                  </>}
                  {form.trend.basis === 'SETPOINT' && <>
                    <label className="det-f"><span>하한 (설정값 −)</span><input type="number" value={form.trend.tolLo} onChange={(x) => set('trend.tolLo', x.target.value)} /></label>
                    <label className="det-f"><span>상한 (설정값 +)</span><input type="number" value={form.trend.tolHi} onChange={(x) => set('trend.tolHi', x.target.value)} /></label>
                  </>}
                </div>
                </div>
              </div>
            )}
            {method === 'ISOLATION' && (
              <div className="det-block">
                <BlockHead method={method} title="격리 설정" exNote={ex.setting} help={<>바꾸면 "재학습 필요"가 됩니다. 같은 난수 고정값이면 다시 학습해도 같은 결과가 나옵니다. {meta?.scoreHelp}</>} />
                <div className="det-block-body det-grid2">
                  <label className="det-f"><Lab text="판정 단계 개수" help={HELP.nEstimators} /><input type="number" value={form.iso.n_estimators} onChange={(x) => set('iso.n_estimators', x.target.value)} />{fieldError(e, 'iso.n_estimators')}</label>
                  <label className="det-f"><Lab text="표본 수" help={HELP.maxSamples} /><input type="number" value={form.iso.max_samples} onChange={(x) => set('iso.max_samples', x.target.value)} />{fieldError(e, 'iso.max_samples')}</label>
                  <label className="det-f"><Lab text="난수 고정값" help={HELP.randomState} /><input type="number" value={form.iso.random_state} onChange={(x) => set('iso.random_state', x.target.value)} />{fieldError(e, 'iso.random_state')}</label>
                  <label className="det-f"><Lab text="최소 학습 행 수" help={HELP.minTrainRows} /><input type="number" value={form.iso.min_train_rows} onChange={(x) => set('iso.min_train_rows', x.target.value)} />{fieldError(e, 'iso.min_train_rows')}</label>
                </div>
              </div>
            )}
            {method === 'ISOLATION' && (
              <div className="det-block">
                <BlockHead method={method} title={T.period} help={<>격리 모델이 평소 모습을 배우는 기간입니다. 사람이 "문제없이 가동된 기간"을 고르고, 모델은 그 기간의 판정 시각마다 지표 값에서 배웁니다. 기간 지정과 학습은 저장한 뒤 목록의 [{T.periodTrain}]에서 합니다.</>} />
                <div className="det-block-body">
                  <div className="det-kv" style={{ marginBottom: 0 }}>
                    <span><b>지금</b>{form.status === 'ACTIVE' ? '학습됨 — 운영 중' : form.status === 'TRAINED' ? '학습됨' : form.status === 'RETRAIN_NEEDED' ? '재학습 필요' : editing ? '학습 전' : '저장 전'}</span>
                  </div>
                  <div className="det-sub">{editing
                    ? `평소 기간 지정과 학습은 목록의 [${T.periodTrain}]에서 합니다.`
                    : `저장한 뒤 목록의 [${T.periodTrain}]에서 평소 기간을 정하고 [학습 실행]을 누르세요. 학습 전에는 판정하지 않습니다.`}</div>
                </div>
              </div>
            )}
            {!dt && (
            <div className="det-block">
              <BlockHead method={method} title={T.alertRule} exHead={['단계', '예시']} exRows={thRows} exNote={ex.thNote} help={<>주의 &lt; 경고 &lt; 심각.{method === 'TREND' && ' Limit Approach는 단계마다 남은 시간 하나만 넣습니다(분만 넣어도 됩니다). 세 단계 모두 필수이고 심각 < 경고 < 주의 순서입니다. 예시 칸은 넣은 값으로 자동 계산됩니다.'} 알림 시작 횟수만큼 연속으로 넘으면 알림이 열리고, 알림 해제 횟수만큼 연속 정상이면 닫힙니다. 데이터 부족은 알림을 만들지 않습니다.</>} />
              <div className="det-block-body">
                {pt ? (
                  <div className="det-sub">단계 기준은 왼쪽 감시 항목마다 넣습니다(차이 ≥ 기준). 가장 높은 항목의 단계로 판정하고, 아래 연속 횟수로 알림을 열고 닫습니다.</div>
                ) : method === 'TREND' ? (
                <>
                <table className="det-table det-edit">
                  <thead><tr><th style={{ width: 72 }}>단계</th><th><span className="det-lab">{T.remain}<HelpTip text={HELP.remain} label={T.remain} /></span></th><th style={{ width: 230 }}>예시</th></tr></thead>
                  <tbody>
                    {form.thresholds.map((t, i) => {
                      const nm = LEVEL_NAME[t.level];
                      return (
                        <tr key={t.level} className={e[`thresholds.${t.level}.value`] ? 'is-err' : ''}>
                          <td className="c"><b>{nm}</b></td>
                          <td><span className="det-th-in det-hm">
                            <input type="number" min={0} step={1} value={t.h} aria-label={`${nm} 남은 시간(시간)`}
                              onChange={(v) => setHM(i, 'h', v.target.value)} />시간
                            <input type="number" min={0} max={59} step={1} value={t.m} aria-label={`${nm} 남은 시간(분)`}
                              onChange={(v) => setHM(i, 'm', v.target.value)} />분 이내</span>
                            {fieldError(e, `thresholds.${t.level}.value`)}</td>
                          <td className="det-ex-cell">{trendThExample(form.thresholds, t.level)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                <div className="det-sub" style={{ marginTop: 4 }}>{TREND_TH_NOTE}</div>
                </>
                ) : (
                <>
                {iso && (
                  <div className="det-in-mode" role="radiogroup" aria-label="입력 방식">
                    <span>입력 방식</span>
                    <label><input type="radio" name="det-in-mode" checked={!pctOn} onChange={() => setInMode('score')} />점수로</label>
                    <label title={dist?.count ? '' : '점수 분포가 있어야 고를 수 있습니다'}>
                      <input type="radio" name="det-in-mode" checked={pctOn} disabled={!dist?.count} onChange={() => setInMode('pct')} />상위 %로</label>
                    <span className="det-sub">{pctOn ? '넣은 %를 지금 분포의 점수로 바꿔 저장합니다.' : dist?.count ? '' : '상위 %로 넣으려면 점수 분포가 있어야 합니다.'}</span>
                  </div>
                )}
                <table className="det-table det-edit" >
                  <thead><tr><th style={{ width: iso ? 56 : 72 }}>단계</th><th style={{ width: iso ? 104 : 112 }}>비교</th>
                    <th>{iso
                      ? <span className="det-lab">{T.scoreBasis}<HelpTip text={HELP.scoreBasis} label={T.scoreBasis} />
                          <HoverPop label="그림" width={700} className="det-dg-tag" ariaLabel="점수 설명 그림"><IsoScoreDiagram /></HoverPop></span>
                      : sp ? `설정값과 차이${unitR ? ` (${unitR})` : ''}` : pg ? '여유(분)' : info.value}</th>
                    {iso && <th style={{ width: 96 }}><span className="det-lab">{T.topShare}<HelpTip text={HELP.topShare} label={T.topShare} /></span></th>}
                    {iso && <th style={{ width: 118 }}><span className="det-lab">{T.perDay}<HelpTip text={HELP.perDay} label={T.perDay} /></span></th>}
                    <th style={{ width: iso ? 168 : 104 }}>예시{iso && isoPreview}</th></tr></thead>
                  <tbody>
                    {form.thresholds.map((t, i) => {
                      const sh = iso && (t.op === '>=' || t.op === '>') ? shareAtLeast(dist, t.value) : null;
                      return (
                      <tr key={t.level} className={e[`thresholds.${t.level}.op`] || e[`thresholds.${t.level}.value`] ? 'is-err' : ''}>
                        <td className="c"><b>{LEVEL_NAME[t.level]}</b></td>
                        <td>{sp ? <span>차이 이상(≥)</span> : pg ? <span>여유 초과(&gt;)</span> : <select value={t.op} onChange={(v) => setTh(i, { op: v.target.value })}>
                          <option value="">(사용안함)</option>{ops.map((o) => <option key={o.code} value={o.code}>{o.name}</option>)}
                        </select>}{fieldError(e, `thresholds.${t.level}.op`)}</td>
                        <td>{pctOn
                          ? <span className="det-pct-in">상위<input type="number" min={0} max={100} step="any" value={t.pct ?? ''} aria-label={`${LEVEL_NAME[t.level]} 상위 %`}
                              onChange={(v) => setPct(i, v.target.value)} />%<span className="det-pct-to">→ 점수 {t.value === '' ? '-' : t.value}</span></span>
                          : <input type="number" step="any" value={t.value} aria-label={`${LEVEL_NAME[t.level]} ${iso ? T.scoreBasis : info.value}`}
                              onChange={(v) => setTh(i, { value: v.target.value, pct: '' })} />}
                          {fieldError(e, `thresholds.${t.level}.value`)}</td>
                        {iso && <td className="num">{sh === null ? '-' : fmtPct(sh)}</td>}
                        {iso && <td className="c">{sh === null ? '-' : perDayText(sh, dist?.perDay)}</td>}
                        <td className="det-ex-cell">{sp ? (filled(t.value) ? `차이 ${t.value}${unitR ? ` ${unitR}` : ''} 이상` : '사용 안 함')
                          : pg ? (filled(t.value) ? `설정시간 + ${t.value}분 초과` : '사용 안 함') : ex.th[t.level]}</td>
                      </tr>
                      );
                    })}
                  </tbody>
                </table>
                </>
                )}
                {fieldError(e, 'thresholds')}
                <div className="det-grid2">
                  <label className="det-f"><Lab text={T.persist} help={HELP.persist} /><span className="det-th-in"><input type="number" min={1} value={form.alert.persist} onChange={(x) => set('alert.persist', x.target.value)} />회{trend && <span className="det-sub">{mins(form.alert.persist)}</span>}</span>{fieldError(e, 'alert.persist')}</label>
                  <label className="det-f"><Lab text={T.release} help={HELP.release} /><span className="det-th-in"><input type="number" min={1} value={form.alert.release} onChange={(x) => set('alert.release', x.target.value)} />회{trend && <span className="det-sub">{mins(form.alert.release)}</span>}</span>{fieldError(e, 'alert.release')}</label>
                </div>
              </div>
            </div>
            )}
          </div>
        </div>
      </div>
    </Modal>
  );
}

/** 12-24 추세 "미리보기" 결과 — 읽기 전용(저장·알림 없음) */
function PreviewModal({ data, onClose }) {
  const n = (v, d = 4) => (v === null || v === undefined ? '-' : fmtNum(Math.round(Number(v) * 10 ** d) / 10 ** d));
  const judged = data.level !== 'NODATA' && data.level !== 'SKIP';
  const dirText = data.direction ? `${data.directionName} 쪽` : (judged ? T.normal : '-');
  const rows = [
    ['기준 시각', `${data.baseTime} (판정 주기 ${data.stepMin}분)`],
    ['데이터 수', data.n ?? '-'],
    ['기울기 (시간당)', n(data.slope)],
    ['현재 값', n(data.now)],
    [T.normalRange, data.lo === null && data.hi === null ? '-' : `${data.lo ?? '-'} ~ ${data.hi ?? '-'}`],
    ['방향', dirText],
    [T.remain, data.hours === null || data.hours === undefined ? (judged ? T.normal : '-') : (Number(data.hours) === 0 ? '0 (이미 벗어남)' : `약 ${fmtHours(data.hours)}`)],
    ['단계', <LevelText key="lv" level={data.level} />],
  ];
  return (
    <Modal open title={T.preview} onClose={onClose} width={640}>
      {!judged && <div className="det-warn">{data.level === 'SKIP' ? '대상 외' : '데이터 부족'} — {data.detail}</div>}
      <table className="det-table">
        <tbody>{rows.map(([k, v]) => <tr key={k}><th style={{ width: 160, textAlign: 'left' }}>{k}</th><td>{v}</td></tr>)}</tbody>
      </table>
      <div className="det-sub" style={{ marginTop: 6 }}>근거: {data.detail || '-'}</div>
      <div className="det-sub">저장하지 않은 입력으로 지금 시각을 한 번 계산한 결과입니다. 판정 결과·알림에는 남지 않습니다.</div>
    </Modal>
  );
}

function DetailModal({ data, info, onClose }) {
  const m = data.model;
  return (
    <Modal open title={`결과·이력 — ${m.modelName}`} onClose={onClose} width={1000} fit>
      <div className="det-kv">
        <span><b>방식</b>{info.name}</span><span><b>대상</b>{m.plcName}</span><span><b>상태</b>{m.statusName}</span>
        <span><b>{T.scope}</b>{m.method === 'TREND' && m.trend?.windowType === 'COUNT' ? '해당 없음(검사 값)' : m.state?.cond === 'HOLD' ? `유지 구간만 (PV ${m.state.pv} · 설정값 ${m.state.sv})`
          : m.state?.cond === 'HOLD_BIT' ? `유지 구간만 (자동운전 ${m.state.autoBit} · 온도변경 ${m.state.changeBit} · 안정 대기 ${m.state.stableMin ?? 10}분)` : '전체'}</span>
        {m.rule?.ruleType === 'DOWNTIME' && <span><b>비가동 감지</b>{(m.rule.signals || []).map((s) => `${s.label || s.address} ${s.when === 'OFF' ? 'OFF' : 'ON'}일 때`).join(' · ')} · {m.rule.combine === 'AND' ? '모두 만족' : '하나라도 만족'} · 최소 지속 {m.rule.minMin}분 · 병합 {m.rule.mergeMin}분 · 종료 유지 {m.rule.endMin}분{(m.rule.plans || []).length ? ` · 계획 정지 시간대 ${m.rule.plans.length}개` : ''}</span>}
        {m.rule?.ruleType === 'PATTERN' && <span><b>패턴 규칙</b>{(m.rule.items || []).map((x) => x.label).join(' · ')} · 작업 시작 후 대기 {m.rule.waitMin}분</span>}
        {m.rule?.ruleType === 'PROGRESS' && <span><b>진행 비트</b>설정시간 {m.rule.setTimeAddr} · 끊김 {m.rule.gapMin}분 이어 붙임{m.rule.arrivePv ? ` · 도달 확인 ${m.rule.arrivePv} / ${m.rule.arriveSv} ± ${fmtNum(m.rule.tol)}` : ''}</span>}
        {m.rule?.ruleType === 'SETPOINT' && <span><b>비교</b>설정값 {m.rule.setAddr} ± {fmtNum(m.rule.tol)}{m.rule.unit ? ` ${m.rule.unit}` : ''} · 안정 대기 {m.rule.stableMin}분</span>}
        <span><b>알림 시작/해제</b>연속 {m.alert?.persist}회 / {m.alert?.release}회</span>
        {m.condVer ? <span><b>조건표</b>v{m.condVer}</span> : null}
      </div>
      <div className="det-sec">지표</div>
      <div className="det-scroll det-box-s">
      <table className="det-table">
        <thead><tr><th>No</th><th>종류</th><th>주소</th><th>이름</th><th>집계</th><th>구간(분)</th></tr></thead>
        <tbody>{m.indicators.map((x, i) => (
          <tr key={x.indicatorId}><td className="c">{i + 1}</td><td className="c">{KIND_NAME[x.sourceType]}</td><td className="det-addr">{x.sourceType === 'DB' ? `${x.refAddress}.${x.address}` : <>{x.address || (x.sourceType === 'ALARM' ? '전체(알람별)' : '전체')}{x.refAddress ? ` − ${x.refAddress}` : ''}</>}</td>
            <td>{x.label}</td><td className="c">{x.aggMethod}</td><td className="c">{x.aggWindowMin}</td></tr>))}</tbody>
      </table>
      </div>
      <div className="det-sec">최근 판정 결과 (최근 36건)</div>
      <div className="det-scroll det-box-m">
        <table className="det-table">
          <thead><tr><th style={{ width: 130 }}>기준 시각</th><th style={{ width: 90 }}>단계</th><th style={{ width: 100 }}>{info.value}</th><th>근거</th></tr></thead>
          <tbody>
            {!data.recent.length && <tr><td colSpan={4} className="det-empty">아직 판정 결과가 없습니다. 다음 판정을 기다리세요.</td></tr>}
            {data.recent.map((r) => (
              <tr key={r.baseTime}><td className="c">{r.baseTime}</td><td className="c"><LevelText level={r.level} /></td><td className="num">{fmtNum(r.value)}</td><td className="det-wrap">{r.detail}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.splitAlarm && <>
        <div className="det-sec">알람별 판정 결과 (최근 2일 · 정상이 아니었던 때와 정상으로 돌아온 때)</div>
        <div className="det-sub">알람 전체 지표는 알람마다 따로 계산·판정합니다. 위 결과는 그중 가장 높은 단계를 대표로 보여 주고, 알림·자동 판정은 알람마다 따로 남습니다.</div>
        <div className="det-scroll det-box-m">
          <table className="det-table">
            <thead><tr><th style={{ width: 130 }}>기준 시각</th><th style={{ width: 200 }}>알람</th><th style={{ width: 90 }}>단계</th><th style={{ width: 90 }}>{info.value}</th><th>근거</th></tr></thead>
            <tbody>
              {!data.alarmRecent.length && <tr><td colSpan={5} className="det-empty">최근 2일 동안 주의 이상이 된 알람이 없습니다.</td></tr>}
              {data.alarmRecent.map((r) => (
                <tr key={`${r.targetId}-${r.baseTime}`}><td className="c">{r.baseTime}</td><td className="det-wrap">{r.targetName || r.targetId}</td><td className="c"><LevelText level={r.level} /></td><td className="num">{fmtNum(r.value)}</td><td className="det-wrap">{r.detail}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </>}
      <div className="det-sec">변경 이력</div>
      <div className="det-scroll det-box-s">
      <table className="det-table">
        <thead><tr><th style={{ width: 130 }}>일시</th><th style={{ width: 90 }}>변경자</th><th style={{ width: 70 }}>구분</th><th>내용</th></tr></thead>
        <tbody>
          {!data.audits.length && <tr><td colSpan={4} className="det-empty">이력이 없습니다.</td></tr>}
          {data.audits.map((a, i) => <tr key={i}><td className="c">{a.changedAt}</td><td className="c">{a.changedBy || '-'}</td><td className="c">{a.action}</td><td className="det-wrap">{a.summary}</td></tr>)}
        </tbody>
      </table>
      </div>
    </Modal>
  );
}

function PeriodModal({ target, onClose }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [data, setData] = useState(null);
  const [dist, setDist] = useState(null);
  const [distSrc, setDistSrc] = useState('operate');
  const [distDays, setDistDays] = useState(7);
  const [add, setAdd] = useState({ startAt: '', endAt: localInput(new Date()), memo: '' });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const [trainMsg, setTrainMsg] = useState(null);

  const load = useStableCallback(async () => {
    try {
      const [d, s] = await Promise.all([detApi.model(target.modelId), detApi.scoreDist(target.modelId, distDays, distSrc)]);
      setData(d);
      setDist(s);
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });
  useEffect(() => { load(); }, [load, distSrc, distDays]);

  const savePeriod = async (body) => {
    setBusy(true);
    setErrors({});
    try {
      const r = await detApi.periodSave({ modelId: target.modelId, ...body });
      toast.success(r?.retrainNeeded ? '저장했습니다. 평소 기간이 바뀌어 재학습이 필요합니다.' : '저장했습니다.');
      setAdd({ startAt: '', endAt: localInput(new Date()), memo: '' });
      load();
    } catch (e) {
      if (e?.data?.fields) setErrors(e.data.fields);
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const del = async (p) => {
    if (!(await confirm(`평소 기간 ${p.startAt} ~ ${p.endAt} 을 지울까요?`))) return;
    try {
      await detApi.periodDelete(target.modelId, p.periodId);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };
  const train = async () => {
    setBusy(true);
    setTrainMsg(null);
    try {
      const r = await detApi.train(target.modelId);
      setTrainMsg({ ok: true, text: `학습 완료 — v${r.versionNo}, ${r.trainedRows}행, 쓴 지표 ${r.used.length}개${r.excluded.length ? ` (상수라 뺀 지표: ${r.excluded.join(', ')})` : ''}` });
      load();
    } catch (e) {
      setTrainMsg({ ok: false, text: getErrorMessage(e) });
    } finally {
      setBusy(false);
    }
  };

  const m = data?.model;
  const active = (data?.versions ?? []).find((v) => v.status === 'ACTIVE');
  return (
    <Modal open title={`${T.periodTrain} — ${target.name}`} onClose={onClose} width={1000} busy={busy} fit>
      {!data && <div className="det-empty">불러오는 중…</div>}
      {data && (
        <>
          <div className="det-kv">
            <span><b>상태</b>{m.statusName}</span>
            <span><b>운영 버전</b>{active ? `v${active.versionNo} (${active.trainedRows}행, ${active.createdAt})` : '없음'}</span>
            <span><b>최소 학습 행 수</b>{m.iso?.min_train_rows}</span>
          </div>
          {m.status === 'RETRAIN_NEEDED' && <div className="det-warn">지표·설정·평소 기간이 바뀌었습니다. 지금은 예전 버전으로 판정 중입니다 — [학습 실행]을 눌러 다시 학습하세요.</div>}
          <div className="det-note">평소 기간 = "문제없이 가동된 기간"을 사람이 고릅니다. 모델은 이 기간의 판정 시각마다 지표 값에서 평소 패턴을 배웁니다(평소 기간을 스스로 찾지 않음). 미래 기간·겹치는 기간은 정할 수 없습니다.</div>

          <div className="det-sec">{T.period}</div>
          <div className="det-row">
            <label className="det-f"><span>시작</span><input type="datetime-local" value={add.startAt} onChange={(x) => setAdd((a) => ({ ...a, startAt: x.target.value }))} />{fieldError(errors, 'startAt')}</label>
            <label className="det-f"><span>끝</span><input type="datetime-local" value={add.endAt} onChange={(x) => setAdd((a) => ({ ...a, endAt: x.target.value }))} />{fieldError(errors, 'endAt')}</label>
            <label className="det-f" style={{ flex: 1, minWidth: 200 }}><span>메모</span><input value={add.memo} maxLength={200} onChange={(x) => setAdd((a) => ({ ...a, memo: x.target.value }))} placeholder="정비 후 안정 운전 등" /></label>
            <button type="button" className="ui-btn" onClick={() => savePeriod({ ...add, useYn: 'Y' })} disabled={busy}><IconPlus size={15} />구간 추가</button>
          </div>
          <div className="det-scroll det-box-s">
          <table className="det-table">
            <thead><tr><th>시작</th><th>끝</th><th style={{ width: 70 }}>사용</th><th>메모</th><th style={{ width: 120 }}>수정</th><th style={{ width: 150 }} /></tr></thead>
            <tbody>
              {!data.periods.length && <tr><td colSpan={6} className="det-empty">평소 기간이 없습니다 — 학습 불가. 위에서 기간을 추가하세요.</td></tr>}
              {data.periods.map((p) => (
                <tr key={p.periodId}>
                  <td className="c">{p.startAt}</td><td className="c">{p.endAt}</td><td className="c">{p.useYn === 'Y' ? '사용' : '제외'}</td>
                  <td>{p.memo || ''}</td><td className="c">{p.updatedBy || '-'} {p.updatedAt}</td>
                  <td className="c">
                    <button type="button" className="ui-btn ui-btn-sm" onClick={() => savePeriod({ periodId: p.periodId, startAt: p.startAt, endAt: p.endAt, memo: p.memo, useYn: p.useYn === 'Y' ? 'N' : 'Y' })}>{p.useYn === 'Y' ? '제외' : '사용'}</button>{' '}
                    <button type="button" className="ui-btn ui-btn-sm" onClick={() => del(p)}>삭제</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>

          <div className="det-sec">학습</div>
          <div className="det-row">
            <button type="button" className="ui-btn ui-btn-primary" onClick={train} disabled={busy || !data.periods.some((p) => p.useYn === 'Y')}>학습 실행</button>
            <span className="det-sub">평소 기간마다 판정 기준 시각의 지표를 수집기에서 다시 계산해 학습합니다. 값이 거의 변하지 않는 지표는 빼고, 최소 학습 행 수보다 적으면 학습하지 않습니다.</span>
          </div>
          {trainMsg && <div className={trainMsg.ok ? 'det-note' : 'det-warn'}>{trainMsg.text}</div>}
          <div className="det-scroll det-box-s">
          <table className="det-table">
            <thead><tr><th style={{ width: 50 }}>버전</th><th style={{ width: 80 }}>상태</th><th style={{ width: 70 }}>행 수</th><th>쓴 지표</th><th>뺀 지표(상수)</th><th style={{ width: 130 }}>학습 시각</th></tr></thead>
            <tbody>
              {!data.versions.length && <tr><td colSpan={6} className="det-empty">학습한 적이 없습니다.</td></tr>}
              {data.versions.map((v) => (
                <tr key={v.versionId}><td className="c">v{v.versionNo}</td><td className="c">{v.status === 'ACTIVE' ? '운영' : '보관'}</td><td className="num">{v.trainedRows}</td>
                  <td className="det-wrap">{v.used.join(', ')}</td><td className="det-wrap">{v.excluded.join(', ') || '-'}</td><td className="c">{v.createdAt}</td></tr>
              ))}
            </tbody>
          </table>
          </div>

          <div className="det-sec">점수 분포 — 알림 기준 정하기
            <HoverPop label="분포 보기" width={720} ariaLabel="점수 분포 보기">
              <IsoScoreView dist={dist} loading={!dist} thresholds={m.thresholds} src={distSrc} setSrc={setDistSrc} days={distDays} setDays={setDistDays} />
            </HoverPop></div>
          <div className="det-note">[분포 보기]에 올리면 그림·분포표·백분위표가 나옵니다. 판정 점수가 며칠 쌓인 뒤 상위 5%·1%·0.1% 근처를 보고 [수정] › 알림 기준(주의·경고·심각, "이상(≥)")을 정하세요. 학습 기간 점수는 실제보다 낮게 나옵니다.</div>
        </>
      )}
    </Modal>
  );
}
