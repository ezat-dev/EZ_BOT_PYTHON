import { useEffect, useMemo, useState } from 'react';
import admFaqApi from '../../api/bot/admFaqApi';
import DataGrid from '../../components/common/DataGrid';
import FilterBar from '../../components/common/FilterBar';
import Modal from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { ChatDetailBlock, ChatDetailBody, ChatDetailInline } from '../../components/bot/adm_chatlog/ChatDetail';
import useBotList from '../../hooks/useBotList';
import './AdmFaqPage.css';

/**
 * FAQ 관리 — ez_bot adm_faq.jsp(현재 화면)를 옮긴 것.
 *
 * 자바 API는 쓰지 않고 Python API(/adm/faq-candidates)만 부른다: 실제 대화이력에서 같은 문구로
 * min_count건 이상 반복된 질문 유형(FAQ 후보)을 최대 50건 보여 준다. 조회 전용이다.
 * 행 더블클릭 → 잘리지 않은 질문/예시 답변 상세보기(대화이력 화면과 같은 모양).
 */

function exampleCell(cell) {
  const v = cell.getValue() || '';
  const short = v.length > 120 ? `${v.substring(0, 120)}...` : v;
  const wrap = document.createElement('span');
  const tag = document.createElement('span');
  tag.className = 'faq-example-tag';
  tag.textContent = '예시';
  const preview = document.createElement('span');
  preview.className = 'faq-answer-preview';
  preview.textContent = short;
  wrap.append(tag, ' ', preview);
  return wrap;
}

const COLUMNS = [
  { title: '질문 문구', field: 'question', widthGrow: 1.5 },
  { title: '질문건수', field: 'count', width: 90, hozAlign: 'center', formatter: (cell) => `${cell.getValue()}건` },
  { title: '예시 답변 (가장 최근 1건)', field: 'example_answer', widthGrow: 3, formatter: exampleCell },
  { title: '출처', field: 'example_source', width: 80, hozAlign: 'center' },
  { title: '최근 질문시각', field: 'example_at', width: 150 },
];

export default function AdmFaqPage() {
  const [filters, setFilters] = useState({ minCount: '3' });
  const { rows, loading, load } = useBotList(async () => {
    const res = await admFaqApi.candidates({ min_count: filters.minCount || 3, limit: 50 });
    return res?.candidates || [];
  });
  const [detail, setDetail] = useState(null);

  useEffect(() => {
    load();
  }, [load]);

  const columns = useMemo(() => COLUMNS, []);

  const filterFields = [
    {
      name: 'minCount',
      label: '최소 질문건수',
      render: (value, setValue) => (
        <input
          type="number"
          min={2}
          className="faq-min-count"
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
      ),
    },
  ];

  return (
    <Page>
      <PageHeader
        desc={(
          <span className="faq-desc">
            실제 대화이력에서 정확히 같은 문구로 3건 이상 반복된 질문 유형입니다.{' '}
            <span className="faq-example-tag">예시</span> 는 그 유형 중 가장 최근에 오간 답변 1건이며,
            &quot;로트 선택&quot;처럼 실제 조회 시점에 따라 답변 내용이 달라지는 유형도 있으니 참고용으로만 봐주세요.
            행을 더블클릭하면 잘리지 않은 전체 내용을 볼 수 있습니다.
          </span>
        )}
      />

      <FilterBar
        fields={filterFields}
        values={filters}
        onChange={(name, v) => setFilters((f) => ({ ...f, [name]: v }))}
        onSearch={load}
        right={<span className="ui-count-badge">전체 {rows.length.toLocaleString()}건</span>}
      />

      <Panel title="FAQ 후보 목록" count={rows.length}>
        <DataGrid
          columns={columns}
          data={rows}
          loading={loading}
          index="question"
          placeholder="조건에 맞는 FAQ 후보가 없습니다."
          onRowDblClick={setDetail}
        />
      </Panel>

      <Modal
        open={detail !== null}
        title={detail ? `FAQ 후보 상세보기${detail.count != null ? ` · ${detail.count}건 질문` : ''}` : ''}
        width={640}
        onClose={() => setDetail(null)}
      >
        {detail && (
          <ChatDetailBody>
            <ChatDetailInline
              items={[
                { label: '출처', value: detail.example_source || '-' },
                { label: '최근 질문시각', value: detail.example_at || '-' },
              ]}
            />
            <ChatDetailBlock label="질문 문구">{detail.question || '-'}</ChatDetailBlock>
            <ChatDetailBlock label="예시 답변 (가장 최근 1건)">{detail.example_answer || '-'}</ChatDetailBlock>
          </ChatDetailBody>
        )}
      </Modal>
    </Page>
  );
}
