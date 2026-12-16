import { useState } from 'react';

/**
 * 평평한 노드 목록을 parent_id로 실제 부모-자식 트리로 묶는다.
 * 부모가 목록에 없는 노드는 최상위로 둔다(원본 buildNodeTree와 같다).
 * @returns [{ data, children: [...] }]
 */
export function buildNodeTree(nodesOfFac) {
  const byId = {};
  nodesOfFac.forEach((n) => { byId[n.id] = { data: n, children: [] }; });
  const roots = [];
  nodesOfFac.forEach((n) => {
    if (n.parent_id && byId[n.parent_id]) byId[n.parent_id].children.push(byId[n.id]);
    else roots.push(byId[n.id]);
  });
  return roots;
}

/** 노드와 그 하위 노드 전부(재귀)의 data */
export function collectNodeAndDescendants(node, out = []) {
  out.push(node.data);
  node.children.forEach((c) => collectNodeAndDescendants(c, out));
  return out;
}

/**
 * 보전이력 좌측 목록: 설비(MES) → 인덱스 노드(여러 단계), 그 아래 "MES 외 설비"(공통코드 MAINT_EXTRA_FAC).
 * 한 줄 리스트 행(2026-12-02 UI 지침 2번): [+/-] 이름 …… [하위 건수] [▲▼] [+]. 하위는 들여쓰기로만 구분(폴더 아이콘 없음).
 *
 * 설비·노드를 누르면 선택되고, 하위가 있으면 펼침/접힘도 같이 바뀐다(원본과 같다).
 * 펼침 상태는 처음엔 모두 펼침.
 */
export default function MaintTree({
  facilities, extraFacs, indexNodes, loaded, selection,
  onSelectFac, onSelectNode, onAddChild, onRename, onDelete, onMove,
}) {
  const [collapsedFacs, setCollapsedFacs] = useState({});   // { fac_code: true } = 접힘
  const [collapsedNodes, setCollapsedNodes] = useState({}); // { node_id: true } = 접힘

  if (!loaded) return <span className="mh-tree-empty">로딩 중...</span>;
  if (!facilities.length && !extraFacs.length) return <span className="mh-tree-empty">설비가 없습니다.</span>;

  const renderNode = (fac, node, depth, out, kp) => {
    const n = node.data;
    const hasChildren = node.children.length > 0;
    const expanded = !collapsedNodes[n.id];
    const selected = selection?.facCode === fac.fac_code && selection?.nodeId === n.id;

    const act = (fn) => (e) => { e.stopPropagation(); fn(); };

    out.push(
      <div
        key={`${kp}n-${n.id}`}
        className={`mh-node is-child${selected ? ' is-selected' : ''}`}
        style={{ paddingLeft: 8 + depth * 22 }}
        onClick={() => {
          onSelectNode(fac, n);
          if (hasChildren) setCollapsedNodes((c) => ({ ...c, [n.id]: expanded }));
        }}
      >
        <span className={`mh-caret${hasChildren ? '' : ' is-empty'}`}>{hasChildren ? (expanded ? '-' : '+') : ''}</span>
        <span className="mh-name" title={n.name}>{n.name}</span>
        <span className="mh-fill" />
        {hasChildren && <span className="mh-count" title="하위 항목 수">{node.children.length}</span>}
        <span className="mh-node-actions">
          <button type="button" className="mh-act-text" title="이름변경" onClick={act(() => onRename(n))}>수정</button>
          <button type="button" className="mh-act-text is-del" title="이 항목 삭제" onClick={act(() => onDelete(node))}>삭제</button>
        </span>
        <span className="mh-move-group">
          <button type="button" className="mh-move-btn" title="위로" onClick={act(() => onMove(n.id, 'up'))}>&#9650;</button>
          <button type="button" className="mh-move-btn" title="아래로" onClick={act(() => onMove(n.id, 'down'))}>&#9660;</button>
        </span>
        <button
          type="button"
          className="mh-add-btn"
          title="이 아래에 하위 항목 추가"
          onClick={act(() => {
            setCollapsedNodes((c) => ({ ...c, [n.id]: false }));
            onAddChild(fac, n.id);
          })}
        >
          +
        </button>
      </div>,
    );

    if (expanded) node.children.forEach((c) => renderNode(fac, c, depth + 1, out, kp));
  };

  const renderFac = (f, out, kp) => {
    const nodesOfFac = indexNodes.filter((n) => n.fac_code === f.fac_code);
    const hasChildren = nodesOfFac.length > 0;
    const expanded = !collapsedFacs[f.fac_code];
    const selected = selection?.facCode === f.fac_code && !selection?.nodeId;

    const roots = buildNodeTree(nodesOfFac);
    out.push(
      <div
        key={`${kp}f-${f.fac_code}`}
        className={`mh-node${selected ? ' is-selected' : ''}`}
        onClick={() => {
          onSelectFac(f);
          if (hasChildren) setCollapsedFacs((c) => ({ ...c, [f.fac_code]: expanded }));
        }}
      >
        <span className={`mh-caret${hasChildren ? '' : ' is-empty'}`}>{hasChildren ? (expanded ? '-' : '+') : ''}</span>
        <span className="mh-name" title={f.fac_name}>{f.fac_name}</span>
        <span className="mh-fill" />
        {hasChildren && <span className="mh-count" title="하위 항목 수">{roots.length}</span>}
        <button
          type="button"
          className="mh-add-btn"
          title="하위 항목 추가"
          onClick={(e) => {
            e.stopPropagation();
            setCollapsedFacs((c) => ({ ...c, [f.fac_code]: false }));
            onAddChild(f, null);
          }}
        >
          +
        </button>
      </div>,
    );

    if (expanded) roots.forEach((node) => renderNode(f, node, 1, out, kp));
  };

  const out = [];
  facilities.forEach((f) => renderFac(f, out, "m"));
  if (extraFacs.length) {
    out.push(<div key="divider" className="mh-node is-divider">MES 외 설비</div>);
    extraFacs.forEach((f) => renderFac(f, out, "x"));
  }
  return out;
}
