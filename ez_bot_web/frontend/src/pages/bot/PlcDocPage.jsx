import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { IconHelpCircle, IconRefresh } from '@tabler/icons-react';
import plcApi from '../../api/bot/plcApi';
import mstPlcFacilityApi from '../../api/bot/mstPlcFacilityApi';
import { Page, PageHeader } from '../../components/common/PageLayout';
import Modal from '../../components/common/Modal';
import PlcFilesPanel, { PlcIoTable } from '../../components/bot/plc/PlcFilesPanel';
import PlcLadderPage from './PlcLadderPage';
import PlcManagePage from './PlcManagePage';
import PlcInstructionPage from './PlcInstructionPage';
import '../../components/bot/alarmUnified/AlarmUnified.css';
import './PlcDocPage.css';

/**
 * PLC관리 › PLC/도면 관리 (2026-12-14) — 예전 'PLC 래더 조회 · PLC·래더 업로드 · I/O도면 관리 · PLC 명령 사전'을 한 화면으로.
 *   왼쪽: 설비(사용 Y) → 연결된 PLC.  오른쪽 탭: 파일(래더·도면 올리기) · 래더 조회 · I/O 표 · PLC 등록·설정.
 *   파일은 수집기 보관소에 있다 — 수집기 관리화면에서 올려도 같은 목록이고, 챗봇은 1분 안에 반영한다.
 *   명령 사전은 오른쪽 위 [? 명령 사전] 도움말로 본다.
 * 주소: ?plc=<id>&tab=files|ladder|io|setting (&help=instr — 명령 사전 열기, 예전 /plc/instruction 은 여기로)
 */
const TABS = [
  ['files', '래더·도면 파일'],
  ['ladder', '래더 조회'],
  ['io', 'I/O 표'],
  ['setting', 'PLC 등록·설정'],
];

export default function PlcDocPage() {
  const [params, setParams] = useSearchParams();
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'files';
  const plcId = params.get('plc') ? Number(params.get('plc')) : null;
  const help = params.get('help') === 'instr';
  const [plcs, setPlcs] = useState([]);
  const [facs, setFacs] = useState([]);
  const [reload, setReload] = useState(0);

  const go = (patch) => setParams((p) => {
    const n = new URLSearchParams(p);
    for (const [k, v] of Object.entries(patch)) {
      if (v == null || v === '') n.delete(k); else n.set(k, String(v));
    }
    return n;
  }, { replace: true });

  useEffect(() => {
    let alive = true;
    Promise.all([plcApi.list({ useYn: 'Y' }), mstPlcFacilityApi.summary({ useYn: 'Y' })])
      .then(([p, f]) => { if (alive) { setPlcs(p ?? []); setFacs(f ?? []); } })
      .catch(() => { if (alive) { setPlcs([]); setFacs([]); } });
    return () => { alive = false; };
  }, [reload]);

  // 설비 → PLC (한 PLC가 여러 설비에 연결되면 각 설비 밑에 다 나온다)
  const groups = useMemo(() => {
    const byFac = new Map(facs.map((f) => [f.fac_code, { fac: f, plcs: [] }]));
    const loose = [];
    for (const p of plcs) {
      const codes = String(p.fac_codes || '').split(',').filter(Boolean);
      if (!codes.length) loose.push(p);
      for (const c of codes) byFac.get(c)?.plcs.push(p);
    }
    const out = [...byFac.values()].filter((g) => g.plcs.length);
    if (loose.length) out.push({ fac: { fac_code: '', fac_name: '설비 미연결' }, plcs: loose });
    return out;
  }, [plcs, facs]);

  const plc = plcs.find((p) => Number(p.id) === plcId) || null;
  useEffect(() => {      // 처음 들어오면 첫 PLC
    if (!plcId && groups.length && groups[0].plcs.length) go({ plc: groups[0].plcs[0].id });
  }, [plcId, groups]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <Page>
      <PageHeader
        desc={(
          <>
            설비별 PLC의 <b>래더(.gxw)</b>와 <b>I/O·판넬 도면(PDF·CAD)</b>, <b>I/O 표</b>를 올리고 봅니다.
            파일은 빅데이터 수집기 보관소에 저장되어 수집기 관리화면과 같이 씁니다. 챗봇 진단 답변은 올린 래더와 PDF 도면을 읽습니다.
          </>
        )}
        actions={(
          <button type="button" className="ui-btn" onClick={() => go({ help: 'instr' })}>
            <IconHelpCircle size={15} /> 명령 사전
          </button>
        )}
      />
      <div className="au-root">
        <div className="au-tabs" role="tablist">
          {TABS.map(([k, label]) => (
            <button key={k} type="button" role="tab" aria-selected={tab === k}
              className={`au-tab${tab === k ? ' is-on' : ''}`} onClick={() => go({ tab: k })}>{label}</button>
          ))}
        </div>
        <div className="au-body">
          {tab === 'setting' ? (
            <div className="pd-embed"><PlcManagePage /></div>
          ) : (
            <div className="ui-split">
              <div className="ui-side pd-side">
                <div className="ui-side-h">
                  설비 · PLC <span className="ui-row-meta">{plcs.length}</span>
                  <button type="button" className="ui-btn ui-btn-sm pd-icon" title="다시 읽기" onClick={() => setReload((x) => x + 1)}>
                    <IconRefresh size={13} />
                  </button>
                </div>
                <div className="ui-side-scroll">
                  {groups.map((g) => (
                    <div key={g.fac.fac_code || '_'}>
                      <div className="ui-row-group">
                        <span className="ui-row-name">{g.fac.fac_name}</span>
                        <span className="ui-row-meta">{g.fac.fac_code}</span>
                      </div>
                      {g.plcs.map((p) => (
                        <div key={`${g.fac.fac_code}-${p.id}`} className={`ui-row is-child${Number(p.id) === plcId ? ' is-sel' : ''}`}
                          onClick={() => go({ plc: p.id })} title={p.plc_code}>
                          <span className="ui-row-name">{p.plc_name}</span>
                          <span className="ui-row-sub ui-row-mono">{p.plc_code}</span>
                          <span className="ui-row-fill" />
                          {p.value_source !== 'BIGDATA' && <span className="ui-row-meta">수집기 아님</span>}
                        </div>
                      ))}
                    </div>
                  ))}
                  {!groups.length && <div className="ui-side-empty">등록된 PLC가 없습니다. [PLC 등록·설정] 탭에서 등록하세요.</div>}
                </div>
                <div className="ui-side-foot">설비 연결은 기준관리 › 설비별 PLC관리에서 바꿉니다.</div>
              </div>
              <div className="ui-main pd-main">
                {!plc && <div className="ui-main-empty">왼쪽에서 PLC를 고르세요.</div>}
                {plc && tab === 'files' && <PlcFilesPanel plc={plc} />}
                {plc && tab === 'ladder' && <div className="pd-embed"><PlcLadderPage key={plc.id} plcId={Number(plc.id)} /></div>}
                {plc && tab === 'io' && <PlcIoTable plc={plc} />}
              </div>
            </div>
          )}
        </div>
      </div>
      <Modal open={help} title="PLC 명령 사전" width={1100} onClose={() => go({ help: '', instr: '', instrSet: '' })}>
        <div className="pd-help"><PlcInstructionPage /></div>
      </Modal>
    </Page>
  );
}
