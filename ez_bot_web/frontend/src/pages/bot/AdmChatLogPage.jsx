import { useEffect, useMemo, useState } from 'react';
import { IconDownload, IconRefresh } from '@tabler/icons-react';
import admChatLogApi from '../../api/bot/admChatLogApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid from '../../components/common/DataGrid';
import FilterBar from '../../components/common/FilterBar';
import Modal from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { ChatDetailBlock, ChatDetailBody, ChatDetailInline } from '../../components/bot/adm_chatlog/ChatDetail';
import useBotList from '../../hooks/useBotList';
import './AdmChatLogPage.css';

/**
 * 대화이력 관리 — ez_bot adm_chatlog.jsp를 옮긴 것(bot_adm_chat_log 조회 전용).
 *
 * - 기간 기본값: 최근 7일(오늘-7일 ~ 오늘). 원본은 toISOString(UTC)으로 날짜를 만들어 한국 시각 오전 9시 전에는
 *   하루 전 날짜가 들어갔는데, 여기서는 브라우저 현지 날짜로 만든다.
 * - 행 더블클릭 → 잘리지 않은 질문/답변/참조매뉴얼 상세보기.
 * - 엑셀 다운로드는 지금 조회 조건 그대로 서버(POI)가 만든다.
 * - created_at은 서버가 DATE_FORMAT으로 'YYYY-MM-DD HH:mm:ss' 문자열(현지 시각)을 준다.
 */

const SOURCE_OPTIONS = [
  { value: '', label: '전체' },
  { value: 'FAQ', label: 'FAQ' },
  { value: 'KEYWORD', label: 'KEYWORD' },
  { value: '매뉴얼', label: '사용자매뉴얼' },
  { value: '부품매뉴얼', label: '부품매뉴얼' },
  { value: 'DB', label: 'DB' },
  { value: 'FALLBACK', label: 'FALLBACK' },
];

const SOURCE_BADGE = {
  FAQ: 'chatlog-badge-faq',
  KEYWORD: 'chatlog-badge-keyword',
  매뉴얼: 'chatlog-badge-rag',
  부품매뉴얼: 'chatlog-badge-parts',
  DB: 'chatlog-badge-db',
  FALLBACK: 'chatlog-badge-general',
};

function localDate(d) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function cut(v, n) {
  const s = v ?? '';
  return s.length > n ? `${s.substring(0, n)}...` : s;
}

function formatScore(v) {
  return v != null && v !== '' ? Number(v).toFixed(4) : '-';
}

/**
 * ref_manual: '[{"filename":"a.pdf","pages":[3,4]}]' 같은 JSON 문자열 → ['a.pdf p.3,4', …].
 * 비었으면 null, JSON이 아니면(예전 데이터) 원문 한 줄.
 */
function refManualLines(raw) {
  if (!raw) return null;
  try {
    const list = JSON.parse(raw);
    if (!list.length) return null;
    return list.map((f) => {
      const pages = f.pages && f.pages.length ? ` p.${f.pages.join(',')}` : '';
      return f.filename + pages;
    });
  } catch {
    return [String(raw)];
  }
}

function emptyCell() {
  const span = document.createElement('span');
  span.className = 'chatlog-empty';
  span.textContent = '-';
  return span;
}

// 셀 글자는 텍스트 노드로 넣는다 — 질문/답변에 '<'가 있어도 HTML로 해석되지 않게
const text = (v) => document.createTextNode(v);
const textOrDash = (cell) => (cell.getValue() ? text(cell.getValue()) : emptyCell());

const COLUMNS = [
  { title: 'No', formatter: 'rownum', width: 60, hozAlign: 'center', headerSort: false },
  { title: '일시', field: 'created_at', width: 150 },
  { title: '채팅(대화방)', field: 'room_name', width: 130, formatter: textOrDash },
  { title: '설비', field: 'fac_name', width: 110, formatter: textOrDash },
  {
    title: '구분',
    field: 'source',
    width: 100,
    hozAlign: 'center',
    formatter: (cell) => {
      const v = cell.getValue() || '';
      const span = document.createElement('span');
      span.className = `ui-badge ${SOURCE_BADGE[v] || 'chatlog-badge-general'}`;
      span.textContent = v;
      return span;
    },
  },
  { title: '질문', field: 'question', minWidth: 180, formatter: (cell) => text(cut(cell.getValue(), 50)) },
  { title: '답변', field: 'answer', minWidth: 260, formatter: (cell) => text(cut(cell.getValue(), 80)) },
  {
    title: '참조매뉴얼',
    field: 'ref_manual',
    minWidth: 160,
    formatter: (cell) => {
      const lines = refManualLines(cell.getValue());
      if (!lines) return emptyCell();
      const div = document.createElement('div');
      lines.forEach((line, i) => {
        if (i > 0) div.appendChild(document.createElement('br'));
        div.appendChild(document.createTextNode(line));
      });
      return div;
    },
  },
  { title: 'FAQ유사도', field: 'faq_score', width: 100, hozAlign: 'center', formatter: (cell) => formatScore(cell.getValue()) },
  { title: '세션ID', field: 'session_id', width: 120 },
];

export default function AdmChatLogPage() {
  const toast = useToast();

  const [filters, setFilters] = useState(() => {
    const now = new Date();
    return {
      source: '',
      dateFrom: localDate(new Date(now.getTime() - 7 * 24 * 60 * 60 * 1000)),
      dateTo: localDate(now),
      searchVal: '',
    };
  });
  const { rows, loading, load } = useBotList(() => admChatLogApi.list(filters));
  const [detail, setDetail] = useState(null);
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    load();
  }, [load]);

  const excelDownload = async () => {
    setDownloading(true);
    try {
      await admChatLogApi.downloadExcel(filters);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setDownloading(false);
    }
  };

  const columns = useMemo(() => COLUMNS, []);

  const filterFields = [
    { name: 'source', label: '소스', type: 'select', options: SOURCE_OPTIONS },
    { name: 'dateFrom', label: '시작일', type: 'date' },
    { name: 'dateTo', label: '종료일', type: 'date' },
    { name: 'searchVal', label: '검색', placeholder: '질문 · 답변 검색' },
  ];

  const refLines = detail ? refManualLines(detail.ref_manual) : null;

  return (
    <Page>
      <PageHeader
        desc="bot_adm_chat_log · 챗봇 대화이력 조회"
        actions={(
          <>
            <button type="button" className="ui-btn" onClick={load}>
              <IconRefresh size={15} />새로고침
            </button>
            <button type="button" className="ui-btn chatlog-btn-excel" onClick={excelDownload} disabled={downloading}>
              <IconDownload size={15} />{downloading ? '내려받는 중…' : '엑셀 다운로드'}
            </button>
          </>
        )}
      />

      <FilterBar
        fields={filterFields}
        values={filters}
        onChange={(name, v) => setFilters((f) => ({ ...f, [name]: v }))}
        onSearch={load}
        right={<span className="ui-count-badge">전체 {rows.length.toLocaleString()}건</span>}
      />

      <Panel title="대화이력 목록" count={rows.length}>
        <DataGrid
          columns={columns}
          data={rows}
          loading={loading}
          onRowDblClick={setDetail}
        />
      </Panel>

      <Modal
        open={detail !== null}
        title={detail ? `대화 상세보기${detail.created_at ? ` · ${detail.created_at}` : ''}` : ''}
        width={640}
        onClose={() => setDetail(null)}
      >
        {detail && (
          <ChatDetailBody>
            <ChatDetailInline
              items={[
                { label: '채팅(대화방)', value: detail.room_name || '-' },
                { label: '설비', value: detail.fac_name || '-' },
                { label: '구분', value: detail.source || '-' },
                { label: 'FAQ유사도', value: formatScore(detail.faq_score) },
                { label: '세션ID', value: detail.session_id || '-' },
              ]}
            />
            <ChatDetailBlock label="질문">{detail.question || '-'}</ChatDetailBlock>
            <ChatDetailBlock label="답변">{detail.answer || '-'}</ChatDetailBlock>
            <ChatDetailBlock label="참조매뉴얼">
              {refLines
                ? refLines.map((line, i) => <div key={i}>{line}</div>)
                : <span className="chatdetail-empty">-</span>}
            </ChatDetailBlock>
          </ChatDetailBody>
        )}
      </Modal>
    </Page>
  );
}
