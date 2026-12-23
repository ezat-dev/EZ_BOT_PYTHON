import { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { OUTPUT_TYPE_MAP, categoryLabel, compareSizeBadge, edgeMark } from './plcLabels';

/*
 * ⚠️ 관리 화면(ez_bot_web/frontend/src/components/bot/plc/LadderDiagram.jsx)을 옮겨 온 사본이다.
 *    챗봇 위젯 "PLC 입출력" 래더 모달에서 쓴다. 다른 점은 아래 두 가지뿐 — 래더 모양을 고칠 때는 두 곳을 같이 고친다.
 *    1) LadderLoaderContext 를 관리 앱의 ConditionTree 대신 여기서 만든다
 *    2) 오류 문구 함수 getErrorMessage 를 관리 앱의 botApi 대신 여기서 만든다
 */
/** 하위 디바이스(+) 펼치기 — (device) => Promise<DeviceView> */
export const LadderLoaderContext = createContext(null);
const getErrorMessage = (e) => e?.message || '불러오지 못했습니다.';

/**
 * 조건 트리를 래더 모양으로 그린다.
 *
 *   ║─[현재 온도 ≠ 목표 온도]─┬─[히터 일괄 ON]─[승온 정지]─┬──(분당 승온 시작)─║
 *   ║                         └──────[...]────────────────┘                    ║
 *   AND → 가로로 이어지는 직렬, OR → 위아래로 갈라졌다 합쳐지는 병렬
 *
 * 표시 방식(LadderSettingsContext.display)
 *   - 'easy'   : 래더를 몰라도 읽히게 — 접점 자리에 "켜져 있어야 함 / 꺼져 있어야 함",
 *                값이 들어오면 "✓ 일치 / ✗ 불일치"와 현재값.
 *   - 'symbol' : 래더 기호(┤ ├, ┤/├, 비교 상자, 코일).
 *   - 'tree'   : 가로 트리 — AND/OR 묶음 오른쪽에 그 안의 조건이 세로로 늘어서고, 계층은 점선 가지로 잇는다.
 *
 * 점등: LadderValueContext가 값을 주면 접점·비교·코일이 초록(일치)/빨강(불일치)으로 켜진다.
 * 선은 CSS로만 그린다(.ld-ser / .ld-branch 배경의 가로선 + 병렬 가지의 세로선) — 셀 높이가 바뀌어도
 * --ld-wy(전선 높이)만 맞추면 된다.
 */

/**
 * 현재값 — { enabled, bit(device) → true/false/undefined, num(operand) → number/undefined,
 *            testMode, toggle(device), editNumber(device),
 *            raw?(operand) → 표시용 숫자(판정에는 쓰지 않음, 없으면 num을 표시) }
 */
export const LadderValueContext = createContext({ enabled: false, bit: () => undefined, num: () => undefined });

/** { display: 'easy' | 'symbol', editComment(device, comment) } */
export const LadderSettingsContext = createContext({ display: 'easy' });

/** 줄 하나 안에서 펼친 내부릴레이 목록 */
const RungExpandContext = createContext(null);

/**
 * 점검 가이드 초점 (2026-11-30) — { devices: Set(강조할 주소), expand: [자동으로 펼칠 내부릴레이], key }
 * 차근차근 점검의 지금 단계 주소를 테두리로 강조하고, 그 단계까지 가는 릴레이(via 사슬)를 펼쳐 둔다.
 */
export const LadderFocusContext = createContext({ devices: new Set(), expand: [], key: '' });
const focusClass = (focus, ...devs) => (devs.some((d) => d && focus.devices.has(String(d).toUpperCase())) ? ' is-focus' : '');

// ===================== 평가 =====================

const OPS = {
  '=': (a, b) => a === b,
  '<>': (a, b) => a !== b,
  '>': (a, b) => a > b,
  '<': (a, b) => a < b,
  '>=': (a, b) => a >= b,
  '<=': (a, b) => a <= b,
};

/**
 * 조건 트리 평가 — true(일치) / false(불일치) / null(모름: 값이 없거나 펄스처럼 순간값이 필요한 것).
 * AND는 하나라도 거짓이면 거짓, OR는 하나라도 참이면 참 — 모르는 값이 있어도 결론이 나면 낸다.
 */
export function evaluate(node, values) {
  if (!node || !values?.enabled) return null;
  switch (node.type) {
    case 'CONTACT':
    case 'NOT_CONTACT': {
      if (node.edge) return null; // 펄스 접점은 "바뀌는 순간"이라 현재값으로 판정하지 않는다
      const v = values.bit(node.device);
      if (v === undefined) return null;
      return node.type === 'NOT_CONTACT' ? !v : v;
    }
    case 'COMPARE': {
      if (node.compareSize === '$') return null; // 문자열 비교는 숫자 현재값으로 판정하지 않는다
      const a = values.num(node.device);
      const b = values.num(node.constValue);
      if (a === undefined || b === undefined || !OPS[node.compareOp]) return null;
      return OPS[node.compareOp](a, b);
    }
    case 'AND': {
      const vs = node.children.map((c) => evaluate(c, values));
      if (vs.includes(false)) return false;
      return vs.every((v) => v === true) ? true : null;
    }
    case 'OR': {
      const vs = node.children.map((c) => evaluate(c, values));
      if (vs.includes(true)) return true;
      return vs.every((v) => v === false) ? false : null;
    }
    case 'NOT': {
      const v = evaluate(node.children[0], values);
      return v === null ? null : !v;
    }
    default:
      return null; // PULSE
  }
}

/** 트리에 나오는 디바이스(값을 받아 올 대상) — 상수(K10, H1F …)는 뺀다 */
export function collectDevices(node, out = new Set()) {
  if (!node) return out;
  if (node.device && !isConstant(node.device)) out.add(node.device);
  if (node.constValue && !isConstant(node.constValue)) out.add(node.constValue);
  node.children?.forEach((c) => collectDevices(c, out));
  return out;
}

export function isConstant(s) {
  return /^(K-?\d+|H[0-9A-F]+|E-?[\d.]+)$/i.test(String(s ?? ''));
}

/** ✅ 2026-12-22 메인관리자: 주소 더블클릭 → 시뮬레이터 값 바꾸기 (values.edit 이 있을 때만 — PlcIoModal 이 준다) */
const editProps = (values, device, comment) => (values.edit && device && !isConstant(device)
  ? { onDoubleClick: (e) => { e.stopPropagation(); values.edit(device, comment); } }
  : {});
const EDIT_HINT = '\n더블클릭: 값 바꾸기(시뮬레이터, 메인관리자)';

const lampClass = (v) => (v === true ? ' is-on' : v === false ? ' is-off' : '');

/** 같은 연산자 중첩을 한 단계로 — AND(AND(a,b),c) → [a,b,c] */
function flat(node) {
  return node.children.flatMap((c) => (c.type === node.type ? flat(c) : [c]));
}

const OP_TEXT = { '=': '=', '<>': '≠', '>': '>', '<': '<', '>=': '≥', '<=': '≤' };

// ===================== 줄 =====================

/**
 * 출력 하나 = 줄 하나. 머리줄(종류·분류·줄 설명·Step·결과) + 래더 + 펼친 내부릴레이.
 * @param path 이 줄까지 펼쳐 온 디바이스들 — 다시 나오면 순환으로 보고 펼치지 않는다
 * @param register (devices[]) => unregister — 값 받아 올 디바이스 등록(페이지가 주기적으로 조회)
 */
export function LadderRung({ output, type, device, deviceComment, path, compact = false, register }) {
  const values = useContext(LadderValueContext);
  const { display } = useContext(LadderSettingsContext);
  const [open, setOpen] = useState([]);
  const toggle = (dev) => setOpen((list) => (list.includes(dev) ? list.filter((d) => d !== dev) : [...list, dev]));
  const coilState = evaluate(output.tree, values);
  const meta = OUTPUT_TYPE_MAP[type];

  const devices = useMemo(() => [...collectDevices(output.tree, new Set([device]))], [output.tree, device]);
  useEffect(() => (register ? register(devices) : undefined), [register, devices]);

  // 점검 가이드 — 지금 단계로 가는 릴레이가 이 줄에 있으면 펼쳐 둔다(사용자가 접은 것은 다음 단계에서만 다시 펼침)
  const focus = useContext(LadderFocusContext);
  useEffect(() => {
    const want = (focus.expand || []).filter((d) => devices.includes(d) && !path.includes(d));
    if (want.length) setOpen((list) => [...new Set([...list, ...want])]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus.key]);

  return (
    <div className={`ld-block${compact ? ' is-compact' : ''}`}>
      <div className="ld-head">
        <span className={`ld-type ld-type-${type}`}>{compact ? (meta?.badge ?? type) : (meta?.title ?? `${type} 조건`)}</span>
        <span className="ld-meta">
          {categoryLabel(output.categoryCode, output.categoryName)} · {output.section || '—'}
          {output.endStepNo != null && <> · Step {output.startStepNo ?? '?'}~{output.endStepNo}</>}
        </span>
        {output.incomplete && (
          <span className="ld-incomplete" title="명령 안에 명령 사전에 없는 명령어가 있어 조건이 빠졌을 수 있습니다">불완전</span>
        )}
        {coilState !== null && (
          <span className={`ld-result${lampClass(coilState)}`}>
            {coilState ? '조건 충족' : '조건 불충족'}
          </span>
        )}
      </div>

      {/* 래더와 펼친 내부릴레이를 한 영역에 — 맨 바깥 블록은 높이 제한이 있어 넘치면 이 안에서 스크롤된다 */}
      <div className="ld-body">
        <RungExpandContext.Provider value={{ open, toggle, path }}>
          <div className="ld-scroll">
            {display === 'tree' ? (
              <div className="ht-root"><TreeNode node={output.tree} /></div>
            ) : (
              <div className={`ld-rung ld-mode-${display}`}>
                <span className="ld-stub" />
                <LadderNode node={output.tree} />
                <span className="ld-fill" />
                <Coil device={device} comment={deviceComment} type={type} state={coilState} />
                <span className="ld-stub" />
              </div>
            )}
          </div>
        </RungExpandContext.Provider>

        {open.map((dev) => (
          <Expansion key={dev} device={dev} path={[...path, dev]} onClose={() => toggle(dev)} register={register} />
        ))}
      </div>
    </div>
  );
}

// ===================== 요소 =====================

function LadderNode({ node }) {
  if (!node) return null;
  switch (node.type) {
    case 'AND':
      return <div className="ld-ser">{flat(node).map((c) => <LadderNode key={c.id} node={c} />)}</div>;
    case 'OR':
      return (
        <div className="ld-par">
          {flat(node).map((c) => (
            <div key={c.id} className="ld-branch">
              <div className="ld-ser"><LadderNode node={c} /></div>
              <span className="ld-fill" />
            </div>
          ))}
        </div>
      );
    case 'NOT':
      return (
        <div className="ld-ser">
          <LadderNode node={node.children[0]} />
          <Marker label="반전(INV)" text="앞 조건을 뒤집음" kind="inv" />
        </div>
      );
    case 'PULSE':
      return (
        <div className="ld-ser">
          <LadderNode node={node.children[0]} />
          <Marker label={node.edge === 'FALLING' ? '꺼지는 순간(MEF)' : '켜지는 순간(MEP)'}
                  text={node.edge === 'FALLING' ? '조건이 꺼질 때 1회' : '조건이 켜질 때 1회'} kind="pulse" />
        </div>
      );
    case 'COMPARE':
      return <Compare node={node} />;
    default:
      return <Contact node={node} />;
  }
}

/**
 * 이름 영역 — 주소(위) + 코멘트(바로 아래). 코멘트가 없으면 "코멘트 등록 필요"를 보여 주고, 누르면 등록 창이 열린다.
 * 코멘트가 있을 때는 더블클릭으로 고친다(한 번 클릭은 내부릴레이 펼치기에 쓴다).
 */
function NameLabel({ device, comment, link, open, onClick, onEdit }) {
  return (
    <span className={`ld-name${link ? ' is-link' : ''}`}
          onDoubleClick={onEdit && comment ? (e) => { e.stopPropagation(); onEdit(); } : undefined}>
      <span className="ld-name-main" onClick={onClick} title={link ? '눌러서 이 신호를 ON/OFF하는 조건 펼치기' : undefined}>
        {link && <span className="ld-name-arrow">{open ? '-' : '+'}</span>}
        {device}
      </span>
      <CommentLine comment={comment} onEdit={onEdit} />
    </span>
  );
}

/** 코멘트 한 줄 — 없으면 "코멘트 등록 필요"(누르면 등록) */
function CommentLine({ comment, onEdit }) {
  if (comment) {
    return <span className="ld-name-comment" title={onEdit ? `${comment}\n더블클릭: 코멘트 편집` : comment}>{comment}</span>;
  }
  return (
    <span className={`ld-name-comment is-empty${onEdit ? ' is-clickable' : ''}`}
          onClick={onEdit ? (e) => { e.stopPropagation(); onEdit(); } : undefined}
          title={onEdit ? '눌러서 코멘트 등록' : undefined}>
      {/* 위젯(챗봇)에서는 편집하지 않는다 — 코멘트가 없으면 "(코멘트 없음)" (2026-10-23 결정 L5) */}
      {onEdit ? '코멘트 등록 필요' : '(코멘트 없음)'}
    </span>
  );
}

function Contact({ node }) {
  const values = useContext(LadderValueContext);
  const { display, editComment } = useContext(LadderSettingsContext);
  const expand = useContext(RungExpandContext);
  const state = evaluate(node, values);
  const isNot = node.type === 'NOT_CONTACT';
  const cycle = node.expandable && expand.path.includes(node.device);
  const canExpand = node.expandable && !cycle;
  const isOpen = canExpand && expand.open.includes(node.device);
  const raw = values.enabled ? values.bit(node.device) : undefined;
  const focus = useContext(LadderFocusContext);

  const need = node.edge
    ? (node.edge === 'RISING' ? (isNot ? 'OFF되는 순간' : 'ON되는 순간') : (isNot ? 'ON되는 순간' : 'OFF되는 순간'))
    : (isNot ? 'OFF 필요' : 'ON 필요');
  const kindTitle = `${isNot ? 'b접점(OFF일 때 통과)' : 'a접점(ON일 때 통과)'}${node.edge ? ` · ${node.edge === 'RISING' ? '상승' : '하강'} 펄스` : ''}`;
  const title = [`${node.device}${node.comment ? ` — ${node.comment}` : ''}`, kindTitle,
    canExpand ? '이름을 누르면 이 디바이스를 ON/OFF하는 조건을 펼칩니다' : '',
    cycle ? '이미 펼친 디바이스(순환참조 — 자기유지 등)라 더 펼치지 않습니다' : '',
    values.testMode && !node.edge ? '기호를 누르면 테스트 값이 바뀝니다' : ''].filter(Boolean).join('\n');

  const onSymbolClick = values.testMode && !node.edge ? () => values.toggle(node.device) : undefined;

  return (
    <div className={`ld-cell ld-contact${lampClass(state)}${cycle ? ' is-cycle' : ''}${isOpen ? ' is-open' : ''}${focusClass(focus, node.device)}`}
         title={title + (values.edit ? EDIT_HINT : '')} {...editProps(values, node.device, node.comment)}>
      <NameLabel device={node.device} comment={node.comment} link={canExpand} open={isOpen}
                 onClick={canExpand ? () => expand.toggle(node.device) : undefined}
                 onEdit={editComment ? () => editComment(node.device, node.comment) : undefined} />
      {display === 'symbol' ? (
        <span className={`ld-sym ld-sym-${isNot ? 'nc' : 'no'}${onSymbolClick ? ' is-clickable' : ''}`} onClick={onSymbolClick}>
          {node.edge && <span className="ld-edge">{edgeMark(node.edge)}</span>}
        </span>
      ) : (
        <span className={`ld-pill${isNot ? ' is-nc' : ''}${onSymbolClick ? ' is-clickable' : ''}`} onClick={onSymbolClick}>
          {state === true ? '일치' : state === false ? '불일치' : (
            <><span className={`ld-pill-dot${isNot ? ' is-off' : ''}`} />{need}</>
          )}
        </span>
      )}
      {display === 'easy' && raw !== undefined && (
        <span className="ld-now">현재 {raw ? 'ON' : 'OFF'} · {need.replace(' 있어야 함', '야 함')}</span>
      )}
    </div>
  );
}

function Compare({ node }) {
  const values = useContext(LadderValueContext);
  const focus = useContext(LadderFocusContext);
  const { display, editComment } = useContext(LadderSettingsContext);
  const state = evaluate(node, values);
  const a = values.enabled ? values.num(node.device) : undefined;
  const b = values.enabled ? values.num(node.constValue) : undefined;
  // 표시용 값 — raw가 있으면(PLC 값) 판정에 쓰지 않는 값(예: 의미 확인 전인 WORD)도 숫자로 보여 준다
  const shown = values.enabled && values.raw ? values.raw(node.device) : a;
  const op = OP_TEXT[node.compareOp] ?? node.compareOp;
  const size = compareSizeBadge(node.compareSize);
  const side = (dev, comment) => (comment ? `${comment}` : dev);
  const editable = values.testMode && !isConstant(node.device);

  return (
    <div className={`ld-cell ld-cmp${lampClass(state)}${focusClass(focus, node.device, node.constValue)}`}
         {...editProps(values, isConstant(node.device) ? node.constValue : node.device, isConstant(node.device) ? node.constComment : node.comment)}
         title={`비교 조건${size ? `(${size})` : ''}: ${node.device}${node.comment ? `(${node.comment})` : ''} ${node.compareOp} ${node.constValue ?? '?'}${node.constComment ? `(${node.constComment})` : ''}${editable ? '\n상자를 누르면 테스트 값을 바꿉니다' : ''}`}>
      <span className="ld-name">
        <span className="ld-name-main">
          {node.device} {op} {node.constValue ?? '?'}
          {size && <span className="ld-cmp-size">{size}</span>}
        </span>
        {node.comment || node.constComment ? (
          <span className="ld-name-comment" title="더블클릭: 왼쪽 디바이스 코멘트 편집"
                onDoubleClick={editComment ? () => editComment(node.device, node.comment) : undefined}>
            {side(node.device, node.comment)} {op} {isConstant(node.constValue) ? node.constValue : side(node.constValue ?? '?', node.constComment)}
          </span>
        ) : (
          <CommentLine onEdit={editComment ? () => editComment(node.device, node.comment) : undefined} />
        )}
      </span>
      <span className={`ld-cmp-box${editable ? ' is-clickable' : ''}`}
            onClick={editable ? () => values.editNumber(node.device, node.comment) : undefined}>
        {state !== null
          ? `${state ? '[정상]' : '[이상]'} ${fmt(a)} ${op} ${fmt(b)}`
          : display === 'easy' ? '비교 조건' : `${node.device} ${op} ${node.constValue ?? '?'}`}
      </span>
      {display === 'easy' && state === null && (shown !== undefined || b !== undefined) && (
        <span className="ld-now">현재 {fmt(shown)} {op} {fmt(b)}</span>
      )}
    </div>
  );
}

const fmt = (v) => (v === undefined ? '?' : Number.isInteger(v) ? String(v) : v.toFixed(2));

/** 반전(INV)·펄스화(MEP/MEF) 표시 */
function Marker({ label, text, kind }) {
  const { display } = useContext(LadderSettingsContext);
  return (
    <div className={`ld-cell ld-marker ld-marker-${kind}`} title={text}>
      <span className="ld-name">
        <span className="ld-name-main">{kind === 'inv' ? 'INV' : label.slice(-4, -1)}</span>
        <span className="ld-name-comment">{display === 'easy' ? label.replace(/\(.*\)/, '') : text}</span>
      </span>
      <span className={`ld-sym ld-sym-${kind === 'inv' ? 'inv' : 'pulse'}`}>{kind === 'pulse' && <span className="ld-edge">↕</span>}</span>
    </div>
  );
}

const COIL_TEXT = {
  OUT: ['', 'ON'],
  SET: ['S', 'ON(유지)'],
  RST: ['R', 'OFF'],
  FF: ['FF', '반전'],
  PLS: ['PLS', '1스캔 ON'],
  PLF: ['PLF', '1스캔 ON'],
};

function Coil({ device, comment, type, state }) {
  const { display, editComment } = useContext(LadderSettingsContext);
  const focus = useContext(LadderFocusContext);
  // ✅ 2026-12-22: 코일은 PLC 실제 값을 먼저 보인다 — 예전에는 "조건 계산 결과"만 보여서, 펼친 래더의 코일(동작 안 함)과
  //    위 래더의 같은 주소 접점(현재 ON)이 서로 달라 보였다. 조건 결과는 아래 작은 줄에, 실제 값과 다르면 주황으로 알린다.
  //    (SET/RST·타이머는 조건과 실제 값이 다를 수 있다 — 유지·시간 지연. 다른 곳에서 같은 코일을 쓰는 경우도 있다)
  const values = useContext(LadderValueContext);
  const actual = values.enabled ? values.bit(device) : undefined;
  const lamp = actual !== undefined ? actual : state;
  const differs = actual !== undefined && state !== null && actual !== state && (type === 'OUT' || type === 'COIL');
  const [letter, action] = COIL_TEXT[type] ?? [type, type];
  const pill = actual !== undefined
    ? (actual ? '● 현재 ON' : '○ 현재 OFF')
    : state === true ? `● ${action}` : state === false ? `○ 동작 안 함` : `→ ${action}`;
  const condText = state === null ? '' : `조건 ${state ? '충족' : '불충족'}`;
  return (
    <div className={`ld-cell ld-coil ld-coil-${type}${lampClass(lamp)}${differs ? ' is-differ' : ''}${focusClass(focus, device)}`}
         {...editProps(values, device, comment)}
         title={`${device}${comment ? ` — ${comment}` : ''} · ${type}${actual !== undefined ? `\n실제 값: ${actual ? 'ON' : 'OFF'}` : ''}${condText ? `\n래더 ${condText}` : ''}${differs ? '\n조건 결과와 실제 값이 다릅니다 (다른 줄에서 같은 코일을 쓰거나, 타이머 지연·값 갱신 시차일 수 있음)' : ''}`}>
      <NameLabel device={device} comment={comment} onEdit={editComment ? () => editComment(device, comment) : undefined} />
      {display === 'easy' ? (
        <span className="ld-coil-pill">{pill}</span>
      ) : (
        <span className="ld-coil-sym">{letter}</span>
      )}
      {display === 'easy' && actual !== undefined && condText && (
        <span className={`ld-now${differs ? ' is-differ' : ''}`}>{condText}{differs ? ' · 실제와 다름' : ''}</span>
      )}
    </div>
  );
}

// ===================== 가로 트리 =====================

const TREE_OP = {
  AND: ['AND', '모두 맞아야 함'],
  OR: ['OR', '하나만 맞으면 됨'],
  NOT: ['NOT', '앞 조건을 뒤집음(INV)'],
};

/**
 * 가로 트리 노드 — 묶음(AND/OR/NOT/PULSE)은 왼쪽에 알약, 오른쪽에 자식들을 세로로 쌓고
 * 점선 가지(.ht-kids의 줄기 + .ht-kid의 곁가지)로 잇는다. 같은 연산자 중첩은 한 단계로 펼친다.
 */
function TreeNode({ node }) {
  const values = useContext(LadderValueContext);
  if (!node) return null;
  if (!['AND', 'OR', 'NOT', 'PULSE'].includes(node.type)) return <TreeLeaf node={node} />;

  const kids = node.type === 'AND' || node.type === 'OR' ? flat(node) : node.children;
  const state = evaluate(node, values);
  const [label, desc] = node.type === 'PULSE'
    ? [`PULSE${edgeMark(node.edge)}`, node.edge === 'FALLING' ? '꺼지는 순간(MEF)' : '켜지는 순간(MEP)']
    : TREE_OP[node.type];
  return (
    <div className="ht-node">
      <span className={`ht-op ht-op-${node.type}${lampClass(state)}`} title={desc}>
        <span className="ht-op-label">{label}</span>
        <span className="ht-op-desc">{desc}{kids.length > 2 ? ` · ${kids.length}개` : ''}</span>
      </span>
      <div className="ht-kids">
        {kids.map((c) => <div key={c.id} className="ht-kid"><TreeNode node={c} /></div>)}
      </div>
    </div>
  );
}

/** 트리의 잎 — 주소(위) + 코멘트(아래), 조건 설명/판정 */
function TreeLeaf({ node }) {
  const values = useContext(LadderValueContext);
  const focus = useContext(LadderFocusContext);
  const { editComment } = useContext(LadderSettingsContext);
  const expand = useContext(RungExpandContext);
  const state = evaluate(node, values);
  const edit = editComment ? () => editComment(node.device, node.comment) : undefined;

  if (node.type === 'COMPARE') {
    const op = OP_TEXT[node.compareOp] ?? node.compareOp;
    const size = compareSizeBadge(node.compareSize);
    const a = values.enabled ? values.num(node.device) : undefined;
    const b = values.enabled ? values.num(node.constValue) : undefined;
    const editable = values.testMode && !isConstant(node.device);
    return (
      <div className={`ht-leaf ht-leaf-cmp${lampClass(state)}${editable ? ' is-clickable' : ''}${focusClass(focus, node.device, node.constValue)}`}
           {...editProps(values, isConstant(node.device) ? node.constValue : node.device, node.comment)}
           onClick={editable ? () => values.editNumber(node.device, node.comment) : undefined}
           title={editable ? '눌러서 테스트 값 바꾸기' : '비교 조건 (S1 연산자 S2)'}>
        <span className="ht-leaf-addr">
          {node.device} {op} {node.constValue ?? '?'}
          {size && <span className="ld-cmp-size">{size}</span>}
        </span>
        {node.comment || node.constComment ? (
          <span className="ld-name-comment">
            {node.comment || node.device} {op} {isConstant(node.constValue) ? node.constValue : (node.constComment || node.constValue)}
          </span>
        ) : <CommentLine onEdit={edit} />}
        <span className="ht-leaf-state">{state === null ? '비교 조건' : `${state ? '[정상]' : '[이상]'} ${fmt(a)} ${op} ${fmt(b)}`}</span>
      </div>
    );
  }

  const isNot = node.type === 'NOT_CONTACT';
  const cycle = node.expandable && expand.path.includes(node.device);
  const canExpand = node.expandable && !cycle;
  const isOpen = canExpand && expand.open.includes(node.device);
  const need = node.edge
    ? (node.edge === 'RISING' ? (isNot ? 'OFF되는 순간' : 'ON되는 순간') : (isNot ? 'ON되는 순간' : 'OFF되는 순간'))
    : (isNot ? 'OFF 필요' : 'ON 필요');
  const testable = values.testMode && !node.edge;
  return (
    <div className={`ht-leaf${isNot ? ' is-nc' : ''}${lampClass(state)}${cycle ? ' is-cycle' : ''}${focusClass(focus, node.device)}`}
         title={values.edit ? EDIT_HINT.trim() : undefined} {...editProps(values, node.device, node.comment)}>
      <span className={`ht-leaf-addr${canExpand ? ' is-link' : ''}`}
            onClick={canExpand ? () => expand.toggle(node.device) : undefined}
            title={canExpand ? '눌러서 이 신호를 ON/OFF하는 조건 펼치기' : cycle ? '이미 펼친 디바이스(순환참조)' : undefined}>
        {canExpand && <span className="ld-name-arrow">{isOpen ? '-' : '+'}</span>}
        {node.device}{edgeMark(node.edge)}
        {cycle && <span className="ht-cycle"> 순환</span>}
      </span>
      <span onDoubleClick={node.comment && edit ? edit : undefined}>
        <CommentLine comment={node.comment} onEdit={edit} />
      </span>
      <span className={`ht-leaf-state${testable ? ' is-clickable' : ''}`}
            onClick={testable ? () => values.toggle(node.device) : undefined}
            title={testable ? '눌러서 테스트 값 0↔1' : undefined}>
        {state === true ? '일치' : state === false ? '불일치' : (
          <><span className={`ld-pill-dot${isNot ? ' is-off' : ''}`} />{need}</>
        )}
      </span>
    </div>
  );
}

// ===================== 내부릴레이 펼치기 =====================

function Expansion({ device, path, onClose, register }) {
  const loader = useContext(LadderLoaderContext);
  const [state, setState] = useState({ loading: true, data: null, error: null });

  // 조회(화면 단위 캐시라 같은 디바이스는 다시 받지 않는다)
  useEffect(() => {
    let alive = true;
    loader(device)
      .then((data) => alive && setState({ loading: false, data, error: null }))
      .catch((e) => alive && setState({ loading: false, data: null, error: getErrorMessage(e) }));
    return () => { alive = false; };
  }, [device, loader]);

  const outputs = state.data
    ? Object.entries(state.data.outputs ?? {}).flatMap(([t, list]) => list.map((o) => ({ ...o, type: t })))
    : [];

  return (
    <div className="ld-expansion">
      <div className="ld-expansion-head">
        <span className="ld-expansion-dev">{state.data?.comment ? `${state.data.comment} (${device})` : device}</span>
        <span className="ld-meta">이 디바이스를 켜고 끄는 조건 {outputs.length ? `${outputs.length}곳` : ''}</span>
        <button type="button" className="ld-expansion-close" onClick={onClose}>접기</button>
      </div>
      {state.loading && <div className="ld-muted">불러오는 중…</div>}
      {state.error && <div className="ld-error">{state.error}</div>}
      {state.data && outputs.length === 0 && <div className="ld-muted">출력 조건이 없습니다.</div>}
      {outputs.map((o) => (
        <LadderRung key={o.outputId} output={o} type={o.type} device={device} deviceComment={state.data?.comment}
                    path={path} compact register={register} />
      ))}
    </div>
  );
}
