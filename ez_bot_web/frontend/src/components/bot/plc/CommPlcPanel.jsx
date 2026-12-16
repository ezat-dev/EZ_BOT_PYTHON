import { useEffect, useMemo, useState } from 'react';
import { IconPlugConnected, IconRefresh } from '@tabler/icons-react';
import mstPlcFacilityApi from '../../../api/bot/mstPlcFacilityApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import DataGrid, { gridFormatters } from '../../common/DataGrid';
import { Panel } from '../../common/PageLayout';
import { useToast } from '../../common/Toast';
import useStableCallback from '../../../hooks/useStableCallback';

/**
 * 설비별 PLC관리 > 통신 PLC 탭 — C# 게이트웨이가 접속하는 PLC(tb_plc — 연동 출처 PLC_API 의 서버·스키마)의 설정과 통신 테스트.
 *
 * 통신 테스트는 관리 서버(서비스 PC)에서 그 IP:포트로 TCP 접속만 해 보고 바로 끊는다(값은 읽지 않음).
 * 게이트웨이 상태는 C#이 최근 90초 안에 그 PLC와 통신했는지다.
 */

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

function stateBadge(ok, okText, badText, title) {
  if (ok == null) return el('span', 'ui-badge ui-badge-off', '-');
  const b = el('span', `ui-badge ${ok ? 'ui-badge-on' : 'cp-badge-bad'}`, ok ? okText : badText);
  if (title) b.title = title;
  return b;
}

export default function CommPlcPanel() {
  const toast = useToast();
  const [rows, setRows] = useState([]);
  const [online, setOnline] = useState(null);
  const [source, setSource] = useState({ code: null, message: null });   // 목록 출처(PLC_API) — 2026-11-28
  const [loading, setLoading] = useState(false);
  const [results, setResults] = useState({});   // plc_id → 테스트 결과 | 'testing'
  const [bulk, setBulk] = useState(false);

  const load = useStableCallback(async () => {
    setLoading(true);
    try {
      const d = await mstPlcFacilityApi.commList();
      setRows(d?.rows ?? []);
      setOnline(Boolean(d?.gatewayOnline));
      setSource({ code: d?.source ?? null, message: d?.sourceMessage ?? null });
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setLoading(false);
    }
  });

  useEffect(() => { load(); }, [load]);

  const test = useStableCallback(async (row) => {
    setResults((r) => ({ ...r, [row.plc_id]: 'testing' }));
    try {
      const res = await mstPlcFacilityApi.commTest(row.plc_id);
      setResults((r) => ({ ...r, [row.plc_id]: res }));
      return res;
    } catch (e) {
      const res = { ok: false, message: getErrorMessage(e) };
      setResults((r) => ({ ...r, [row.plc_id]: res }));
      return res;
    }
  });

  const testAll = async () => {
    setBulk(true);
    let ok = 0;
    for (const row of rows) {
      // eslint-disable-next-line no-await-in-loop
      const res = await test(row);
      if (res?.ok) ok += 1;
    }
    setBulk(false);
    toast.info(`통신 테스트 완료 — ${rows.length}대 중 ${ok}대 접속 성공`);
  };

  const data = useMemo(() => rows.map((r) => ({ ...r, _test: results[r.plc_id] })), [rows, results]);

  const columns = useMemo(() => [
    { title: 'PLC ID', field: 'plc_id', width: 140, formatter: gridFormatters.bold },
    { title: '이름', field: 'label', widthGrow: 1, minWidth: 130 },
    { title: '종류', field: 'plc_type', width: 110, hozAlign: 'center' },
    { title: 'IP', field: 'ip', width: 140 },
    { title: '포트', field: 'port', width: 70, hozAlign: 'center' },
    {
      title: '사용', field: 'enabled', width: 70, hozAlign: 'center',
      formatter: (cell) => stateBadge(Number(cell.getValue()) === 1, '사용', '미사용'),
    },
    {
      title: '게이트웨이', field: 'gw_ok', width: 110, hozAlign: 'center',
      formatter: (cell) => {
        const r = cell.getRow().getData();
        return stateBadge(r.gw_ok, '연결됨', '끊김', r.gw_message);
      },
    },
    {
      title: '챗봇 PLC', field: 'bot_plcs', widthGrow: 1, minWidth: 120, tooltip: true,
      formatter: (cell) => cell.getValue() || '—',
    },
    {
      title: '포트 통신 테스트', field: '_test', widthGrow: 2, minWidth: 220,
      formatter: (cell) => {
        const t = cell.getValue();
        if (!t) return el('span', 'cp-muted', '테스트 전');
        if (t === 'testing') return el('span', 'cp-muted', '접속 시도 중…');
        const wrap = el('span', 'cp-result');
        wrap.appendChild(stateBadge(t.ok, `성공 ${t.ms ?? 0}ms`, '실패'));
        wrap.appendChild(el('span', 'cp-msg', ` ${t.message ?? ''}`));
        wrap.title = `${t.message ?? ''}${t.tested_at ? ` (${t.tested_at})` : ''}`;
        return wrap;
      },
    },
    {
      title: '', width: 90, hozAlign: 'center', headerSort: false,
      formatter: gridFormatters.actions((row) => [
        { label: '테스트', variant: 'blue', disabled: row._test === 'testing', onClick: test },
      ]),
    },
  ], [test]); // 결과는 data(_test)로 넘겨 표를 다시 만들지 않는다

  return (
    <Panel
      title={`통신 PLC 목록 (tb_plc${source.code ? ` · 출처 ${source.code}` : ''})`}
      count={rows.length}
      actions={(
        <>
          {source.message && <span className="cp-gw is-off" title={source.message}>{source.message}</span>}
          <span className={`cp-gw ${online ? 'is-on' : online === false ? 'is-off' : ''}`}>
            {online == null ? '' : online ? '● 게이트웨이(5050) 응답' : '● 게이트웨이(5050) 응답 없음'}
          </span>
          <div className="pf-push-right">
            <button type="button" className="ui-btn ui-btn-sm" onClick={load} disabled={loading}>
              <IconRefresh size={14} />새로고침
            </button>
            <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" onClick={testAll} disabled={bulk || !rows.length}>
              <IconPlugConnected size={14} />{bulk ? '테스트 중…' : '전체 통신 테스트'}
            </button>
          </div>
        </>
      )}
    >
      <div className="cp-wrap">
        <div className="pf-hint cp-hint">
          · 통신 테스트: 이 서버(서비스 PC)에서 IP:포트로 TCP 접속만 해 보고 끊습니다. PLC 값은 읽지 않고 동작에 영향이 없습니다.<br />
          · 게이트웨이: C# PLC 서버가 최근 90초 안에 그 PLC와 통신했으면 &quot;연결됨&quot;입니다.
          접속을 하나만 받는 포트는 게이트웨이가 붙어 있으면 테스트가 &quot;접속 거부&quot;로 나올 수 있습니다.<br />
          · 챗봇 PLC: PLC·래더 업로드에 같은 코드(PLC ID)로 등록된 PLC. 통신 PLC 등록·수정은 SCADA 쪽 PLC 설정에서 합니다.
        </div>
        <div className="cp-grid">
          <DataGrid columns={columns} data={data} loading={loading} index="plc_id" placeholder="등록된 통신 PLC가 없습니다." />
        </div>
      </div>
    </Panel>
  );
}
