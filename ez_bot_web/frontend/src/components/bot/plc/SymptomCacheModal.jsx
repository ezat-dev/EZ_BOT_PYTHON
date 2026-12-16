import { useCallback, useEffect, useState } from 'react';
import plcApi from '../../../api/bot/plcApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import { useToast } from '../../common/Toast';
import { useConfirm } from '../../common/ConfirmDialog';
import Modal from '../../common/Modal';

/**
 * 이상현상(래더 진단) 설명 관리 — 챗봇 "PLC 입출력" 진단이 저장해 둔 설명(bot_adm_plc_symptom_cache)을 보고·고치고·지운다.
 *
 *  - 행 하나 = 출력(렁) 하나 + "불일치 조건 조합". 같은 명령이어도 꺼져 있는 주소 조합이 다르면 행이 따로 생긴다.
 *  - 챗봇은 DB에 있으면 이 설명을, 없으면 LLM으로 만들어 저장한다. 판정 근거 목록은 설명과 별개로 항상 같이 보인다.
 *  - 직접 고쳐 저장하면 출처가 "관리자"가 되어 LLM이 덮어쓰지 않는다 — 공정 지식(원인·조치)을 넣는 곳이다.
 *  - 래더를 다시 올리면 출력이 새로 만들어져 옛 설명은 쓰이지 않는다(업로드·다시 파싱 때 자동으로 지운다).
 *    "출력 없음" 표시는 그 사이에 남은 행이다 — [없어진 출력 정리]로 지운다.
 */
export default function SymptomCacheModal({ open, onClose, plcId, device }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [scopeAll, setScopeAll] = useState(false);       // false: 이 디바이스만, true: PLC 전체
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [edit, setEdit] = useState({});                   // id → 고치는 중인 설명
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    if (!plcId) return;
    setLoading(true);
    plcApi.symptomList(plcId, scopeAll ? undefined : device)
      .then((d) => setRows(d ?? []))
      .catch((e) => toast.error(getErrorMessage(e)))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [plcId, device, scopeAll]);

  useEffect(() => {
    if (open) {
      setEdit({});
      load();
    }
  }, [open, load]);

  const run = async (fn, okMsg) => {
    setBusy(true);
    try {
      const r = await fn();
      toast.success(typeof okMsg === 'function' ? okMsg(r) : okMsg);
      load();
      return true;
    } catch (e) {
      toast.error(getErrorMessage(e));
      return false;
    } finally {
      setBusy(false);
    }
  };

  const save = async (row) => {
    const ok = await run(() => plcApi.symptomSave(plcId, row.id, edit[row.id] ?? ''), '저장했습니다. 이 설명은 이제 LLM이 덮어쓰지 않습니다.');
    if (ok) setEdit((m) => { const n = { ...m }; delete n[row.id]; return n; });
  };

  const removeOne = async (row) => {
    if (!(await confirm({ message: `${row.device} 설명 하나를 지울까요? 다음에 같은 현상이 나오면 LLM이 새로 만듭니다.`, danger: true }))) return;
    run(() => plcApi.symptomDelete(plcId, 'one', { id: row.id }), '지웠습니다.');
  };

  const removeScope = async (scope) => {
    const msg = {
      device: `${device}의 설명을 모두 지울까요?`,
      orphans: '래더가 바뀌어 없어진 출력의 설명을 지울까요?',
      all: '이 PLC의 이상현상 설명을 모두 지울까요? 관리자가 고친 설명도 지워집니다.',
    }[scope];
    if (!(await confirm({ message: msg, danger: true }))) return;
    run(() => plcApi.symptomDelete(plcId, scope, { device }), (n) => `${n ?? 0}건을 지웠습니다.`);
  };

  const orphanCount = rows.filter((r) => Number(r.output_exists) === 0).length;

  return (
    <Modal open={open} onClose={onClose} busy={busy} width={1100}
           title={`이상현상 설명 — ${scopeAll ? 'PLC 전체' : device}`}
           footer={(
             <>
               {!scopeAll && device && (
                 <button type="button" className="ui-btn ui-btn-danger" disabled={busy || rows.length === 0}
                         onClick={() => removeScope('device')}>이 디바이스 전부 삭제</button>
               )}
               <button type="button" className="ui-btn" disabled={busy} onClick={() => removeScope('orphans')}
                       title="래더를 다시 올려 없어진 출력의 설명만 지웁니다">없어진 출력 정리{orphanCount ? ` (${orphanCount})` : ''}</button>
               {scopeAll && (
                 <button type="button" className="ui-btn ui-btn-danger" disabled={busy || rows.length === 0}
                         onClick={() => removeScope('all')}>PLC 전체 삭제</button>
               )}
               <button type="button" className="ui-btn" onClick={onClose} disabled={busy}>닫기</button>
             </>
           )}>
      <div style={st.guide}>
        챗봇이 래더 진단 때 저장한 설명입니다. 같은 명령이어도 <b>꺼져 있는 주소 조합</b>이 다르면 행이 따로 생깁니다.
        설명을 고쳐 저장하면 출처가 <b>관리자</b>가 되어 LLM이 덮어쓰지 않습니다 — 원인·조치 같은 공정 지식을 넣으세요.
        판정 근거 목록은 설명과 별개로 챗봇 답변에 항상 같이 나옵니다.
      </div>
      <div style={st.bar}>
        <label style={st.check}>
          <input type="checkbox" checked={scopeAll} onChange={(e) => setScopeAll(e.target.checked)} /> PLC 전체 보기
        </label>
        <span style={st.muted}>{loading ? '불러오는 중…' : `${rows.length}건`}</span>
      </div>

      {rows.length === 0 && !loading ? (
        <div style={st.empty}>저장된 설명이 없습니다. 챗봇에서 이 디바이스를 진단하면 생깁니다.</div>
      ) : (
        <div style={st.list}>
          {rows.map((r) => {
            const editing = edit[r.id] !== undefined;
            const orphan = Number(r.output_exists) === 0;
            return (
              <div key={r.id} style={{ ...st.row, ...(orphan ? st.rowOrphan : null) }}>
                <div style={st.head}>
                  <b>{r.device}</b>
                  <span style={st.badge}>{r.control_type}</span>
                  <span style={r.source === 'ADMIN' ? st.badgeAdmin : st.badge}>{r.source === 'ADMIN' ? '관리자 수정' : 'LLM'}</span>
                  {orphan && <span style={st.badgeWarn}>출력 없음(래더 변경)</span>}
                  <span style={st.muted}>사용 {r.hit_count ?? 0}회 · {r.updated_at || r.created_at}</span>
                </div>
                <div style={st.state} title="불일치 조건 조합 — 이 조합일 때 이 설명이 쓰입니다">불일치 조합: {r.state_key}</div>
                {r.facts && <details style={st.facts}><summary>판정 근거(LLM에 준 내용)</summary><pre style={st.pre}>{r.facts}</pre></details>}
                {editing ? (
                  <>
                    <textarea style={st.textarea} value={edit[r.id]} maxLength={1000} autoFocus
                              onChange={(e) => setEdit((m) => ({ ...m, [r.id]: e.target.value }))} />
                    <div style={st.actions}>
                      <button type="button" className="ui-btn ui-btn-sm" disabled={busy}
                              onClick={() => setEdit((m) => { const n = { ...m }; delete n[r.id]; return n; })}>취소</button>
                      <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" disabled={busy} onClick={() => save(r)}>저장</button>
                    </div>
                  </>
                ) : (
                  <>
                    <div style={st.answer}>{r.answer}</div>
                    <div style={st.actions}>
                      <button type="button" className="ui-btn ui-btn-sm" disabled={busy}
                              onClick={() => setEdit((m) => ({ ...m, [r.id]: r.answer ?? '' }))}>고치기</button>
                      <button type="button" className="ui-btn ui-btn-sm ui-btn-danger" disabled={busy} onClick={() => removeOne(r)}>삭제</button>
                    </div>
                  </>
                )}
              </div>
            );
          })}
        </div>
      )}
    </Modal>
  );
}

const st = {
  guide: { fontSize: 12, color: '#475569', background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: 6, padding: '8px 10px', marginBottom: 8, lineHeight: 1.6 },
  bar: { display: 'flex', alignItems: 'center', gap: 12, marginBottom: 8 },
  check: { fontSize: 13, display: 'flex', alignItems: 'center', gap: 4, cursor: 'pointer' },
  muted: { fontSize: 12, color: '#94a3b8' },
  empty: { padding: 24, textAlign: 'center', color: '#94a3b8', fontSize: 13 },
  list: { display: 'flex', flexDirection: 'column', gap: 8, maxHeight: '60vh', overflow: 'auto' },
  row: { border: '1px solid #e2e8f0', borderRadius: 8, padding: '8px 10px', background: '#fff' },
  rowOrphan: { background: '#fffbeb', borderColor: '#fcd34d' },
  head: { display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', fontSize: 13 },
  badge: { fontSize: 11, padding: '1px 6px', borderRadius: 8, background: '#eef2f7', color: '#475569' },
  badgeAdmin: { fontSize: 11, padding: '1px 6px', borderRadius: 8, background: 'rgba(124,58,237,.1)', color: '#6d28d9' },
  badgeWarn: { fontSize: 11, padding: '1px 6px', borderRadius: 8, background: 'rgba(245,158,11,.14)', color: '#b45309' },
  state: { fontSize: 12, color: '#64748b', marginTop: 4, fontFamily: "'D2Coding', Consolas, monospace", wordBreak: 'break-all' },
  facts: { fontSize: 12, color: '#64748b', marginTop: 4 },
  pre: { whiteSpace: 'pre-wrap', margin: '4px 0 0', fontSize: 12 },
  answer: { fontSize: 13, color: '#1f2937', marginTop: 6, whiteSpace: 'pre-wrap', lineHeight: 1.6 },
  textarea: { width: '100%', minHeight: 80, marginTop: 6, fontSize: 13, padding: 6, boxSizing: 'border-box' },
  actions: { display: 'flex', justifyContent: 'flex-end', gap: 6, marginTop: 6 },
};
