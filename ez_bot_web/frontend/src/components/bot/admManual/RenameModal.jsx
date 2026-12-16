import { useEffect, useState } from 'react';
import Modal from '../../common/Modal';
import { useToast } from '../../common/Toast';
import admManualApi from '../../../api/bot/admManualApi';
import { getErrorMessage } from '../../../api/bot/botApi';

const PARTS_MANUAL = '부품매뉴얼';
const BAD_CHARS = /[\\/:*?"<>|]/;

function splitName(name) {
  const s = String(name ?? '');
  const i = s.lastIndexOf('.');
  return i > 0 ? [s.slice(0, i), s.slice(i)] : [s, ''];
}

/**
 * 문서 이름 바꾸기 (2026-12-15).
 * 확장자는 바꿀 수 없다(보기·미리보기가 확장자로 정해진다). 실제 파일과 챗봇 학습 내용은 그대로이고 이름만 바뀐다.
 * 부품매뉴얼은 "분류_모델명_종류" 형식이어야 PLC 진단에서 I/O도면 부품과 연결된다 — 그 안내를 같이 보여준다.
 *
 * @param file      바꿀 행 { id, filename, doc_type, category } — null이면 닫힘
 * @param onRenamed 바꾼 뒤 목록을 다시 받게 한다
 */
export default function RenameModal({ file, onClose, onRenamed }) {
  const toast = useToast();
  const [stem, setStem] = useState('');
  const [busy, setBusy] = useState(false);
  const [, ext] = splitName(file?.filename);
  const isParts = file?.doc_type === PARTS_MANUAL;

  useEffect(() => {
    if (file) setStem(splitName(file.filename)[0]);
  }, [file]);

  const trimmed = stem.trim();
  const badChar = BAD_CHARS.test(trimmed);
  // 부품매뉴얼 형식 확인 — 첫 칸이 분류와 같고 모델명 칸이 있어야 진단에 연결된다
  const segs = trimmed.split('_').map((x) => x.trim()).filter(Boolean);
  const partsOk = !isParts || !file?.category || (segs.length >= 2 && segs[0] === file.category);

  const save = async () => {
    if (!trimmed) { toast.info('파일 이름을 입력해주세요.'); return; }
    if (badChar) { toast.info('파일 이름에 \\ / : * ? " < > | 는 쓸 수 없습니다.'); return; }
    setBusy(true);
    try {
      const r = await admManualApi.rename(file.id, trimmed);
      if (r?.error) { toast.error(r.error); return; }
      toast.success(r?.message || '이름을 바꿨습니다.');
      onRenamed?.();
      onClose?.();
    } catch (e) {
      toast.error(`이름 변경 실패: ${getErrorMessage(e)}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={Boolean(file)}
      title="문서 이름 변경"
      onClose={onClose}
      busy={busy}
      width={520}
      footer={(
        <>
          <button type="button" className="ui-btn" onClick={onClose} disabled={busy}>취소</button>
          <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={busy || !trimmed || badChar}>
            {busy ? '저장 중…' : '저장'}
          </button>
        </>
      )}
    >
      <div style={st.row}>
        <input
          type="text"
          value={stem}
          maxLength={240}
          autoFocus
          onChange={(e) => setStem(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !busy) save(); }}
          style={st.input}
        />
        {ext && <span style={st.ext}>{ext}</span>}
      </div>
      {badChar && <div style={st.warn}>\ / : * ? &quot; &lt; &gt; | 는 쓸 수 없습니다.</div>}
      <div style={st.hint}>
        지금 이름: {file?.filename}<br />
        확장자는 바뀌지 않습니다. 실제 파일과 챗봇 학습 내용은 그대로이고 이름만 바뀝니다.
      </div>
      {isParts && (
        <div style={st.box}>
          <b>부품매뉴얼 이름 형식: 분류_모델명_종류</b> (예: {file?.category || '온도조절계'}_UT35A_매뉴얼)<br />
          · 분류: 이 문서의 분류{file?.category ? ` "${file.category}"` : ''}와 같게<br />
          · 모델명: 도면에 적힌 부품 모델명 — 밑줄(_) 없이, 하이픈·공백은 괜찮습니다<br />
          · 종류: 매뉴얼·카탈로그 등 구분용(생략 가능)<br />
          이 형식이어야 PLC 진단에서 I/O도면 부품과 연결되어 조치 내용이 붙습니다.
          {!partsOk && trimmed && <div style={st.warn}>지금 이름은 형식과 맞지 않아 진단에 연결되지 않습니다.</div>}
        </div>
      )}
    </Modal>
  );
}

const st = {
  row: { display: 'flex', alignItems: 'center', gap: 6 },
  input: { flex: 1, minWidth: 0 },
  ext: { color: '#475569', fontWeight: 600 },
  hint: { marginTop: 8, fontSize: 12, color: '#64748b', lineHeight: 1.6 },
  box: { marginTop: 10, padding: '8px 10px', border: '1px solid #e2e8f0', borderRadius: 6, fontSize: 12, lineHeight: 1.7, color: '#334155' },
  warn: { marginTop: 4, fontSize: 12, color: '#b91c1c' },
};
