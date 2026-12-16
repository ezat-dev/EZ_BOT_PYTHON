import './ChatDetail.css';

/**
 * 대화이력/FAQ 후보의 "상세보기" 모달 본문 조각 — ez_bot adm_chatlog.jsp / adm_faq.jsp의
 * .detail-row-inline(작은 칸 여러 개) + .detail-field.block(질문·답변처럼 긴 글) 모양을 옮긴 것.
 * 모달 틀은 공통 Modal을 쓴다.
 *
 *   <ChatDetailInline items={[{ label: '설비', value: 'GCF1' }, …]} />
 *   <ChatDetailBlock label="질문">{text}</ChatDetailBlock>
 */
export function ChatDetailBody({ children }) {
  return <div className="chatdetail-body">{children}</div>;
}

export function ChatDetailInline({ items }) {
  return (
    <div className="chatdetail-inline">
      {items.map((it) => (
        <div key={it.label} className="chatdetail-field">
          <div className="chatdetail-label">{it.label}</div>
          <div className="chatdetail-value">{it.value}</div>
        </div>
      ))}
    </div>
  );
}

export function ChatDetailBlock({ label, children }) {
  return (
    <div className="chatdetail-field is-block">
      <div className="chatdetail-label">{label}</div>
      <div className="chatdetail-value">{children}</div>
    </div>
  );
}
