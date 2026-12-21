import { useCallback, useEffect, useMemo, useState } from 'react';
import { IconCopy, IconDeviceFloppy, IconEye, IconSearch, IconSparkles } from '@tabler/icons-react';
import sysSchemaColumnCommentApi from '../../api/bot/sysSchemaColumnCommentApi';
import sysSchemaApi from '../../api/bot/sysSchemaApi';
import admSysApi from '../../api/bot/admSysApi';
import { getErrorMessage } from '../../api/bot/botApi';
import Modal, { FormField } from '../../components/common/Modal';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import SchemaPreviewPanel from '../../components/bot/sys_schema/SchemaPreviewPanel';
import './SysMappingPage.css';
import './SysSchemaColumnCommentPage.css';

/**
 * 챗봇 테이블관리상세 (옛 이름: 테이블 컬럼 라벨관리 → 설비별 값 이름·단위) — 2026-11-29 개편
 *
 * 이력 테이블의 값 칸(temp_val_001 …)은 설비마다 뜻이 다르다(2420M011 의 temp_val_003 = "침탄1존 현재값").
 * 여기서 설비별로 이름·단위·배율·순서·사용을 정하면 챗봇이 답변·차트에 그 이름을 쓴다. 저장 위치는 *_comment 테이블.
 *
 *   왼쪽 : 설비 목록(+/-) — 펼치면 그 아래 데이터 종류(온도 이력 / 작업 이력 / 패턴 …), 값 칸이 있는 종류만 보인다
 *          (2026-12-02 보전이력 관리와 같은 좌/우 배치로 바꿈. 예전엔 맨 위 설비 선택 + 종류 버튼)
 *   표    : 그 종류의 값 칸 전부를 한 줄씩 — 칸에서 바로 고치고 [저장] 한 번 (예전: 항목마다 창을 열어 하나씩)
 *   도움  : [MES 정보로 채우기] 연동 매핑의 기준 컬럼 설명(없으면 컬럼명)을 빈 이름에 넣는다
 *           [다른 설비에서 복사] 그 설비의 이름·단위를 빈 칸에 넣는다(저장 전 확인)
 */

const KINDS = [
  { table: 'bot_prc_temp_comment', source: 'bot_prc_temp', label: '온도 이력' },
  { table: 'bot_prc_work_comment', source: 'bot_prc_work', label: '작업 이력' },
  { table: 'bot_mst_pattern_comment', source: 'bot_mst_pattern', label: '패턴' },
  { table: 'bot_mst_facility_comment', source: 'bot_mst_facility', label: '설비' },
];
const VAL_RE = /_val_\d+$/i;
const UNIT_OPTIONS = ['℃', '%', 'RPM', 'Nm³/h', 'L/min', 'kg/hr', 'bar', 'kPa', 'A', 'V', 'mm', '분', '초'];

const toForm = (r) => ({
  id: r?.id ?? null,
  name: r?.colComment ?? '',
  unit: r?.colUnit ?? '',
  scale: r?.scaleFactor != null && Number(r.scaleFactor) !== 1 ? String(Number(r.scaleFactor)) : '',
  sort: r?.sortOrder != null ? String(r.sortOrder) : '',
  use: r?.useYn ?? 'Y',
});
const sameForm = (a, b) => ['name', 'unit', 'scale', 'sort', 'use'].every((k) => String(a[k] ?? '') === String(b[k] ?? ''));

export default function SysSchemaColumnCommentPage() {
  const toast = useToast();
  const confirm = useConfirm();

  const [facilities, setFacilities] = useState([]);
  const [facCode, setFacCode] = useState('');
  const [kinds, setKinds] = useState(null);         // 값 칸이 있는 종류 [{ ...KIND, slots: [{ name, comment }] }]
  const [kindTable, setKindTable] = useState('');
  const [rows, setRows] = useState([]);              // [{ col, slotComment, orig, edit, mes }]
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [onlyUsed, setOnlyUsed] = useState(true);
  const [copy, setCopy] = useState({ open: false, from: '' });
  const [previewOpen, setPreviewOpen] = useState(false);
  const [expanded, setExpanded] = useState({});      // { facCode: true } = 펼침
  const [facSearch, setFacSearch] = useState('');

  const kind = kinds?.find((k) => k.table === kindTable) ?? null;

  // 설비 · 종류(값 칸 목록) — 처음 한 번
  useEffect(() => {
    sysSchemaColumnCommentApi.facilities().then((d) => {
      const list = Array.isArray(d) ? d : [];
      setFacilities(list);
      if (list.length) {
        setFacCode((c) => c || list[0].facCode);
        setExpanded((x) => ({ [list[0].facCode]: true, ...x }));
      }
    }, (e) => toast.error(getErrorMessage(e)));
    Promise.all(KINDS.map(async (k) => {
      const cols = (await sysSchemaApi.columns(k.source).catch(() => [])) ?? [];
      const slots = cols.filter((c) => VAL_RE.test(c.COLUMN_NAME)).map((c) => ({ name: c.COLUMN_NAME, comment: c.COLUMN_COMMENT || '' }));
      return { ...k, slots };
    })).then((list) => {
      const usable = list.filter((k) => k.slots.length);
      setKinds(usable);
      if (usable.length) setKindTable((t) => t || usable[0].table);
    });
  }, [toast]);

  const load = useCallback(async () => {
    if (!facCode || !kind) return;
    setLoading(true);
    try {
      const [saved, maps] = await Promise.all([
        sysSchemaColumnCommentApi.list(kind.table, facCode).then((d) => d ?? []),
        admSysApi.mappingList({ tgtTable: kind.source, facCode }).then((d) => d ?? [], () => []),
      ]);
      // MES 기준 컬럼 설명 — 매핑이 걸린 (기준 DB, 테이블)마다 한 번씩
      const mesBy = {};
      maps.forEach((m) => { if (m.tgtColumn && !mesBy[m.tgtColumn]) mesBy[m.tgtColumn] = { srcDb: m.srcDb, srcTable: m.srcTable, srcColumn: m.srcColumn }; });
      const pairs = [...new Set(Object.values(mesBy).map((m) => `${m.srcDb}::${m.srcTable}`))];
      const comments = {};
      await Promise.all(pairs.map(async (p) => {
        const [db, tb] = p.split('::');
        const cols = (await admSysApi.columns('mes', tb, db).catch(() => [])) ?? [];
        cols.forEach((c) => { comments[`${p}::${c.columnName}`] = c.columnComment || ''; });
      }));
      const byCol = Object.fromEntries(saved.map((r) => [r.colName, r]));
      setRows(kind.slots.map((s) => {
        const orig = toForm(byCol[s.name]);
        const m = mesBy[s.name];
        return {
          col: s.name,
          slotComment: s.comment,
          orig,
          edit: { ...orig },
          mes: m ? { ...m, comment: comments[`${m.srcDb}::${m.srcTable}::${m.srcColumn}`] || '' } : null,
        };
      }));
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setLoading(false);
    }
  }, [facCode, kind, toast]);

  useEffect(() => { load(); }, [load]);

  const dirtyRows = rows.filter((r) => !sameForm(r.orig, r.edit));

  const switchTo = async (next) => {
    if (dirtyRows.length && !(await confirm(`저장하지 않은 변경 ${dirtyRows.length}건이 있습니다. 버리고 이동할까요?`))) return false;
    next();
    return true;
  };

  const patch = (col, p) => setRows((list) => list.map((r) => (r.col === col ? { ...r, edit: { ...r.edit, ...p } } : r)));

  const fillFromMes = () => {
    let n = 0;
    setRows((list) => list.map((r) => {
      if (r.edit.name || !r.mes) return r;
      n += 1;
      return { ...r, edit: { ...r.edit, name: r.mes.comment || r.mes.srcColumn } };
    }));
    setTimeout(() => toast[n ? 'success' : 'info'](n ? `${n}개 이름을 MES 정보로 채웠습니다. 확인 후 저장하세요.` : '채울 빈 이름(MES 연동된 칸)이 없습니다.'), 0);
  };

  const confirmCopy = async () => {
    if (!copy.from) return;
    try {
      const src = (await sysSchemaColumnCommentApi.list(kind.table, copy.from)) ?? [];
      const by = Object.fromEntries(src.map((r) => [r.colName, toForm(r)]));
      let n = 0;
      setRows((list) => list.map((r) => {
        const s = by[r.col];
        if (!s || r.edit.name) return r;
        n += 1;
        return { ...r, edit: { ...r.edit, name: s.name, unit: s.unit, scale: s.scale, sort: s.sort, use: s.use } };
      }));
      setCopy({ open: false, from: '' });
      setTimeout(() => toast[n ? 'success' : 'info'](n ? `${n}개를 복사했습니다(빈 칸만). 확인 후 저장하세요.` : '복사할 빈 칸이 없습니다.'), 0);
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  const save = async () => {
    if (!dirtyRows.length) return;
    const removes = dirtyRows.filter((r) => r.orig.id && !r.edit.name.trim());
    if (removes.length && !(await confirm(`이름을 지운 ${removes.length}개는 등록을 해제합니다. 계속할까요?`))) return;
    setSaving(true);
    let ok = 0;
    try {
      for (const r of dirtyRows) {
        const e = r.edit;
        const dto = {
          facCode,
          colName: r.col,
          colComment: e.name.trim(),
          colUnit: e.unit.trim(),
          scaleFactor: e.scale === '' || Number.isNaN(parseFloat(e.scale)) ? 1 : parseFloat(e.scale),
          sortOrder: e.sort === '' || Number.isNaN(parseInt(e.sort, 10)) ? null : parseInt(e.sort, 10),
          useYn: e.use,
        };
        /* eslint-disable no-await-in-loop */
        if (r.orig.id && !dto.colComment) await sysSchemaColumnCommentApi.remove(kind.table, r.orig.id);
        else if (r.orig.id) await sysSchemaColumnCommentApi.modify(kind.table, r.orig.id, dto);
        else if (dto.colComment) await sysSchemaColumnCommentApi.add(kind.table, dto);
        /* eslint-enable no-await-in-loop */
        ok += 1;
      }
      toast.success(`${ok}건 저장했습니다.`);
    } catch (e) {
      toast.error(`${ok}건 저장 후 실패: ${getErrorMessage(e)}`);
    } finally {
      setSaving(false);
      load();
    }
  };

  // 왼쪽: 설비 줄 — 누르면 고르고(다른 설비면 변경 확인), 이미 고른 설비면 펼침/접힘만
  const onFacClick = (f) => {
    const code = f.facCode;
    if (String(code) === String(facCode)) {
      setExpanded((x) => ({ ...x, [code]: !x[code] }));
      return;
    }
    switchTo(() => {
      setFacCode(code);
      setExpanded((x) => ({ ...x, [code]: true }));
    });
  };
  // 왼쪽: 종류 줄 — 설비+종류를 함께 고른다
  const onKindClick = (f, k) => {
    if (String(f.facCode) === String(facCode) && k.table === kindTable) return;
    switchTo(() => {
      setFacCode(f.facCode);
      setKindTable(k.table);
    });
  };

  const fq = facSearch.trim().toLowerCase();
  const shownFacs = fq
    ? facilities.filter((f) => String(f.facName ?? '').toLowerCase().includes(fq) || String(f.facCode).toLowerCase().includes(fq))
    : facilities;

  const renderFacList = () => {
    if (!facilities.length) return <div className="ui-side-empty">설비가 없습니다.</div>;
    if (!shownFacs.length) return <div className="ui-side-empty">찾는 설비가 없습니다.</div>;
    const out = [];
    shownFacs.forEach((f) => {
      const isCur = String(f.facCode) === String(facCode);
      const open = !!expanded[f.facCode];
      const hasKinds = (kinds ?? []).length > 0;
      out.push(
        <div
          key={`f-${f.facCode}`}
          role="button"
          tabIndex={0}
          className={`ui-row${isCur && !open ? ' is-sel' : ''}`}
          title={`${f.facName} (${f.facCode})`}
          onClick={() => onFacClick(f)}
          onKeyDown={(e) => { if (e.key === 'Enter') onFacClick(f); }}
        >
          <span className="ui-row-caret">{hasKinds ? (open ? '-' : '+') : ''}</span>
          <span className="ui-row-name">{f.facName}</span>
          <span className="ui-row-fill" />
          <span className="ui-row-sub ui-row-mono">{f.facCode}</span>
        </div>,
      );
      if (!open) return;
      (kinds ?? []).forEach((k) => {
        const sel = isCur && k.table === kindTable;
        out.push(
          <div
            key={`k-${f.facCode}-${k.table}`}
            role="button"
            tabIndex={0}
            className={`ui-row is-child${sel ? ' is-sel' : ''}`}
            title={`${f.facName} · ${k.label} (${k.source})`}
            onClick={() => onKindClick(f, k)}
            onKeyDown={(e) => { if (e.key === 'Enter') onKindClick(f, k); }}
          >
            <span className="ui-row-name">{k.label}</span>
            <span className="ui-row-fill" />
            <span className="ui-row-meta">{k.slots.length}칸</span>
          </div>,
        );
      });
    });
    return out;
  };

  const shown = onlyUsed ? rows.filter((r) => r.orig.id || r.edit.name || r.mes) : rows;
  const registered = rows.filter((r) => r.orig.id).length;
  const mesCount = rows.filter((r) => r.mes).length;
  const facName = facilities.find((f) => String(f.facCode) === String(facCode))?.facName ?? facCode;

  return (
    <Page>
      <PageHeader desc="설비마다 값 칸(temp_val_001 …)이 무엇인지 이름·단위·배율을 정합니다. 챗봇이 답변과 차트에 이 이름을 씁니다." />

      <div className="ui-split">
        <div className="ui-side">
          <div className="ui-side-h">
            설비
            {facilities.length > 0 && <span className="ui-row-meta">{facilities.length}</span>}
          </div>
          <div className="ui-side-top">
            <div className="ui-side-line">
              <IconSearch size={14} className="sscc-search-icon" />
              <input type="search" value={facSearch} placeholder="설비 이름·코드 검색" onChange={(e) => setFacSearch(e.target.value)} />
            </div>
          </div>
          <div className="ui-side-scroll">{renderFacList()}</div>
          <div className="ui-side-foot">
            {kinds && !kinds.length ? '값 칸(*_val_NNN)이 있는 테이블이 없습니다.' : '설비를 펼쳐 데이터 종류를 고르세요.'}
          </div>
        </div>

        <div className="ui-main card">
          <div className="ui-main-h">
            <span className="sscc-main-title" title={kind ? `${facName} · ${kind.label} 값 칸 (${kind.table})` : undefined}>
              {kind ? `${facName} · ${kind.label} 값 칸` : '값 칸'}
            </span>
            <div className="ui-main-h-right">
              {kind && (
                <>
                  <span className="sscc-stat">등록 {registered} · MES 연동 {mesCount} / 전체 {rows.length}칸</span>
                  <label className="sscc-check">
                    <input type="checkbox" checked={onlyUsed} onChange={(e) => setOnlyUsed(e.target.checked)} />
                    등록·연동된 칸만
                  </label>
                  <button type="button" className="ui-btn ui-btn-sm" onClick={fillFromMes} disabled={!mesCount}>
                    <IconSparkles size={14} />MES 정보로 채우기
                  </button>
                  <button type="button" className="ui-btn ui-btn-sm" onClick={() => setCopy({ open: true, from: '' })} disabled={facilities.length < 2}>
                    <IconCopy size={14} />다른 설비에서 복사
                  </button>
                </>
              )}
              <button type="button" className="ui-btn ui-btn-sm sscc-btn-preview" onClick={() => setPreviewOpen(true)} disabled={!kind}>
                <IconEye size={14} />저장된 값 보기
              </button>
            </div>
          </div>
          <div className="sscc-body">
            <div className="sscc-detail">
              <div className="sscc-grid-wrap">
                <table className="smap-table sscc-grid">
                  <colgroup>
                    <col style={{ width: 150 }} /><col style={{ width: 230 }} /><col /><col style={{ width: 120 }} />
                    <col style={{ width: 90 }} /><col style={{ width: 80 }} /><col style={{ width: 90 }} />
                  </colgroup>
                  <thead>
                    <tr><th>값 칸</th><th>MES 기준</th><th>이름 (챗봇에 보이는 이름)</th><th>단위</th><th>배율</th><th>순서</th><th>사용</th></tr>
                  </thead>
                  <tbody>
                    {!loading && !shown.length && (
                      <tr><td colSpan={7} className="smap-empty">
                        {rows.length ? '등록·연동된 칸이 없습니다. [등록·연동된 칸만]을 끄면 전체 칸이 보입니다.' : '값 칸이 없습니다.'}
                      </td></tr>
                    )}
                    {shown.map((r) => {
                      const dirty = !sameForm(r.orig, r.edit);
                      const off = r.edit.use === 'N';
                      return (
                        <tr key={r.col} className={[dirty ? 'is-new' : '', off ? 'sscc-off' : ''].join(' ').trim() || undefined}>
                          <td>
                            <div className="smap-bot-col">{r.col}</div>
                            {r.orig.id ? <span className="smap-col-badge is-mapped">등록됨</span> : <span className="smap-col-badge is-unmapped">미등록</span>}
                          </td>
                          <td className="sscc-mes" title={r.mes ? `${r.mes.srcDb} · ${r.mes.srcTable}.${r.mes.srcColumn}` : ''}>
                            {r.mes ? (
                              <>
                                <div>{r.mes.srcColumn}</div>
                                {r.mes.comment && <div className="sscc-mes-sub">{r.mes.comment}</div>}
                              </>
                            ) : <span className="sscc-none">연동 없음</span>}
                          </td>
                          <td>
                            <input className="smap-cell-input" value={r.edit.name} placeholder={r.mes ? (r.mes.comment || r.mes.srcColumn) : '예: 침탄1존 현재값'}
                                   onChange={(e) => patch(r.col, { name: e.target.value })} />
                          </td>
                          <td>
                            <input className="smap-cell-input" list="ssccUnits" value={r.edit.unit} placeholder="℃"
                                   onChange={(e) => patch(r.col, { unit: e.target.value })} />
                          </td>
                          <td>
                            <input className="smap-cell-input" type="number" step="any" value={r.edit.scale} placeholder="1"
                                   title="통신값 × 배율 = 실제 값 (10배로 통신하면 0.1)"
                                   onChange={(e) => patch(r.col, { scale: e.target.value })} />
                          </td>
                          <td>
                            <input className="smap-cell-input" type="number" value={r.edit.sort} placeholder="-"
                                   onChange={(e) => patch(r.col, { sort: e.target.value })} />
                          </td>
                          <td>
                            <select className="smap-cell-input" value={r.edit.use} onChange={(e) => patch(r.col, { use: e.target.value })}>
                              <option value="Y">사용</option>
                              <option value="N">숨김</option>
                            </select>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                <datalist id="ssccUnits">{UNIT_OPTIONS.map((u) => <option key={u} value={u} />)}</datalist>
                {loading && <div className="ui-grid-loading"><span className="ui-spinner" />불러오는 중…</div>}
              </div>
              <div className="sscc-footer">
                <span className="sscc-footer-hint">
                  {dirtyRows.length ? `저장하지 않은 변경 ${dirtyRows.length}건 (초록 줄)` : '변경 없음'} · 이름을 지우고 저장하면 등록이 해제됩니다.
                </span>
                <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={!dirtyRows.length || saving}>
                  <IconDeviceFloppy size={15} />{saving ? '저장 중…' : `저장${dirtyRows.length ? ` (${dirtyRows.length})` : ''}`}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      <Modal
        open={copy.open}
        title="다른 설비에서 복사"
        width={420}
        onClose={() => setCopy({ open: false, from: '' })}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setCopy({ open: false, from: '' })}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={confirmCopy} disabled={!copy.from}>가져오기</button>
          </>
        )}
      >
        <FormField label="가져올 설비" hint="그 설비의 이름·단위·배율을 지금 화면의 빈 칸에만 넣습니다. 저장 전에 확인하세요.">
          <select value={copy.from} onChange={(e) => setCopy((c) => ({ ...c, from: e.target.value }))}>
            <option value="">-- 선택 --</option>
            {facilities.filter((f) => String(f.facCode) !== String(facCode)).map((f) => (
              <option key={f.facCode} value={f.facCode}>{f.facName} ({f.facCode})</option>
            ))}
          </select>
        </FormField>
      </Modal>

      <SchemaPreviewPanel
        open={previewOpen}
        tableName={kind?.table}
        info={kind ? `${kind.table} · 전체 설비` : ''}
        hint="저장된 이름 목록(모든 설비)입니다. 고치는 것은 아래 표에서 하세요."
        reloadKey={`${facCode}|${kindTable}`}
        onClose={() => setPreviewOpen(false)}
      />
    </Page>
  );
}
