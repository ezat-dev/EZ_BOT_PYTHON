/**
 * 기준데이터관리 표 컬럼 만들기 (2026-12-07 사용자 요청 — "컬럼을 웬만하면 다 보이게")
 *
 *   - 머리글: 컬럼 설명(코멘트)에서 괄호·화살표·대시 뒤 설명을 뺀 짧은 이름. 전체 설명은 마우스를 올리면 보인다.
 *   - 폭: 이 쪽에 실제로 보이는 값의 길이 + 머리글(두 줄까지 접힘)로 정한다. 형식별 최소·최대 폭 안에서.
 *   - 맞춤(fit) 켜면: 날짜는 "MM-DD HH:mm"(올해가 아니면 "YY-MM-DD HH:mm"), 소수는 끝의 0을 줄이고,
 *     긴 글 컬럼은 남은 폭을 나눠 쓴다(…로 줄이고 마우스를 올리면 전체). 끄면 값 전체를 보이는 원래 폭.
 */

import { createElement as h } from 'react';

export const NUM_TYPES = new Set(['tinyint', 'smallint', 'mediumint', 'int', 'integer', 'bigint', 'decimal', 'numeric', 'float', 'double', 'real', 'year']);
export const TEXT_TYPES = new Set(['tinytext', 'text', 'mediumtext', 'longtext']);

export const isYn = (c) => c.dataType === 'char' && Number(c.maxLen) === 1 && /(^|_)yn$/i.test(c.name);
export const isDateTime = (c) => c.dataType === 'datetime' || c.dataType === 'timestamp';
export const isLong = (c) => TEXT_TYPES.has(c.dataType) || (c.isChar && Number(c.maxLen) > 200);

/** 짧은 머리글 — "가열(소입1존/가열존) 온도 (℃)" → "가열 온도", "소입1존 현재값 (℃) ← MESH…" → "소입1존 현재값" */
export function shortTitle(c) {
  const cmt = String(c.comment || '').trim();
  if (!cmt) return c.name;
  let s = cmt;
  // 괄호 안 설명을 안쪽부터 뺀다 — "열처리 구분 (침탄소입 / 조질(QT))" → "열처리 구분"
  for (let i = 0; i < 5 && /[(（][^()（）]*[)）]/.test(s); i += 1) s = s.replace(/\s*[(（][^()（）]*[)）]/g, ' ');
  s = s.split(/\s[—–-]\s|—|←|→|[,;:(（]/)[0].replace(/\s+/g, ' ').trim();
  return s || cmt;
}

const FS = 11.5;     // 표 글자 크기(px) — SysBaseDataPage.css .bd-grid 와 맞춘다
const PAD = 12;      // 셀 좌우 여백(5+5) + 테두리 + 여유
const HEAD_MAX = 64; // 머리글 때문에 넓어지는 폭의 한도 — 더 긴 머리글은 잘리고 마우스를 올리면 전체

// 표 글꼴로 잰다 — body 는 다른 글꼴(Times)이라 .ui-theme(관리화면 글꼴: Arial, 맑은 고딕)에서 읽는다
let ctx = null;
let fam = null;
function measurer() {
  if (ctx === false) return false;
  try {
    if (!ctx) {
      const cv = typeof document !== 'undefined' && document.createElement ? document.createElement('canvas') : null;
      ctx = cv?.getContext?.('2d') || false;
      if (!ctx) return false;
    }
    if (!fam) {
      const el = document.querySelector('.bd-grid .ui-grid-table, .ui-theme');
      if (el) fam = getComputedStyle(el).fontFamily;
    }
    return ctx;
  } catch {
    ctx = false;
    return false;
  }
}

/** 글자 폭 (px) — 브라우저에서는 실제 표 글꼴로 잰다. 못 재면 어림(한글 1em, 숫자 0.56em …) */
export function textPx(str, fs = FS, bold = false) {
  const m = measurer();
  if (m) {
    m.font = `${bold ? 'bold ' : ''}${fs}px ${fam || "Arial, 'Malgun Gothic', sans-serif"}`;
    return m.measureText(String(str ?? '')).width;
  }
  let w = 0;
  for (const ch of String(str ?? '')) {
    const cp = ch.codePointAt(0);
    if ((cp >= 0xac00 && cp <= 0xd7a3) || (cp >= 0x1100 && cp <= 0x11ff) || (cp >= 0x3130 && cp <= 0x318f)
      || (cp >= 0x2e80 && cp <= 0x9fff) || (cp >= 0xff00 && cp <= 0xff60) || cp === 0x2103) w += fs * 0.96;
    else if (cp >= 48 && cp <= 57) w += fs * 0.56;
    else if (cp >= 65 && cp <= 90) w += fs * 0.64;
    else if (' .,:;\'|!il()[]'.includes(ch)) w += fs * 0.3;
    else w += fs * 0.52;
  }
  return w;
}

/** 형식 구분 */
export function colKind(c) {
  if (isDateTime(c)) return 'dt';
  if (c.dataType === 'date') return 'date';
  if (isYn(c)) return 'yn';
  if (NUM_TYPES.has(c.dataType)) return 'num';
  if (c.isChar && !isLong(c) && (Number(c.maxLen) || 0) <= 30) return 'code';
  return 'text';
}

const thisYear = () => String(new Date().getFullYear());

/** 셀에 보일 글 (맞춤이면 줄임) */
export function displayValue(c, v, compact) {
  if (v == null) return '';
  const s = String(v);
  if (!compact) return s;
  if (isDateTime(c) && /^\d{4}-\d\d-\d\d[ T]\d\d:\d\d/.test(s)) {
    return s.slice(0, 4) === thisYear() ? s.slice(5, 16).replace('T', ' ') : s.slice(2, 16).replace('T', ' ');
  }
  if (c.dataType === 'decimal' && /^-?\d+\.\d+$/.test(s)) {
    return s.replace(/(\.\d*?[1-9])0+$/, '$1').replace(/\.0+$/, '.0');
  }
  return s;
}

// [최소, 최대, 값이 없을 때] — 맞춤 / 원래 폭
const LIMITS = {
  fit: { dt: [64, 112, 78], date: [64, 80, 74], yn: [30, 52, 38], num: [34, 96, 56], code: [40, 128, 84], text: [60, 220, 120] },
  natural: { dt: [120, 140, 132], date: [76, 90, 82], yn: [36, 60, 44], num: [44, 120, 70], code: [56, 180, 100], text: [90, 260, 180] },
};

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

/**
 * info.columns + 지금 쪽 행 → DataGrid 컬럼 정의
 * @param fit 맞춤(표 폭에 맞춤 + 값 줄임)
 */
export const MIN_COL_W = 32;

/** 머리글 손잡이 두 번 누름 — 이 컬럼 값(지금 쪽)과 머리글에 맞춘 폭 */
export function fitWidth(c, rows, fit) {
  let w = Math.min(HEAD_MAX, Math.max(textPx(shortTitle(c), FS, true) / 2 + 4, FS * 2));
  (rows || []).slice(0, 500).forEach((r) => {
    const x = textPx(displayValue(c, r[c.name], fit), FS, Boolean(c.pk));
    if (x > w) w = x;
  });
  return clamp(Math.ceil(w + PAD), MIN_COL_W, 600);
}

/**
 * @param widths   사용자가 끌어서 정한 폭 { 컬럼: px } — 있으면 자동 폭보다 먼저
 * @param onResizeStart(name, mouseEvent) / onAutoFit(name) 머리글 오른쪽 손잡이
 */
export function buildColumns(infoCols, rows, { fit, pk = [], hidden, widths, onResizeStart, onAutoFit }) {
  const lim = fit ? LIMITS.fit : LIMITS.natural;
  const sample = (rows || []).slice(0, 300);
  const firstPkSingle = pk.length === 1 && infoCols[0]?.name === pk[0];
  return infoCols.map((c, idx) => {
    const kind = colKind(c);
    const title = shortTitle(c);
    let dataW = 0;
    sample.forEach((r) => {
      const w = textPx(displayValue(c, r[c.name], fit), FS, Boolean(c.pk));
      if (w > dataW) dataW = w;
    });
    // 머리글은 두 줄까지 접히므로 절반 폭이면 된다(한 글자보다는 넓게)
    const headW = Math.min(HEAD_MAX, Math.max(textPx(title, FS, true) / 2 + 4, FS * 2));
    const [lo, hi, empty] = lim[kind];
    const want = sample.length ? Math.ceil(Math.max(dataW, headW) + PAD) : Math.max(empty, Math.ceil(headW + PAD));
    const w = clamp(want, lo, hi);
    const def = {
      title,
      field: c.name,
      headerSort: false,
      headerTooltip: `${c.comment || title}\n${c.name} · ${c.columnType}${kind === 'dt' && fit ? '\n(올해 날짜는 연도·초를 줄여 보입니다)' : ''}`,
      hozAlign: kind === 'num' ? 'right' : (kind === 'yn' ? 'center' : undefined),
      cssClass: [c.pk ? 'bd-pk' : '', `bd-k-${kind}`].filter(Boolean).join(' '),
      visible: !(hidden && hidden.has(c.name)),
    };
    if (fit && kind === 'text') {
      def.minWidth = clamp(Math.min(w, 110), lo, hi);
      def.widthGrow = Math.max(1, w / 100);
    } else {
      def.width = w;
    }
    const custom = widths && Number(widths[c.name]);
    if (custom) {
      def.width = Math.max(MIN_COL_W, custom);
      delete def.minWidth;
      delete def.widthGrow;
    }
    if (onResizeStart) {
      const stop = (e) => e.stopPropagation();
      def.title = h('span', { className: 'bd-th' },
        h('span', { className: 'bd-th-t' }, title),
        h('span', {
          className: `bd-rsz${custom ? ' is-custom' : ''}`,
          title: '끌어서 너비 조절 · 두 번 누르면 내용에 맞춤',
          onMouseDown: (e) => onResizeStart(c.name, e),
          onClick: stop,
          onDoubleClick: (e) => { stop(e); onAutoFit?.(c.name); },
        }));
    }
    if (fit && idx === 0 && firstPkSingle && def.width) def.frozen = true;
    const shortened = fit && (kind === 'dt' || c.dataType === 'decimal');
    if (shortened) {
      def.formatter = (cell) => document.createTextNode(displayValue(c, cell.getValue(), true));
      def.tooltip = (_e, cell) => (cell.getValue() == null ? '' : String(cell.getValue()));
    } else {
      def.tooltip = true;
    }
    return def;
  });
}
