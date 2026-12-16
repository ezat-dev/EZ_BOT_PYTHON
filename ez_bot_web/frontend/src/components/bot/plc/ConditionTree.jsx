import { createContext, useContext, useState } from 'react';
import { IconAlertTriangle, IconChevronRight } from '@tabler/icons-react';
import { getErrorMessage } from '../../../api/bot/botApi';
import { OUTPUT_TYPE_MAP, categoryLabel, compareSizeBadge, edgeMark } from './plcLabels';

/**
 * 조건 트리 렌더러 — 처음 받은 래더 데모 화면(ui_reference_demo.html)의 트리 표현을 옮긴 것.
 *
 *   AND / OR      → 연산자 알약 + 들여쓴 자식
 *   NOT / PULSE   → 알약 + 자식 하나
 *   CONTACT       → 접점 칩 (b접점은 NOT, 펄스 접점은 ↑/↓)
 *   COMPARE       → [S1 op S2] 보라색 칩
 *   expandable    → "펼치기" 버튼 — 그 디바이스(내부릴레이)의 출력 조건을 아래에 붙인다
 *
 * 펼치기는 이미 지나온 디바이스(path)면 순환으로 보고 더 펼치지 않는다.
 * 데모의 모의 ON/OFF 값은 실제 PLC 값 연동이 없어 넣지 않았다.
 */

/** 펼치기 조회 함수 — 화면이 디바이스별로 캐시해서 넘긴다: (device) => Promise<DeviceView> */
export const LadderLoaderContext = createContext(null);

/**
 * 같은 연산자의 중첩을 한 단계로 펼친 자식 목록 — 보여 줄 때만.
 * 래더는 AND(AND(AND(a,b),c),d)처럼 왼쪽으로 깊어지는데, AND [a,b,c,d]와 뜻이 같고 훨씬 읽기 쉽다.
 */
function flatChildren(node) {
  return node.children.flatMap((c) => (c.type === node.type ? flatChildren(c) : [c]));
}

export default function ConditionTree({ node, path }) {
  if (!node) return null;

  if (node.type === 'AND' || node.type === 'OR' || node.type === 'NOT' || node.type === 'PULSE') {
    const label = node.type === 'PULSE' ? `PULSE${edgeMark(node.edge)}` : node.type;
    const kids = node.type === 'AND' || node.type === 'OR' ? flatChildren(node) : node.children;
    return (
      <div className="pl-tree-node">
        <div className="pl-node-row">
          <span className={`pl-op pl-op-${node.type}`} title={OP_TITLE[node.type]}>{label}</span>
          {kids.length > 2 && <span className="pl-op-count">{kids.length}개</span>}
        </div>
        <div className="pl-node-kids">
          {kids.map((c) => <ConditionTree key={c.id} node={c} path={path} />)}
        </div>
      </div>
    );
  }

  if (node.type === 'COMPARE') {
    return (
      <div className="pl-node-row">
        <span className="pl-chip pl-chip-cmp" title="비교 접점 (S1 연산자 S2)">
          {node.device} {node.compareOp} {node.constValue ?? '?'}
          {compareSizeBadge(node.compareSize) && ` (${compareSizeBadge(node.compareSize)})`}
        </span>
      </div>
    );
  }

  return <ContactNode node={node} path={path} />;
}

const OP_TITLE = {
  AND: '직렬 — 모두 참이어야 함',
  OR: '병렬 — 하나라도 참이면 됨',
  NOT: '연산결과 반전 (INV)',
  PULSE: '연산결과 펄스화 (MEP/MEF) — 조건이 바뀌는 순간 1스캔만',
};

function ContactNode({ node, path }) {
  const loader = useContext(LadderLoaderContext);
  const [open, setOpen] = useState(false);
  const [state, setState] = useState({ loading: false, data: null, error: null });
  const isNot = node.type === 'NOT_CONTACT';
  const label = `${node.device}${edgeMark(node.edge)}`;

  if (node.expandable && path.includes(node.device)) {
    return (
      <div className="pl-node-row">
        <span className={`pl-chip${isNot ? ' is-not' : ''}`}>{label}</span>
        <span className="pl-cycle">순환참조 — 더 펼치지 않음</span>
      </div>
    );
  }

  if (!node.expandable) {
    return (
      <div className="pl-node-row">
        <span className={`pl-chip${isNot ? ' is-not' : ''}`} title={node.edge ? '펄스 접점' : undefined}>{label}</span>
      </div>
    );
  }

  const toggle = () => {
    const next = !open;
    setOpen(next);
    if (next && !state.data && !state.loading) {
      setState({ loading: true, data: null, error: null });
      loader(node.device)
        .then((data) => setState({ loading: false, data, error: null }))
        .catch((e) => setState({ loading: false, data: null, error: getErrorMessage(e) }));
    }
  };

  return (
    <>
      <div className="pl-node-row">
        <button type="button" className={`pl-expand${open ? ' is-open' : ''}`} onClick={toggle}>
          <IconChevronRight size={13} className="pl-expand-chev" />
          {isNot ? 'NOT ' : ''}{label} <span className="pl-expand-hint">(내부릴레이)</span>
        </button>
      </div>
      {open && (
        <div className="pl-expand-sub">
          {state.loading && <div className="pl-muted">불러오는 중…</div>}
          {state.error && <div className="pl-error">{state.error}</div>}
          {state.data && <SubOutputs view={state.data} path={[...path, node.device]} />}
        </div>
      )}
    </>
  );
}

/** 펼친 디바이스의 출력들 — 종류 뱃지 + 트리 */
function SubOutputs({ view, path }) {
  const groups = Object.entries(view.outputs ?? {});
  if (groups.length === 0) return <div className="pl-muted">출력 조건이 없습니다.</div>;
  const cats = new Map();
  groups.forEach(([, list]) => list.forEach((o) => cats.set(o.categoryCode, categoryLabel(o.categoryCode, o.categoryName))));
  return (
    <>
      <div className="pl-expand-head">출처 분류: {[...cats.values()].join(', ')}</div>
      {groups.map(([type, list]) => list.map((o) => (
        <div key={o.outputId} className="pl-sub-output">
          <div className="pl-sub-output-head">
            <span className={`pl-badge pl-badge-${type}`}>{OUTPUT_TYPE_MAP[type]?.badge ?? type}</span>
            <span className="pl-muted">{categoryLabel(o.categoryCode, o.categoryName)} · {o.section || '—'}</span>
            {o.incomplete && <IncompleteBadge />}
          </div>
          <ConditionTree node={o.tree} path={path} />
        </div>
      )))}
    </>
  );
}

export function IncompleteBadge() {
  return (
    <span className="pl-incomplete" title="명령 안에 명령 사전에 없는 명령어가 있어 조건이 빠졌을 수 있습니다">
      <IconAlertTriangle size={12} /> 불완전
    </span>
  );
}
