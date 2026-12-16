import { useEffect, useMemo, useState } from 'react';
import plcApi from '../../../api/bot/plcApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import Modal from '../../common/Modal';
import DataGrid from '../../common/DataGrid';

/**
 * 업로드한 래더 CSV(원본 보관분) 보기 — PLC·래더 업로드 화면에서 분류 행을 더블클릭하면 연다.
 *
 *  - 표: "Step No." 머리줄 기준의 칸들. 명령(Instruction)·디바이스(I/O) 열은 머리 검색창으로 거른다.
 *  - 원문: 보관한 글자 그대로(인코딩은 업로드 때 판별해 저장한 것).
 *  - 머리줄 앞의 안내 줄(프로젝트명·PLC 형식)은 위에 따로 보여 준다.
 */

const SEARCHABLE = /instruction|device|statement|note/i;

export default function LadderCsvModal({ category, onClose }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState('table');

  useEffect(() => {
    if (!category) return undefined;
    let alive = true;
    setData(null);
    setError(null);
    setTab('table');
    plcApi.categoryContent(category.id)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(getErrorMessage(e)));
    return () => { alive = false; };
  }, [category]);

  const header = data?.header;
  const columns = useMemo(() => {
    const names = header?.length ? header : Array.from({ length: data?.rows?.[0]?.length ?? 0 }, (_, i) => `열 ${i + 1}`);
    return [
      { title: '줄', field: '_no', width: 64, hozAlign: 'right', headerSort: false, frozen: true },
      ...names.map((name, i) => ({
        title: name || `열 ${i + 1}`,
        field: `c${i}`,
        minWidth: i === 0 ? 80 : 90,
        widthGrow: /statement|note/i.test(name) ? 2 : 1,
        headerSort: false,
        cssClass: 'pm-csv-cell',
        ...(SEARCHABLE.test(name) && { headerFilter: 'input', headerFilterPlaceholder: '검색' }),
      })),
    ];
  }, [header, data]);

  const rows = useMemo(
    () => (data?.rows ?? []).map((cells, i) => {
      const r = { id: i + 1, _no: i + 1 };
      cells.forEach((v, j) => { r[`c${j}`] = v; });
      return r;
    }),
    [data],
  );

  const title = category
    ? `래더 CSV — ${category.category_code}${category.file_name ? ` · ${category.file_name}` : ''}`
    : '';

  return (
    <Modal open={Boolean(category)} title={title} width={1100} onClose={onClose}
           footer={<button type="button" className="ui-btn" onClick={onClose}>닫기</button>}>
      <div className="pm-csv">
        <div className="pm-csv-bar">
          <div className="pm-csv-tabs" role="tablist">
            <button type="button" className={tab === 'table' ? 'is-active' : ''} onClick={() => setTab('table')}>표</button>
            <button type="button" className={tab === 'raw' ? 'is-active' : ''} onClick={() => setTab('raw')}>원문</button>
          </div>
          {data && <span className="pm-sub">데이터 {data.row_count}줄 · {data.raw_csv.length.toLocaleString()}자</span>}
        </div>
        {tab === 'table' && data?.preamble?.length > 0 && (
          <div className="pm-csv-preamble">{data.preamble.map((l, i) => <div key={i}>{l}</div>)}</div>
        )}
        {error && <div className="pm-warn">{error}</div>}
        {!data && !error && <div className="pm-empty">불러오는 중…</div>}
        {data && tab === 'table' && (
          <div className="pm-csv-grid">
            <DataGrid columns={columns} data={rows} placeholder="데이터 줄이 없습니다" />
          </div>
        )}
        {data && tab === 'raw' && <pre className="pm-csv-raw">{data.raw_csv}</pre>}
      </div>
    </Modal>
  );
}
