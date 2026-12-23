import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  IconArrowRight, IconCalendarTime, IconCopy, IconCornerDownRight, IconDeviceFloppy, IconEye, IconPlayerPlay,
  IconPlus, IconSparkles, IconX,
} from '@tabler/icons-react';
import admSysApi from '../../api/bot/admSysApi';
import { getErrorMessage } from '../../api/bot/botApi';
import Modal, { FormField } from '../../components/common/Modal';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import { useFacilities } from '../../components/bot/FacilitySelect';
import DatalistInput from '../../components/bot/sysMapping/DatalistInput';
import PreviewPanel from '../../components/bot/sysMapping/PreviewPanel';
import './SysMappingPage.css';

/**
 * MES → 챗봇 데이터 연동 (2026-11-29 개편)
 *
 *   왼쪽 위 : 설비 — "공통(설비 무관)"은 기준정보(bot_mst_*)처럼 설비를 가리지 않는 테이블용
 *   왼쪽    : 챗봇 테이블 목록 — 고른 설비 기준으로 연동됨/미연동, 다른 설비 등록 수
 *   오른쪽 위: 기준 DB · 기준 테이블 — 테이블×설비마다 한 번만 고른다(지금까지 모든 매핑이 기준 DB 하나를 썼다)  (2026-12-21 화면 문구 "원천" → "기준", 사용자 요청)
 *   오른쪽  : 챗봇 컬럼 ← 기준 컬럼. 기준 테이블이 여러 개인 경우(알람 등)만 줄별로 테이블을 바꾼다. 1:N 은 [+]
 *
 * 저장: 바뀐 줄만 — 이미 저장된 줄이 바뀌면 지우고 다시 넣는다(매핑 표에 수정 API가 없다).
 * 매핑을 처음 저장하면 서버가 동기화 설정(sync_config)을 기본값(수동)으로 만든다 → 주기는 동기화 스케줄 화면에서.
 */

const COMMON = '';   // 공통(설비 무관)
const COPY_COMMON = '__COMMON__';
// 동기화가 알아서 채우는 컬럼 — 매핑하지 않아도 된다(id: 자동 증가, fac_code: 위에서 고른 설비로 저장)
const AUTO_COLS = { id: '자동 (PK)', fac_code: '자동 (설비)' };
// 매핑 표에서 숨기는 챗봇 컬럼 (연결해 둔 매핑이 있으면 그때만 보임)
const HIDDEN_BOT_COLS = new Set(['id', 'fac_code']);
let uidSeq = 1;
const nextUid = () => uidSeq++;

const norm = (s) => String(s ?? '').toLowerCase().replace(/[^a-z0-9가-힣]/g, '');
const tableText = (t) => t.tableName + (t.tableComment ? ` (${t.tableComment})` : '');
const columnText = (c) => c.columnName + (c.columnComment ? ` (${c.columnComment})` : '');
const sameFac = (a, b) => String(a ?? '') === String(b ?? '');

/** 기준 컬럼 자동 추천 — 이름이 같음 > 코멘트가 같음 > 이름·코멘트에 서로 포함 */
function recommend(botColumn, botComment, cols) {
  const bn = norm(botColumn);
  const bc = norm(botComment);
  return cols.find((c) => norm(c.columnName) === bn)
    ?? (bc ? cols.find((c) => c.columnComment && norm(c.columnComment) === bc) : null)
    ?? (bc.length >= 2 ? cols.find((c) => c.columnComment && (norm(c.columnComment).includes(bc) || bc.includes(norm(c.columnComment)))) : null)
    ?? (bn.length >= 4 ? cols.find((c) => norm(c.columnName).includes(bn) || bn.includes(norm(c.columnName))) : null)
    ?? null;
}

export default function SysMappingPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const navigate = useNavigate();
  const facilities = useFacilities();
  const facName = useMemo(() => {
    const m = Object.fromEntries(facilities.map((f) => [String(f.fac_code), f.fac_name]));
    return (code) => (!code ? '공통' : (m[String(code)] ?? code));
  }, [facilities]);

  // ===== 기준 목록 =====
  const [botTables, setBotTables] = useState([]);
  const [sources, setSources] = useState([]);
  // 설비 ↔ 기준 DB 연결(시스템 설정 › 설비 매핑, bot_adm_mapping_fac) — 기준 DB 목록을 고른 설비에 맞게 거른다(2026-12-22 사용자 요청)
  const [facMaps, setFacMaps] = useState([]);
  const facMapsRef = useRef([]);
  const [allMaps, setAllMaps] = useState([]);
  const [tablesBySrc, setTablesBySrc] = useState({});
  const [columnsByKey, setColumnsByKey] = useState({});
  const tablesReq = useRef({});
  const columnsReq = useRef({});

  const ensureTables = useCallback((srcDb) => {
    if (!srcDb) return Promise.resolve([]);
    if (!tablesReq.current[srcDb]) {
      tablesReq.current[srcDb] = admSysApi.tables('mes', srcDb)
        .then((d) => d ?? [], () => [])
        .then((list) => { setTablesBySrc((m) => ({ ...m, [srcDb]: list })); return list; });
    }
    return tablesReq.current[srcDb];
  }, []);

  const ensureColumns = useCallback((srcDb, tableName) => {
    if (!srcDb || !tableName) return Promise.resolve([]);
    const key = `${srcDb}::${tableName}`;
    if (!columnsReq.current[key]) {
      columnsReq.current[key] = admSysApi.columns('mes', tableName, srcDb)
        .then((list) => { setColumnsByKey((m) => ({ ...m, [key]: list ?? [] })); return list ?? []; })
        .catch(() => { delete columnsReq.current[key]; return []; });
    }
    return columnsReq.current[key];
  }, []);

  const loadAllMaps = useCallback(async () => {
    try {
      setAllMaps((await admSysApi.mappingList({ tgtTable: '', facCode: '' })) ?? []);
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  }, [toast]);

  useEffect(() => {
    admSysApi.tables('bot').then((d) => setBotTables(d ?? []), (e) => toast.error(getErrorMessage(e)));
    // 기준으로 쓸 수 있는 출처 — DB 출처만(수집기·PLC API 제외)
    admSysApi.sources().then((list) => setSources((list ?? []).filter((s) => !['BIGDATA_API', 'PLC_API'].includes(s.sourceKind))),
      (e) => toast.error(getErrorMessage(e)));
    admSysApi.facMapList('').then((list) => { facMapsRef.current = list ?? []; setFacMaps(list ?? []); }, () => {});
    loadAllMaps();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ===== 설비(맨 위) · 테이블(왼쪽) =====
  const [facCode, setFacCode] = useState(COMMON);
  const [tableSearch, setTableSearch] = useState('');
  const [showAll, setShowAll] = useState(false);   // 기본은 데이터 테이블(bot_mst_* · bot_prc_*)과 이미 연동된 테이블만
  const [selTable, setSelTable] = useState('');

  /** 테이블별 상태 — { mine: 이 설비 매핑 수, facs: 매핑이 있는 설비 집합, common: 공통 매핑 수 } */
  const tableStatus = useMemo(() => {
    const st = {};
    allMaps.forEach((m) => {
      const s = (st[m.tgtTable] ||= { mine: 0, facs: new Set(), common: 0 });
      if (!m.facCode) s.common += 1; else s.facs.add(String(m.facCode));
      if (sameFac(m.facCode, facCode)) s.mine += 1;
    });
    return st;
  }, [allMaps, facCode]);

  const visibleTables = useMemo(() => {
    const q = tableSearch.trim().toLowerCase();
    const isData = (n) => /^bot_(mst|prc)_/.test(n) && !/_comment$/.test(n);
    const list = botTables.filter((t) => (showAll || isData(t.tableName) || tableStatus[t.tableName])
      && (!q || t.tableName.toLowerCase().includes(q) || String(t.tableComment ?? '').toLowerCase().includes(q)));
    // 이 설비에 연동된 것 → 다른 설비에 연동된 것 → 나머지
    const rank = (t) => (tableStatus[t.tableName]?.mine ? 0 : tableStatus[t.tableName] ? 1 : 2);
    return [...list].sort((a, b) => rank(a) - rank(b) || a.tableName.localeCompare(b.tableName));
  }, [botTables, tableSearch, tableStatus, showAll]);

  // ===== 오른쪽: 기준 + 매핑 줄 =====
  const [src, setSrc] = useState('');
  const [srcTable, setSrcTable] = useState('');
  const [rows, setRows] = useState([]);
  const [loadingRows, setLoadingRows] = useState(false);
  const [saving, setSaving] = useState(false);
  const [syncing, setSyncing] = useState(false);

  const dirtyCount = rows.filter((r) => r.dirty).length;

  const loadRows = useCallback(async (table, fac, maps) => {
    if (!table) { setRows([]); return; }
    setLoadingRows(true);
    try {
      const botColumns = (await admSysApi.columns('bot', table).catch(() => [])) ?? [];
      const saved = maps.filter((m) => m.tgtTable === table && sameFac(m.facCode, fac));
      // 기준 DB·테이블 기본값 = 저장된 매핑에서 가장 많이 쓴 것
      const most = (key) => {
        const cnt = {};
        saved.forEach((m) => { if (m[key]) cnt[m[key]] = (cnt[m[key]] || 0) + 1; });
        return Object.entries(cnt).sort((a, b) => b[1] - a[1])[0]?.[0] ?? '';
      };
      let s = most('srcDb');
      const t = most('srcTable');
      if (!s && fac) {
        const linked = [...new Set(facMapsRef.current.filter((m) => sameFac(m.facCode, fac)).map((m) => m.srcDb))];
        if (linked.length === 1) s = linked[0];
      }
      setSrc(s);
      setSrcTable(t);
      if (s) ensureTables(s);
      const byCol = {};
      saved.forEach((m) => { (byCol[m.tgtColumn] ||= []).push(m); });
      const next = [];
      botColumns.forEach((col) => {
        const list = byCol[col.columnName] || [];
        // 챗봇이 자동으로 매기는 번호(id)는 연결할 일이 없어 숨긴다 — 보이면 헷갈림(2026-12-22 사용자 요청).
        // 설비코드(fac_code)도 숨긴다 — 동기화가 위에서 고른 설비로 알아서 채우는 챗봇 자체 구분값이라(2026-12-22 사용자 요청).
        // 혹시 예전에 이 컬럼으로 연결해 둔 매핑이 있으면 지워지지 않게 그때만 보여 준다.
        if (HIDDEN_BOT_COLS.has(String(col.columnName).toLowerCase()) && !list.length) return;
        const base = { botColumn: col.columnName, botComment: col.columnComment || '', dirty: false };
        if (list.length) {
          list.forEach((m) => {
            // 기본 기준 테이블과 같으면 비워 둔다(= 기본 테이블을 따름)
            next.push({ ...base, rowUid: nextUid(), dbId: m.id, mesTable: m.srcTable === t ? '' : m.srcTable, mesColumn: m.srcColumn });
            ensureColumns(m.srcDb, m.srcTable);
          });
        } else {
          next.push({ ...base, rowUid: nextUid(), dbId: null, mesTable: '', mesColumn: '' });
        }
      });
      setRows(next);
    } finally {
      setLoadingRows(false);
    }
  }, [ensureColumns, ensureTables]);

  const selectTable = async (table) => {
    if (dirtyCount && !(await confirm(`저장하지 않은 변경 ${dirtyCount}건이 있습니다. 버리고 이동할까요?`))) return;
    setSelTable(table);
    loadRows(table, facCode, allMaps);
  };

  const changeFacility = async (fac) => {
    if (dirtyCount && !(await confirm(`저장하지 않은 변경 ${dirtyCount}건이 있습니다. 버리고 설비를 바꿀까요?`))) return;
    setFacCode(fac);
    if (selTable) loadRows(selTable, fac, allMaps);
  };

  /** 고른 설비의 기준 DB — 설비 매핑에 연결된 것 + 이 설비 매핑에 이미 쓰인 것. 공통이면 전체.
      연결된 것이 하나도 없으면 전체를 보여 주고 안내한다. 지금 고른 기준 DB 는 늘 남긴다. */
  const srcView = useMemo(() => {
    if (!facCode) return { list: sources, all: true, linked: false };
    const ok = new Set(facMaps.filter((m) => sameFac(m.facCode, facCode)).map((m) => m.srcDb));
    allMaps.forEach((m) => { if (sameFac(m.facCode, facCode) && m.srcDb) ok.add(m.srcDb); });
    if (!ok.size) return { list: sources, all: true, linked: false };
    if (src) ok.add(src);
    return { list: sources.filter((x) => ok.has(x.srcDb)), all: false, linked: true };
  }, [sources, facMaps, allMaps, facCode, src]);

  const changeSrc = async (next) => {
    const mapped = rows.filter((r) => r.mesColumn).length;
    if (mapped && !(await confirm(`기준 DB를 바꾸면 매핑된 ${mapped}개 컬럼을 새 기준 DB로 다시 저장합니다. 계속할까요?`))) return;
    setSrc(next);
    setSrcTable('');
    ensureTables(next);
    if (mapped) setRows((list) => list.map((r) => (r.mesColumn ? { ...r, dirty: true } : r)));
  };

  const changeSrcTable = (t) => {
    const prev = srcTable;
    setSrcTable(t);
    if (src && t) ensureColumns(src, t);
    // 이미 매핑된 줄은 예전 기본 테이블을 그대로 붙잡아 둔다(기본 테이블을 바꿔도 매핑이 바뀌지 않게)
    setRows((list) => list.map((r) => {
      if (r.mesColumn && !r.mesTable && prev) return { ...r, mesTable: prev === t ? '' : prev };
      if (r.mesColumn && r.mesTable === t) return { ...r, mesTable: '' };
      return r;
    }));
  };

  const patchRow = (rowUid, patch) => setRows((list) => list.map((r) => (r.rowUid === rowUid ? { ...r, ...patch, dirty: true } : r)));

  const addRow = (botColumn) => setRows((list) => {
    let at = list.length;
    list.forEach((r, i) => { if (r.botColumn === botColumn) at = i + 1; });
    const sample = list.find((r) => r.botColumn === botColumn);
    const next = list.slice();
    next.splice(at, 0, { rowUid: nextUid(), dbId: null, botColumn, botComment: sample?.botComment ?? '', mesTable: '', mesColumn: '', dirty: true });
    return next;
  });

  const removeRow = (r) => setRows((list) => {
    // 저장된 줄은 비워서 표시해 두고 [저장] 때 지운다, 새 줄은 바로 뺀다
    if (r.dbId) return list.map((x) => (x.rowUid === r.rowUid ? { ...x, mesTable: '', mesColumn: '', dirty: true } : x));
    const next = list.filter((x) => x.rowUid !== r.rowUid);
    if (!next.some((x) => x.botColumn === r.botColumn)) {
      const at = list.findIndex((x) => x.rowUid === r.rowUid);
      next.splice(at, 0, { rowUid: nextUid(), dbId: null, botColumn: r.botColumn, botComment: r.botComment, mesTable: '', mesColumn: '', dirty: false });
    }
    return next;
  });

  const rowTable = (r) => r.mesTable || srcTable;

  const autoRecommend = async () => {
    if (!src || !srcTable) { toast.info('기준 DB와 기준 테이블을 먼저 고르세요.'); return; }
    const cols = await ensureColumns(src, srcTable);
    if (!cols.length) { toast.error('기준 테이블의 컬럼을 읽지 못했습니다.'); return; }
    let filled = 0;
    setRows((list) => list.map((r) => {
      if (r.mesColumn || AUTO_COLS[r.botColumn]) return r;
      const hit = recommend(r.botColumn, r.botComment, cols);
      if (!hit) return r;
      filled += 1;
      return { ...r, mesTable: '', mesColumn: hit.columnName, dirty: true, suggested: true };
    }));
    setTimeout(() => toast[filled ? 'success' : 'info'](filled
      ? `${filled}개 컬럼을 추천했습니다(노란 줄). 확인 후 저장하세요.`
      : '이름·코멘트가 맞는 기준 컬럼을 찾지 못했습니다.'), 0);
  };

  const save = async () => {
    if (!selTable) return;
    const dirty = rows.filter((r) => r.dirty);
    if (!dirty.length) { toast.info('바뀐 내용이 없습니다.'); return; }
    const inserts = dirty.filter((r) => r.mesColumn && rowTable(r));
    if (inserts.length && !src) { toast.error('기준 DB를 고르세요.'); return; }
    setSaving(true);
    try {
      for (const r of dirty.filter((x) => x.dbId)) {
        // eslint-disable-next-line no-await-in-loop
        await admSysApi.deleteMapping(r.dbId);
      }
      if (inserts.length) {
        await admSysApi.saveMapping(inserts.map((r) => ({
          id: null, mapGroupNm: `${selTable} 매핑`, facCode: facCode || null, srcDb: src,
          srcTable: rowTable(r), srcColumn: r.mesColumn, tgtTable: selTable, tgtColumn: r.botColumn, useYn: 'Y',
        })));
      }
      toast.success(`저장했습니다 (반영 ${inserts.length}건, 해제 ${dirty.filter((r) => r.dbId && !r.mesColumn).length}건).`);
      const maps = (await admSysApi.mappingList({ tgtTable: '', facCode: '' })) ?? [];
      setAllMaps(maps);
      loadRows(selTable, facCode, maps);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const syncNow = async () => {
    if (!selTable || !src) return;
    if (dirtyCount) { toast.info('먼저 저장하세요.'); return; }
    if (!(await confirm(`${selTable} · ${facName(facCode)} 를 지금 동기화할까요?`))) return;
    setSyncing(true);
    try {
      toast.success(await admSysApi.executeSync({ tgtTable: selTable, facCode: facCode || '', srcDb: src }));
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSyncing(false);
    }
  };

  // ===== 다른 설비에서 복사 =====
  const [copy, setCopy] = useState({ open: false, from: '' });
  const copyCandidates = useMemo(() => {
    const s = new Set();
    allMaps.forEach((m) => { if (m.tgtTable === selTable && !sameFac(m.facCode, facCode)) s.add(String(m.facCode ?? '')); });
    return [...s];
  }, [allMaps, selTable, facCode]);

  const confirmCopy = () => {
    const fromFac = copy.from === COPY_COMMON ? '' : copy.from;
    const from = allMaps.filter((m) => m.tgtTable === selTable && sameFac(m.facCode, fromFac));
    if (!from.length) { toast.error('그 설비엔 저장된 매핑이 없습니다.'); return; }
    const byCol = {};
    from.forEach((m) => { (byCol[m.tgtColumn] ||= []).push(m); });
    let filled = 0;
    const next = [];
    rows.forEach((r) => {
      const list = byCol[r.botColumn];
      if (r.mesColumn || !list?.length) { next.push(r); return; }
      list.forEach((m, j) => {
        next.push({ ...r, rowUid: j === 0 ? r.rowUid : nextUid(), dbId: j === 0 ? r.dbId : null,
          mesTable: m.srcTable, mesColumn: m.srcColumn, dirty: true });
        ensureColumns(m.srcDb, m.srcTable);
        filled += 1;
      });
    });
    if (!src && from[0]?.srcDb) { setSrc(from[0].srcDb); ensureTables(from[0].srcDb); }
    if (!srcTable && from[0]?.srcTable) setSrcTable(from[0].srcTable);
    setCopy({ open: false, from: '' });
    if (!filled) { toast.info('복사할 빈 컬럼이 없습니다.'); return; }
    setRows(next);
    toast.success(`${filled}개 컬럼을 복사했습니다. 확인 후 저장하세요.`);
  };

  // ===== 미리보기 =====
  const [preview, setPreview] = useState({ open: false, initial: null });

  // ===== 화면 =====
  const srcTables = tablesBySrc[src] ?? [];
  const mappedCols = new Set(rows.filter((r) => r.mesColumn).map((r) => r.botColumn));
  const botColCount = new Set(rows.map((r) => r.botColumn)).size;
  const selComment = botTables.find((t) => t.tableName === selTable)?.tableComment;
  const seen = new Set();
  const facHint = facCode ? '이 설비의 데이터로 걸러서 가져옵니다 (설비 매핑 기준).' : '설비를 가리지 않는 테이블(거래처·제품·사용자 등)용입니다.';

  return (
    <Page>
      <PageHeader
        desc="챗봇 테이블마다 어느 MES(기준 DB)의 어느 테이블·컬럼에서 데이터를 가져올지 정합니다. 주기는 동기화 스케줄 화면에서."
        actions={(
          <button type="button" className="ui-btn" onClick={() => navigate('/bot/adm/sys/syncSchedule')}>
            <IconCalendarTime size={15} />동기화 스케줄
          </button>
        )}
      />

      <div className="ui-split">
        {/* ── 왼쪽: 설비 · 챗봇 테이블 ── */}
        <div className="ui-side smap-side">
          <div className="ui-side-h">챗봇 테이블<span className="ui-row-meta">{visibleTables.length}</span></div>
          <div className="ui-side-top">
            <div className="ui-side-line">
              <select value={facCode} onChange={(e) => changeFacility(e.target.value)} title={facHint}>
                <option value={COMMON}>공통 (설비 무관 — 기준정보 등)</option>
                {facilities.map((f) => <option key={f.fac_code} value={f.fac_code}>{f.fac_name} ({f.fac_code})</option>)}
              </select>
            </div>
            <div className="ui-side-line">
              <input type="search" value={tableSearch} placeholder="테이블 이름·설명 검색" onChange={(e) => setTableSearch(e.target.value)} />
              <label className="smap-side-check" title="관리용 테이블(bot_adm_* 등)까지 보기">
                <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />전체
              </label>
            </div>
          </div>
          <div className="ui-side-scroll">
            {!visibleTables.length && <div className="ui-side-empty">{botTables.length ? '맞는 테이블이 없습니다.' : '불러오는 중…'}</div>}
            {visibleTables.length > 0 && (
            <table className="ui-side-table">
              <colgroup><col style={{ width: 150 }} /><col /><col style={{ width: 62 }} /></colgroup>
              <thead><tr><th>테이블</th><th>설명</th><th className="is-c">연동</th></tr></thead>
              <tbody>
            {visibleTables.map((t) => {
              const s = tableStatus[t.tableName];
              const others = s ? [...s.facs].filter((f) => !sameFac(f, facCode)).length : 0;
              const tip = [
                `${t.tableName}${t.tableComment ? ` (${t.tableComment})` : ''}`,
                s?.mine ? `${facName(facCode)}: 연동 ${s.mine}개 컬럼` : `${facName(facCode)}: 미연동`,
                facCode && s?.common > 0 ? '공통 연동 있음' : '',
                others > 0 ? `다른 설비 ${others}개` : '',
              ].filter(Boolean).join('\n');
              return (
                <tr key={t.tableName} title={tip}
                    className={selTable === t.tableName ? 'is-sel' : ''}
                    onClick={() => selectTable(t.tableName)}>
                  <td className="is-mono">{t.tableName}</td>
                  <td className="is-sub">{t.tableComment || ''}</td>
                  <td className="is-c">{s?.mine ? `${s.mine}개` : '미연동'}</td>
                </tr>
              );
            })}
              </tbody>
            </table>
            )}
          </div>
          <div className="ui-side-foot">{facHint}</div>
        </div>

        {/* ── 오른쪽: 기준 + 매핑 ── */}
        <div className="ui-main card">
          <div className="ui-main-h">
            <span className="smap-main-title">
              {selTable ? `${selTable}${selComment ? ` (${selComment})` : ''} · ${facName(facCode)}` : '매핑 설정'}
            </span>
            {selTable && (
              <div className="ui-main-h-right">
                <span className="smap-head-meta">
                  매핑 {mappedCols.size}/{botColCount} 컬럼 · {dirtyCount ? `변경 ${dirtyCount}건` : '변경 없음'}
                </span>
                <button type="button" className="ui-btn ui-btn-sm" onClick={() => navigate(`/bot/adm/sys/syncSchedule?table=${encodeURIComponent(selTable)}`)}>
                  <IconCalendarTime size={14} />스케줄 설정
                </button>
                <button type="button" className="ui-btn ui-btn-sm smap-btn-warning" onClick={syncNow} disabled={syncing || !src || !mappedCols.size}>
                  <IconPlayerPlay size={14} />{syncing ? '동기화 중…' : '지금 동기화'}
                </button>
                <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" onClick={save} disabled={saving || !dirtyCount}>
                  <IconDeviceFloppy size={14} />{saving ? '저장 중…' : '저장'}
                </button>
              </div>
            )}
          </div>
          {!selTable ? (
            <div className="ui-main-empty">왼쪽에서 챗봇 테이블을 고르세요.</div>
          ) : (
            <div className="smap-detail">
              <div className="smap-source-bar">
                <label>기준 DB</label>
                <select value={src} onChange={(e) => changeSrc(e.target.value)}>
                  <option value="">-- 선택 --</option>
                  {srcView.list.map((s) => <option key={s.srcDb} value={s.srcDb}>{s.srcLabel} ({s.srcDb})</option>)}
                </select>
                {facCode && !srcView.linked && (
                  <span className="smap-src-note" title="시스템관리 › 시스템 설정 › 설비 매핑에서 이 설비와 기준 DB를 연결하면 그 DB만 보입니다.">
                    연결된 기준 DB 없음 — 전체 표시
                  </span>
                )}
                <label>기준 테이블</label>
                <DatalistInput
                  className="smap-source-input"
                  options={srcTables.map((t) => ({ value: t.tableName, text: tableText(t) }))}
                  value={srcTable}
                  placeholder={src ? (tablesBySrc[src] ? '입력해서 검색...' : '불러오는 중...') : '기준 DB 먼저'}
                  onSelect={changeSrcTable}
                />
                <div className="smap-source-actions">
                  <button type="button" className="ui-btn ui-btn-sm" disabled={!src}
                          onClick={() => setPreview({ open: true, initial: { srcDb: src, tableName: srcTable } })}>
                    <IconEye size={14} />미리보기
                  </button>
                  <button type="button" className="ui-btn ui-btn-sm" disabled={!src || !srcTable} onClick={autoRecommend}
                          title="이름·코멘트가 맞는 기준 컬럼을 빈 칸에 채웁니다">
                    <IconSparkles size={14} />자동 추천
                  </button>
                  <button type="button" className="ui-btn ui-btn-sm" disabled={!copyCandidates.length}
                          onClick={() => setCopy({ open: true, from: '' })}>
                    <IconCopy size={14} />다른 설비에서 복사
                  </button>
                </div>
              </div>

              <div className="smap-grid-wrap">
                <table className="smap-table">
                  <colgroup>
                    <col style={{ width: 210 }} /><col style={{ width: 28 }} /><col style={{ width: 220 }} /><col /><col style={{ width: 76 }} />
                  </colgroup>
                  <thead>
                    <tr><th>챗봇 컬럼</th><th /><th>기준 테이블</th><th>기준 컬럼</th><th>관리</th></tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => {
                      const first = !seen.has(r.botColumn);
                      seen.add(r.botColumn);
                      const t = rowTable(r);
                      const cols = columnsByKey[`${src}::${t}`];
                      const cls = [r.dirty ? 'is-new' : '', r.suggested && r.dirty ? 'is-suggested' : ''].join(' ').trim();
                      return (
                        <tr key={r.rowUid} className={cls || undefined}>
                          <td>
                            {first && (
                              <>
                                <div className="smap-bot-col">{r.botColumn}</div>
                                <div className="smap-bot-comment">{r.botComment}</div>
                                {mappedCols.has(r.botColumn)
                                  ? <span className="smap-col-badge is-mapped">매핑됨</span>
                                  : AUTO_COLS[r.botColumn]
                                    ? <span className="smap-col-badge is-auto" title="동기화가 알아서 채웁니다">{AUTO_COLS[r.botColumn]}</span>
                                    : <span className="smap-col-badge is-unmapped">미매핑</span>}
                              </>
                            )}
                          </td>
                          <td className="is-center">
                            {first ? <IconArrowRight size={16} className="smap-arrow" /> : <IconCornerDownRight size={16} className="smap-arrow is-sub" />}
                          </td>
                          <td>
                            {src ? (
                              <select className="smap-cell-input" value={r.mesTable || ''}
                                      onChange={(e) => { patchRow(r.rowUid, { mesTable: e.target.value, mesColumn: '' }); ensureColumns(src, e.target.value || srcTable); }}>
                                <option value="">{srcTable ? `기본 (${srcTable})` : '-- 기준 테이블 --'}</option>
                                {srcTables.filter((x) => x.tableName !== srcTable).map((x) => (
                                  <option key={x.tableName} value={x.tableName}>{x.tableName}</option>
                                ))}
                              </select>
                            ) : <input className="smap-cell-input" disabled placeholder="기준 DB 먼저" />}
                          </td>
                          <td>
                            {src && t ? (
                              <DatalistInput
                                className="smap-cell-input"
                                options={(cols ?? []).map((c) => ({ value: c.columnName, text: columnText(c) }))}
                                value={r.mesColumn}
                                placeholder={cols ? '입력해서 검색...' : '불러오는 중...'}
                                onSelect={(v) => patchRow(r.rowUid, { mesColumn: v, suggested: false })}
                              />
                            ) : <input className="smap-cell-input" disabled placeholder="기준 테이블 먼저" />}
                          </td>
                          <td className="is-center">
                            <div className="smap-row-actions">
                              <button type="button" className="ui-btn ui-btn-sm ui-btn-outline-red smap-icon-btn" title="이 매핑 해제" onClick={() => removeRow(r)}>
                                <IconX size={13} />
                              </button>
                              {first && (
                                <button type="button" className="ui-btn ui-btn-sm smap-icon-btn" title="같은 챗봇 컬럼에 기준 컬럼 추가(1:N)" onClick={() => addRow(r.botColumn)}>
                                  <IconPlus size={13} />
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                {loadingRows && <div className="ui-grid-loading"><span className="ui-spinner" />불러오는 중…</div>}
              </div>
              <div className="smap-legend">노란 줄 = 자동 추천, 초록 줄 = 바뀐 줄 · 저장은 바뀐 줄만 반영합니다.</div>
            </div>
          )}
        </div>
      </div>

      <PreviewPanel
        open={preview.open}
        initial={preview.initial}
        onClose={() => setPreview({ open: false, initial: null })}
        sources={sources}
        tablesBySrc={tablesBySrc}
        ensureTables={ensureTables}
      />

      <Modal
        open={copy.open}
        title="다른 설비에서 매핑 복사"
        width={440}
        onClose={() => setCopy({ open: false, from: '' })}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setCopy({ open: false, from: '' })}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={confirmCopy} disabled={copy.from === ''}>복사</button>
          </>
        )}
      >
        <FormField label="복사해올 설비" hint="비어 있는 컬럼만 채웁니다. 이미 매핑된 컬럼은 덮어쓰지 않습니다.">
          <select value={copy.from} onChange={(e) => setCopy((c) => ({ ...c, from: e.target.value }))}>
            <option value="">-- 선택 --</option>
            {copyCandidates.map((c) => <option key={c || COPY_COMMON} value={c || COPY_COMMON}>{facName(c)}</option>)}
          </select>
        </FormField>
      </Modal>
    </Page>
  );
}
