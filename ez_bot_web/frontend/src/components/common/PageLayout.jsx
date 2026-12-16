/**
 * 관리화면 공통 틀 — ez_bot 화면들의 .page-wrap / .page-header / .grid-card를 옮긴 것.
 *
 *   <Page>
 *     <PageHeader desc="bot_mst_alarm · …" actions={<button …>알람 추가</button>} />
 *     <FilterBar … />
 *     <Panel title="알람 목록" count={rows.length} actions={…}>
 *       <DataGrid … />
 *     </Panel>
 *   </Page>
 *
 * 화면 제목은 BotLayout 상단바가 이미 보여 주므로 PageHeader에는 설명과 버튼만 둔다.
 * Panel은 남은 높이를 다 차지하고, 그 안의 표가 스크롤을 맡는다.
 */
export function Page({ children }) {
  return <div className="ui-page">{children}</div>;
}

export function PageHeader({ title, desc, actions }) {
  return (
    <div className="ui-page-header">
      <div className="ui-page-header-left">
        {title && <h2>{title}</h2>}
        {desc && <p>{desc}</p>}
      </div>
      {actions && <div className="ui-page-header-right">{actions}</div>}
    </div>
  );
}

export function Panel({ title, count, actions, children, fill = true }) {
  return (
    <div className={`ui-panel${fill ? ' is-fill' : ''}`}>
      {(title || actions || count != null) && (
        <div className="ui-panel-header">
          {title && <span className="ui-panel-title">{title}</span>}
          {actions}
          {count != null && <span className="ui-panel-count">총 {count.toLocaleString()}건</span>}
        </div>
      )}
      <div className="ui-panel-body">{children}</div>
    </div>
  );
}
