import { useEffect, useState } from 'react';
import { IconBook2, IconClipboardList, IconFileText, IconHelp, IconMessageChatbot, IconTool } from '@tabler/icons-react';
import botHomeApi from '../../api/bot/botHomeApi';
import { useBotAuth } from '../../context/BotAuthContext';
import { PY_SERVER_URL } from '../../api/bot/pyApiInstance';
import './BotHomePage.css';

/**
 * EZ BOT 메인화면 — ez_bot의 home.jsp를 옮긴 것. 로그인·권한 없이 현장에서 누구나 보는 랜딩 페이지.
 *
 *  - 설비 현황(로트·알람 건수)은 Python /api/facility/summary-all
 *  - 기능 카드를 누르면 왼쪽에서 도움말 패널이 나온다(오른쪽 아래 챗봇 창과 겹치지 않게)
 *  - 머리의 EZ BOT 로고를 누르면 시연 테스트 시나리오(보기·수정, Python /api/demo-script)
 *  - 챗봇 아이콘은 레이아웃(ChatbotWidget)이 그린다 — 원본 main.jsp의 chatbot-loader.js와 같다
 */

/** 메뉴 경로 칩 */
function MenuPath({ items }) {
  return (
    <div className="bh-menu-path">
      {items.map((t, i) => (
        <span key={t} className="bh-path-item">
          {i > 0 && <span className="bh-path-sep">›</span>}
          <span className="bh-path-chip">{t}</span>
        </span>
      ))}
    </div>
  );
}

function Steps({ items }) {
  return (
    <>
      <div className="bh-steps-title">질문하는 방법</div>
      <ol className="bh-steps">
        {items.map((t) => <li key={t}>{t}</li>)}
      </ol>
    </>
  );
}

const FEATURES = [
  {
    icon: <IconClipboardList size={22} stroke={1.6} />, title: '생산현황', desc: '로트, 알람, 온도 추이 조회',
    detail: <div className="bh-help-block">MES에서 저장된 데이터를 기반으로 EZ-BOT에 연동된 데이터가 조회됩니다.</div>,
  },
  {
    icon: <IconTool size={22} stroke={1.6} />, title: '부품매뉴얼', desc: '부품정보 검색',
    detail: (
      <>
        <div className="bh-help-block">
          <MenuPath items={['챗봇관리', '매뉴얼관리', '부품매뉴얼 탭']} />
          <p>각 분류별로 업로드된 매뉴얼을 기반으로 답변합니다.</p>
        </div>
        <Steps items={['챗봇 아이콘 클릭', '"부품매뉴얼이 궁금하신가요?" 선택', '업로드된 매뉴얼 분류 선택', '질문 입력']} />
      </>
    ),
  },
  {
    icon: <IconBook2 size={22} stroke={1.6} />, title: '사용자매뉴얼', desc: '업무가이드, PC설정 등',
    detail: (
      <>
        <div className="bh-help-block">
          <MenuPath items={['챗봇관리', '매뉴얼관리', '사용자매뉴얼 탭']} />
          <p>업로드된 매뉴얼을 기반으로 답변합니다.</p>
        </div>
        <Steps items={['챗봇 아이콘 클릭', '입력창에 바로 질문 입력']} />
      </>
    ),
  },
  {
    icon: <IconHelp size={22} stroke={1.6} />, title: 'FAQ', desc: '자주 묻는 질문 모음',
    detail: (
      <>
        <div className="bh-help-block">
          <MenuPath items={['챗봇관리', 'FAQ 관리']} />
          <p>등록된 질문/답변을 기반으로 답변합니다.</p>
        </div>
        <Steps items={['챗봇 아이콘 클릭', '입력창에 바로 질문 입력']} />
      </>
    ),
  },
  {
    icon: <IconFileText size={22} stroke={1.6} />, title: '점검보고서', desc: '설비별 점검 내역 등록·조회',
    detail: (
      <>
        <div className="bh-help-block">
          <MenuPath items={['챗봇관리', '점검보고서']} />
          <p>설비별 점검 내역을 등록하고 조회할 수 있습니다.</p>
        </div>
        <div className="bh-help-note">대화창에서 질문하는 기능이 아니라, 관리 화면에서 직접 확인하는 메뉴입니다.</div>
      </>
    ),
  },
];

const SCENARIO_PLACEHOLDER = '예시:\n1. 최근 생산현황이 궁금하신가요?\n  - 2번째 행 선택\n  - 온도트렌드, 알람, 반복알람(확대해서 매뉴얼까지 확인)\n  - "질문영역 전환" 클릭\n\n2. 부품매뉴얼이 궁금하신가요?\n  - 기록계\n  - 설정방법 알려줘';

export default function BotHomePage() {
  const [facilities, setFacilities] = useState(null); // null = 불러오는 중
  const [facError, setFacError] = useState(false);
  const [iconOk, setIconOk] = useState(false);
  const [drawer, setDrawer] = useState(null); // { icon, title, content } | { scenario: true }

  // 사용자별 설비 제한(2026-12-07) — 로그인 ID를 넘겨 볼 수 있는 설비 카드만 받는다
  const { me } = useBotAuth();
  const loginId = me?.loginId;
  useEffect(() => {
    if (!loginId) return;
    setFacilities(null);
    setFacError(false);
    botHomeApi.facilitySummary(loginId)
      .then((res) => setFacilities(res?.facilities ?? []))
      .catch(() => setFacError(true));
  }, [loginId]);


  const alarmFacCount = (facilities ?? []).filter((f) => (f.active_alarm_count || 0) > 0).length;

  return (
    <div className="bh-page">
      <div className="bh-header" onClick={() => setDrawer({ scenario: true })} title="시연 테스트 시나리오 보기">
        <div className="bh-header-icon">
          <img src={`${PY_SERVER_URL}/api/logo-icon/icon`} alt="" style={{ display: iconOk ? 'block' : 'none' }}
               onLoad={() => setIconOk(true)} onError={() => setIconOk(false)} />
          {!iconOk && <IconMessageChatbot size={26} stroke={1.6} />}
        </div>
        <div>
          <h1>EZ BOT</h1>
          <p>설비 데이터와 매뉴얼을 대화로 물어보는 공장 챗봇</p>
        </div>
      </div>

      <div className="bh-section-title">
        <span>설비 현황</span>
        <span>{alarmFacCount > 0 ? `발생중 알람 있는 설비 ${alarmFacCount}건` : ''}</span>
      </div>
      <div className="bh-fac-grid">
        {facError && <div className="bh-empty">설비 현황을 불러오지 못했습니다.</div>}
        {!facError && facilities === null && <div className="bh-empty">불러오는 중...</div>}
        {!facError && facilities?.length === 0 && <div className="bh-empty">등록된 설비가 없습니다.</div>}
        {!facError && facilities?.map((f) => {
          const alarm = (f.active_alarm_count || 0) > 0;
          return (
            <div key={f.fac_code} className={`bh-fac-card${alarm ? ' is-alarm' : ''}`}>
              <div className="bh-fac-name">{f.fac_name}</div>
              <div className="bh-fac-stat">로트 {f.active_lot_count || 0} · 알람 {f.active_alarm_count || 0}</div>
            </div>
          );
        })}
      </div>

      <div className="bh-section-title">현장에서 이렇게 물어볼 수 있어요</div>
      <div className="bh-help-intro">
        아래 카테고리를 선택하시면 EZ-BOT 이용 관련 도움말을 확인하실 수 있습니다!
        <span className="bh-warn">(메뉴가 안 보여도 조회는 정상적으로 되며, 업로드 관련 권한은 관리자에게 요청 바랍니다.)</span>
      </div>
      <div className="bh-feature-grid">
        {FEATURES.map((f) => (
          <button type="button" key={f.title} className="bh-feature-card"
                  onClick={() => setDrawer({ icon: f.icon, title: f.title, content: f.detail })}>
            <span className="bh-fhint">눌러보기</span>
            <div className="bh-fi">{f.icon}</div>
            <div className="bh-ft">{f.title}</div>
            <div className="bh-fd">{f.desc}</div>
          </button>
        ))}
      </div>

      <div className="bh-cta">
        <IconMessageChatbot size={20} stroke={1.6} />
        <span className="bh-cta-msg">질문을 시작하려면 우측 하단 챗봇 아이콘을 클릭하세요</span>
        <span className="bh-cta-arrow">↘</span>
      </div>

      {/* 왼쪽에서 나오는 도움말 패널 — 챗봇(우측하단)과 안 겹치고, 열어 둔 채로 대화도 계속할 수 있다 */}
      <div className={`bh-drawer${drawer ? ' is-open' : ''}`}>
        <div className="bh-drawer-header">
          <div className="bh-drawer-title">
            <span className="bh-drawer-badge">{drawer?.scenario ? <IconClipboardList size={18} stroke={1.6} /> : drawer?.icon}</span>
            <span>{drawer?.scenario ? '시연 테스트 시나리오' : drawer?.title}</span>
          </div>
          <button type="button" onClick={() => setDrawer(null)} aria-label="닫기">×</button>
        </div>
        {/* key로 열 때마다 새로 그려서 나타나는 애니메이션을 다시 준다 */}
        <div className="bh-drawer-body" key={drawer?.scenario ? 'scenario' : drawer?.title}>
          {drawer?.scenario ? <Scenario /> : drawer?.content}
        </div>
      </div>
    </div>
  );
}

/** 시연 테스트 시나리오 — 보기 / 수정 */
function Scenario() {
  const [text, setText] = useState(null); // null = 불러오는 중
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    botHomeApi.demoScript().then((res) => setText(res?.text || ''), () => setText(''));
  }, []);

  const save = async () => {
    setSaving(true);
    try {
      await botHomeApi.saveDemoScript(draft);
      setText(draft);
      setEditing(false);
    } catch {
      window.alert('저장에 실패했습니다.');
    } finally {
      setSaving(false);
    }
  };

  if (text === null) return <div className="bh-empty">불러오는 중...</div>;

  if (editing) {
    return (
      <>
        <textarea className="bh-scenario-textarea" value={draft} placeholder={SCENARIO_PLACEHOLDER} autoFocus
                  onChange={(e) => setDraft(e.target.value)} />
        <div className="bh-scenario-btns">
          <button type="button" className="bh-scenario-btn" onClick={() => setEditing(false)} disabled={saving}>취소</button>
          <button type="button" className="bh-scenario-btn is-primary" onClick={save} disabled={saving}>
            {saving ? '저장 중…' : '저장'}
          </button>
        </div>
      </>
    );
  }

  return (
    <>
      {text
        ? <div className="bh-scenario-view">{text}</div>
        : <div className="bh-empty">아직 작성된 시나리오가 없습니다. 아래에서 작성해주세요.</div>}
      <div className="bh-scenario-btns">
        <button type="button" className="bh-scenario-btn" onClick={() => { setDraft(text); setEditing(true); }}>수정</button>
      </div>
    </>
  );
}
