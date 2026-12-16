import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { IconExternalLink, IconRefresh } from '@tabler/icons-react';
import { botGet, getErrorMessage } from '../../api/bot/botApi';
import { Page, PageHeader } from '../../components/common/PageLayout';
import './PlcSimPanelPage.css';

/**
 * PLC관리 › 시뮬레이터 값 변경 (2026-12-03, 테스트용)
 * 수집기(EZ BigData)의 시뮬레이터 패널(/sim/)을 iframe 으로 띄운다. 온도·알람 값은 수집기 쪽에서 바꾸고 EZ BOT 은 보여 주기만 한다.
 * 참조: ez_bot/fererence/chatbot-bigdata/시뮬레이터-패널.md
 * 주소(키 포함)는 백엔드 /bot/adm/plc/sim/url/Q_S 가 권한을 보고 내려 준다 — 키가 프런트 소스에 들어가지 않는다.
 * 바로 열기: /bot/adm/plc/sim?equip=7&addr=D2 (수집기 PLC 번호, 태그 주소)
 */
export default function PlcSimPanelPage() {
  const [params] = useSearchParams();
  return (
    <Page>
      <PageHeader
        desc={(
          <>
            수집기 PLC 시뮬레이터의 값을 바꿔 <b>알림(설비알람·온도·CP·속도)</b>을 테스트합니다. 바꾼 값은 실제 수집값처럼 저장되니,
            테스트가 끝나면 화면 안의 <b>원래대로</b>를 눌러 주세요. 실제 PLC는 이 화면에 나오지 않습니다.
          </>
        )}
      />
      <SimPanelFrame equip={params.get('equip') || ''} addr={params.get('addr') || ''} />
    </Page>
  );
}

/**
 * 시뮬레이터 패널 iframe + [다시 불러오기]·[새 창으로 열기] — 알람 관리 › 기타설정에서도 쓴다 (2026-12-07).
 * equip: 수집기 PLC 번호, addr: 태그 주소 (바로 열기)
 */
export function SimPanelFrame({ equip = '', addr = '' }) {
  const [url, setUrl] = useState(null);
  const [error, setError] = useState(null);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    let stop = false;
    setUrl(null);
    setError(null);
    const q = {};
    if (equip) q.equip = equip;
    if (addr) q.addr = addr;
    botGet('/bot/adm/plc/sim/url/Q_S', q)
      .then((d) => { if (!stop) setUrl(d?.url || null); })
      .catch((e) => { if (!stop) setError(getErrorMessage(e)); });
    return () => { stop = true; };
  }, [equip, addr, nonce]);

  return (
    <div className="card sim-card">
      <div className="ui-main-h">
        시뮬레이터 값 변경
        <span className="sim-note">바꾼 값은 실제 수집값처럼 저장됩니다. 테스트가 끝나면 화면 안의 원래대로를 눌러 주세요. 실제 PLC는 나오지 않습니다.</span>
        <span className="ui-main-h-right">
          <button type="button" className="ui-btn ui-btn-sm" onClick={() => setNonce((n) => n + 1)}><IconRefresh size={14} />다시 불러오기</button>
          <button type="button" className="ui-btn ui-btn-sm" disabled={!url} onClick={() => url && window.open(url, '_blank', 'noopener,noreferrer')}>
            <IconExternalLink size={14} />새 창으로 열기
          </button>
        </span>
      </div>
      {error && <div className="ui-main-empty">시뮬레이터 화면을 열 수 없습니다: {error}</div>}
      {!error && !url && <div className="ui-main-empty">불러오는 중…</div>}
      {!error && url && (
        <iframe
          key={url + nonce}
          title="시뮬레이터 값 변경"
          src={url}
          className="sim-frame"
          referrerPolicy="no-referrer"
          sandbox="allow-scripts allow-same-origin allow-modals allow-forms"
        />
      )}
    </div>
  );
}
