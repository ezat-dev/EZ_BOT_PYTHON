import { useEffect, useState } from 'react';
import sysBaseDataApi from '../../../api/bot/sysBaseDataApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import Modal from '../../common/Modal';
import { useToast } from '../../common/Toast';
import { useConfirm } from '../../common/ConfirmDialog';

/**
 * 기준데이터관리 › 컬럼 관리 (2026-12-03) — 예시 MES 표에 컬럼 추가 / 설명 변경 / 삭제.
 * 예: 메시벨트로 패턴(mesh_mst_pattern)에 "소입 6존 온도" 추가. 형식은 목록에서만 고른다(서버가 다시 검사).
 * 새 컬럼을 챗봇에서 쓰려면 MES↔챗봇 연동에서 매핑을 추가해야 한다.
 */
const TYPES = [
  ['DOUBLE', '실수 (온도·CP 등)'], ['DECIMAL', '고정 소수 (자릿수 지정)'], ['INT', '정수'], ['BIGINT', '큰 정수'],
  ['VARCHAR', '글자 (길이 지정)'], ['CHAR', '고정 글자 (Y/N 등)'], ['TEXT', '긴 글'], ['DATE', '날짜'], ['DATETIME', '날짜+시각'],
];
const EMPTY = { name: '', type: 'DOUBLE', length: 100, precision: 10, scale: 2, nullable: true, default: '', comment: '', after: '' };

export default function ColumnManagerModal({ open, schema, table, info, onClose, onChanged }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [form, setForm] = useState(EMPTY);
  const [comments, setComments] = useState({});
  const [busy, setBusy] = useState(false);
  const cols = info?.columns ?? [];

  useEffect(() => {
    if (!open) return;
    setForm({ ...EMPTY, after: cols.length ? cols[cols.length - 1].name : '' });
    setComments(Object.fromEntries(cols.map((c) => [c.name, c.comment || ''])));
  }, [open, info]); // eslint-disable-line react-hooks/exhaustive-deps

  const set = (k) => (e) => {
    const v = e.target.type === 'checkbox' ? e.target.checked : e.target.value;
    setForm((f) => ({ ...f, [k]: k === 'nullable' ? !v : v }));
  };

  const add = async () => {
    setBusy(true);
    try {
      const column = {
        name: form.name.trim(), type: form.type, nullable: form.nullable,
        default: form.default, comment: form.comment.trim(), after: form.after,
      };
      if (form.type === 'VARCHAR' || form.type === 'CHAR') column.length = Number(form.length);
      if (form.type === 'DECIMAL') { column.precision = Number(form.precision); column.scale = Number(form.scale); }
      await sysBaseDataApi.columnAdd({ schema, table, column });
      toast.success(`컬럼 ${column.name}을(를) 추가했습니다. 챗봇에서 쓰려면 MES↔챗봇 연동에서 매핑하세요.`);
      onChanged?.();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const saveComment = async (name) => {
    setBusy(true);
    try {
      await sysBaseDataApi.columnComment({ schema, table, column: name, comment: comments[name] });
      toast.success(`${name} 설명을 바꿨습니다.`);
      onChanged?.();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const drop = async (c) => {
    const ok = await confirm({
      title: '컬럼 삭제',
      message: `${table}.${c.name} (${c.comment || '설명 없음'}) 컬럼을 지웁니다. 이 컬럼의 값이 모든 행에서 함께 지워지고 되돌릴 수 없습니다. 챗봇 매핑에 쓰이고 있었다면 동기화가 실패할 수 있습니다.`,
      confirmText: '삭제',
      danger: true,
    });
    if (!ok) return;
    setBusy(true);
    try {
      await sysBaseDataApi.columnDrop({ schema, table, column: c.name });
      toast.success(`${c.name} 컬럼을 지웠습니다.`);
      onChanged?.();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const needLen = form.type === 'VARCHAR' || form.type === 'CHAR';
  return (
    <Modal
      open={open}
      title={`${table} — 컬럼 관리`}
      onClose={onClose}
      width={900}
      busy={busy}
      footer={<button type="button" className="ui-btn" onClick={onClose}>닫기</button>}
    >
      <div className="bd-colmgr">
        <div className="bd-colmgr-list">
          <table className="ui-grid-table bd-colmgr-table">
            <colgroup>
              <col style={{ width: 150 }} /><col style={{ width: 120 }} /><col style={{ width: 48 }} />
              <col style={{ width: 90 }} /><col /><col style={{ width: 156 }} />
            </colgroup>
            <thead><tr><th>컬럼</th><th>형식</th><th>필수</th><th>기본값</th><th>설명</th><th>관리</th></tr></thead>
            <tbody>
              {cols.map((c) => (
                <tr key={c.name}>
                  <td className="bd-mono">{c.pk ? <b>{c.name}</b> : c.name}</td>
                  <td className="bd-mono">{c.columnType}</td>
                  <td style={{ textAlign: 'center' }}>{c.nullable ? '' : '필수'}</td>
                  <td className="bd-mono">{c.default ?? ''}</td>
                  <td>
                    <input
                      type="text"
                      className="bd-colmgr-input"
                      value={comments[c.name] ?? ''}
                      maxLength={200}
                      onChange={(e) => setComments((m) => ({ ...m, [c.name]: e.target.value }))}
                    />
                  </td>
                  <td style={{ whiteSpace: 'nowrap' }}>
                    <button
                      type="button"
                      className="ui-btn ui-btn-sm"
                      disabled={busy || (comments[c.name] ?? '') === (c.comment || '')}
                      onClick={() => saveComment(c.name)}
                    >
                      설명 저장
                    </button>{' '}
                    {!c.pk && !c.autoInc && (
                      <button type="button" className="ui-btn ui-btn-sm" disabled={busy} onClick={() => drop(c)}>삭제</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="bd-colmgr-add">
          <div className="bd-colmgr-h">컬럼 추가</div>
          <div className="bd-colmgr-form">
            <label>이름 (영문 소문자·숫자·_)
              <input type="text" value={form.name} onChange={set('name')} placeholder="예: quench_z6_temp" maxLength={64} />
            </label>
            <label>설명
              <input type="text" value={form.comment} onChange={set('comment')} placeholder="예: 소입 6존 온도 (℃)" maxLength={200} />
            </label>
            <label>형식
              <select value={form.type} onChange={set('type')}>
                {TYPES.map(([v, l]) => <option key={v} value={v}>{v} — {l}</option>)}
              </select>
            </label>
            {needLen && (
              <label>길이
                <input type="number" min={1} max={form.type === 'CHAR' ? 50 : 2000} value={form.length} onChange={set('length')} />
              </label>
            )}
            {form.type === 'DECIMAL' && (
              <>
                <label>전체 자릿수<input type="number" min={1} max={30} value={form.precision} onChange={set('precision')} /></label>
                <label>소수 자릿수<input type="number" min={0} max={10} value={form.scale} onChange={set('scale')} /></label>
              </>
            )}
            <label>기본값
              <input type="text" value={form.default} onChange={set('default')} placeholder="비우면 없음" />
            </label>
            <label>위치 (이 컬럼 뒤에)
              <select value={form.after} onChange={set('after')}>
                <option value="">맨 뒤</option>
                {cols.map((c) => <option key={c.name} value={c.name}>{c.name}{c.comment ? ` (${c.comment})` : ''}</option>)}
              </select>
            </label>
            <label className="bd-colmgr-check">
              <input type="checkbox" checked={!form.nullable} onChange={set('nullable')} />필수 (비울 수 없음)
            </label>
          </div>
          <div className="bd-colmgr-actions">
            <span className="bd-colmgr-note">새 컬럼을 챗봇에서 쓰려면 MES↔챗봇 연동에서 이 표의 매핑을 추가하세요.</span>
            <button
              type="button"
              className="ui-btn ui-btn-primary"
              disabled={busy || !form.name.trim() || !form.comment.trim()}
              onClick={add}
            >
              컬럼 추가
            </button>
          </div>
        </div>
      </div>
    </Modal>
  );
}
