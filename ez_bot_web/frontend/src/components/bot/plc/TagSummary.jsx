import { useEffect, useMemo, useRef, useState } from 'react';
import { IconApi, IconDownload } from '@tabler/icons-react';
import plcApi from '../../../api/bot/plcApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import DataGrid from '../../common/DataGrid';
import { useToast } from '../../common/Toast';
import loadSheetJs from '../admManual/loadSheetJs';
import TagApiPreview from './TagApiPreview';
import { isConstant } from './LadderDiagram';
import { OUTPUT_TYPES, OUTPUT_TYPE_MAP } from './plcLabels';

/**
 * 태그 요약 — 고른 주소의 조건에 들어 있는 주소(태그)를 표로 모아 보여 준다.
 *
 *  - 리스트: 주소 · 코멘트를 중복 없이 나온 순서대로
 *  - 트리:  구분(코일/SET/RST …) · 상위주소 · 하위주소 · 코멘트. 하위주소가 다른 곳에서 출력으로 쓰이면
 *           그 조건의 태그가 아래로 이어진다(포함 관계). 몇 단계까지 볼지는 고른다(서버 depth, 순환은 끊긴다).
 *  - 행을 더블클릭하면 그 주소의 코멘트를 고친다(래더 화면과 같다).
 *  - [API 요청 URL 미리보기] — 이 태그들의 현재값을 C# PLC API로 읽는 요청(주소창용 URL·fetch 코드·바로 보내기).
 *  - [엑셀 다운로드] — 보고 있는 방식 그대로 .xlsx로 받는다(리스트는 검색 필터가 걸린 행, 트리는 접힌 행까지 전부 + 단계 열).
 *
 * @param view 지금 화면의 조회 결과(depth 0) — 바뀌면(코멘트 수정 등) 다시 받는다
 */

const DEPTHS = [
  { value: 0, label: '바로 아래만' },
  { value: 1, label: '2단계' },
  { value: 2, label: '3단계' },
];

const typeLabel = (t) => {
  const m = OUTPUT_TYPE_MAP[t];
  return m ? `${m.badge === 'COIL' ? '코일' : m.value}` : t;
};

function readPref(key, fallback) {
  try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; }
}
function writePref(key, v) {
  try { localStorage.setItem(key, String(v)); } catch { /* 무시 */ }
}

/** 조건 트리 → 나온 순서대로 태그 [{ addr, comment, node }] (상수 제외) */
function collectTags(node, out = []) {
  if (!node) return out;
  if (node.type === 'CONTACT' || node.type === 'NOT_CONTACT') {
    out.push({ addr: node.device, comment: node.comment, node });
  } else if (node.type === 'COMPARE') {
    if (node.device && !isConstant(node.device)) out.push({ addr: node.device, comment: node.comment, node: null });
    if (node.constValue && !isConstant(node.constValue)) out.push({ addr: node.constValue, comment: node.constComment, node: null });
  }
  node.children?.forEach((c) => collectTags(c, out));
  return out;
}

/** 출력 종류 순서대로 [type, outputs] */
function outputsInOrder(view) {
  const outs = view?.outputs ?? {};
  return OUTPUT_TYPES.map((t) => [t.value, outs[t.value]])
    .concat(Object.entries(outs).filter(([t]) => !OUTPUT_TYPE_MAP[t]))
    .filter(([, list]) => list?.length);
}

/** 트리 행 — 같은 상위주소·구분 안에서는 같은 주소를 한 번만 */
function treeRows(view, seq) {
  const rows = [];
  for (const [type, list] of outputsInOrder(view)) {
    const seen = new Set();
    for (const o of list) {
      for (const t of collectTags(o.tree)) {
        if (seen.has(t.addr)) continue;
        seen.add(t.addr);
        const row = {
          id: ++seq.n, type: typeLabel(type), parent: view.device, addr: t.addr, comment: t.comment ?? '',
          more: Boolean(t.node?.expandable && !t.node?.expansion),
        };
        const kids = t.node?.expansion ? treeRows(t.node.expansion, seq) : [];
        if (kids.length) row._children = kids;
        rows.push(row);
      }
    }
  }
  return rows;
}

/** 리스트 행 — 모든 단계의 태그를 중복 없이(고른 주소 자신은 뺀다) */
function listRows(view) {
  const map = new Map();
  const walk = (v) => {
    for (const [, list] of outputsInOrder(v)) {
      for (const o of list) {
        for (const t of collectTags(o.tree)) {
          if (t.addr === view.device) continue;
          if (!map.has(t.addr)) map.set(t.addr, { addr: t.addr, comment: t.comment ?? '' });
          if (t.node?.expansion) walk(t.node.expansion);
        }
      }
    }
  };
  walk(view);
  return [...map.values()].map((r, i) => ({ id: i + 1, no: i + 1, ...r }));
}

const commentCell = (cell) => {
  const v = cell.getValue();
  if (v) return v;
  const span = document.createElement('span');
  span.className = 'pl-tags-nocmt';
  span.textContent = '코멘트 등록 필요';
  return span;
};

const addrCell = (cell) => {
  const d = cell.getRow().getData();
  const span = document.createElement('span');
  span.className = 'pl-tags-addr';
  span.textContent = d.addr;
  if (d.more) {
    const m = document.createElement('span');
    m.className = 'pl-tags-more';
    m.textContent = ' (+)';
    m.title = '다른 곳에서 출력으로 쓰입니다 — 단계를 늘리면 아래에 이어집니다';
    span.appendChild(m);
  }
  return span;
};

/** 값 읽기 API에 보낼 주소 — 고른 주소 자신, 태그(리스트 순서), 비교에 쓰인 상수(K12 …) 순. 중복 없이. */
function apiAddresses(view) {
  if (!view) return [];
  const consts = new Set();
  const walk = (v) => {
    for (const [, list] of outputsInOrder(v)) {
      for (const o of list) {
        const visit = (n) => {
          if (!n) return;
          if (n.type === 'COMPARE') {
            if (n.device && isConstant(n.device)) consts.add(n.device.toUpperCase());
            if (n.constValue && isConstant(n.constValue)) consts.add(n.constValue.toUpperCase());
          }
          if (n.expansion) walk(n.expansion);
          n.children?.forEach(visit);
        };
        visit(o.tree);
      }
    }
  };
  walk(view);
  return [...new Set([view.device, ...listRows(view).map((r) => r.addr), ...consts])];
}

/** 트리 행 → 엑셀용 평면 행(단계 열을 붙인다) */
function flattenTree(rows, level = 1, out = []) {
  for (const r of rows) {
    out.push({ 단계: level, 구분: r.type, 상위주소: r.parent, 하위주소: r.addr, 코멘트: r.comment });
    if (r._children) flattenTree(r._children, level + 1, out);
  }
  return out;
}

const DEPTH_LABEL = Object.fromEntries(DEPTHS.map((d) => [d.value, d.label]));

const LIST_COLUMNS = [
  { title: 'No', field: 'no', width: 64, hozAlign: 'center', headerSort: false },
  { title: '주소', field: 'addr', width: 160, formatter: addrCell, headerFilter: 'input', headerFilterPlaceholder: '주소 검색' },
  { title: '코멘트', field: 'comment', minWidth: 200, widthGrow: 3, formatter: commentCell, headerFilter: 'input', headerFilterPlaceholder: '코멘트 검색' },
];

const TREE_COLUMNS = [
  { title: '구분', field: 'type', width: 130, headerSort: false },
  { title: '상위주소', field: 'parent', width: 130, headerSort: false, cssClass: 'pl-tags-mono' },
  { title: '하위주소', field: 'addr', width: 150, headerSort: false, formatter: addrCell },
  { title: '코멘트', field: 'comment', minWidth: 200, widthGrow: 3, headerSort: false, formatter: commentCell },
];
const TREE_OPTIONS = { dataTree: true, dataTreeStartExpanded: true, dataTreeElementColumn: 'type' };

export default function TagSummary({ plcId, device, view, editComment }) {
  const toast = useToast();
  const gridRef = useRef(null);
  const [exporting, setExporting] = useState(false);
  const [apiOpen, setApiOpen] = useState(false);
  const [plcCode, setPlcCode] = useState('');
  const [kind, setKind] = useState(() => readPref('bot_plc_tags_kind', 'list'));
  const [depth, setDepth] = useState(() => Number(readPref('bot_plc_tags_depth', '1')) || 0);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!plcId || !device) return undefined;
    let alive = true;
    setLoading(true);
    setError(null);
    plcApi.device(plcId, device, depth)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(getErrorMessage(e)))
      .finally(() => alive && setLoading(false));
    return () => { alive = false; };
  }, [plcId, device, depth, view]);

  const rows = useMemo(() => {
    if (!data) return [];
    return kind === 'tree' ? treeRows(data, { n: 0 }) : listRows(data);
  }, [data, kind]);

  // API 미리보기의 plcId 기본값 — 이 PLC의 코드(bot_adm_plc.plc_code)
  useEffect(() => {
    if (!plcId) return undefined;
    let alive = true;
    plcApi.list({}).then((list) => {
      if (alive) setPlcCode((list ?? []).find((p) => p.id === plcId)?.plc_code ?? '');
    }, () => {});
    return () => { alive = false; };
  }, [plcId]);

  const addresses = useMemo(() => apiAddresses(data), [data]);

  const count = useMemo(() => (kind === 'tree' ? listRows(data ?? { outputs: {} }).length : rows.length), [kind, data, rows]);

  const exportExcel = async () => {
    setExporting(true);
    try {
      const XLSX = await loadSheetJs();
      let sheetRows;
      let widths;
      if (kind === 'tree') {
        sheetRows = flattenTree(rows);
        widths = [6, 10, 14, 14, 40];
      } else {
        // 머리 검색창으로 거른 행만(안 걸렀으면 전체)
        const shown = gridRef.current?.getTable()?.getData('active') ?? rows;
        sheetRows = shown.map((r, i) => ({ No: i + 1, 주소: r.addr, 코멘트: r.comment }));
        widths = [6, 14, 40];
      }
      if (!sheetRows.length) {
        toast.info('내려받을 태그가 없습니다.');
        return;
      }
      const ws = XLSX.utils.json_to_sheet(sheetRows);
      ws['!cols'] = widths.map((wch) => ({ wch }));
      const wb = XLSX.utils.book_new();
      const kindLabel = kind === 'tree' ? '트리' : '리스트';
      XLSX.utils.book_append_sheet(wb, ws, kindLabel);
      const safe = device.replace(/[\\/:*?"<>|]/g, '_');
      XLSX.writeFile(wb, `${safe}_태그요약_${kindLabel}_${DEPTH_LABEL[depth] ?? depth}.xlsx`);
    } catch (e) {
      toast.error(`엑셀 만들기 실패: ${e.message ?? e}`);
    } finally {
      setExporting(false);
    }
  };

  const changeKind = (k) => { setKind(k); writePref('bot_plc_tags_kind', k); };
  const changeDepth = (d) => { setDepth(d); writePref('bot_plc_tags_depth', d); };

  return (
    <div className="pl-tags">
      <div className="pl-tags-bar">
        <div className="pl-seg pl-seg-sm" role="tablist" aria-label="태그 요약 방식">
          <button type="button" className={kind === 'list' ? 'is-active' : ''} onClick={() => changeKind('list')}>리스트</button>
          <button type="button" className={kind === 'tree' ? 'is-active' : ''} onClick={() => changeKind('tree')}>트리</button>
        </div>
        <label className="pl-tags-depth">
          하위 단계
          <select value={depth} onChange={(e) => changeDepth(Number(e.target.value))}>
            {DEPTHS.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
          </select>
        </label>
        <button type="button" className="pl-tool-btn" onClick={() => setApiOpen(true)} disabled={loading || !addresses.length}
                title="이 태그들의 현재값을 C# PLC API로 읽는 요청을 만들어 복사하거나 바로 보내 봅니다">
          <IconApi size={13} />API 요청 URL 미리보기
        </button>
        {error && <span className="pl-error">{error}</span>}
        <span className="pl-tags-count">태그 {count}개</span>
        <button type="button" className="pl-tool-btn" onClick={exportExcel} disabled={exporting || loading || !rows.length}
                title="보고 있는 리스트/트리를 엑셀(.xlsx)로 받습니다">
          <IconDownload size={13} />{exporting ? '만드는 중…' : '엑셀 다운로드'}
        </button>
      </div>
      <div className="pl-tags-grid">
        <DataGrid
          ref={gridRef}
          key={kind}
          columns={kind === 'tree' ? TREE_COLUMNS : LIST_COLUMNS}
          options={kind === 'tree' ? TREE_OPTIONS : undefined}
          data={rows}
          loading={loading}
          placeholder="조건에 들어 있는 태그가 없습니다"
          onRowDblClick={editComment ? (r) => editComment(r.addr, r.comment) : undefined}
        />
      </div>
      <TagApiPreview open={apiOpen} onClose={() => setApiOpen(false)} plcKey={plcId}
                     defaultPlcId={plcCode} addresses={addresses} />
    </div>
  );
}
