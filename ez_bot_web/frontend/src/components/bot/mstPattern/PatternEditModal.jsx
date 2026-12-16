import { useEffect, useMemo, useState } from 'react';
import mstPatternApi from '../../../api/bot/mstPatternApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import Modal, { FormField, FormGrid, FormSection } from '../../common/Modal';
import { useToast } from '../../common/Toast';

/**
 * 패턴 등록/수정 창.
 *
 * ez_bot 원본 mst_pattern.jsp에는 이 창이 없었다(모달 HTML만 있고 함수가 비어 있었다). 사용 예정이라 새로 만들었다.
 *
 * 패턴값(ptrn_val_001~050)은 칸마다 뜻이 설비별로 다르다 — 패턴 관리 화면 오른쪽의 "패턴 코멘트"
 * (bot_mst_pattern_comment: col_name → 항목명·단위·정렬순서)가 그 정의다. 그래서 고른 설비의 코멘트로
 * 입력칸을 만든다. 코멘트가 하나도 없는 설비면 ez_bot 원본 도메인 주석에 있던 기본 이름으로 전체 칸을 보여 준다.
 * "모든 칸 보기"를 켜면 정의되지 않은 칸까지 50칸을 다 보여 준다(값이 들어 있는 칸은 항상 보인다).
 *
 * @param mode      'add' | 'edit'
 * @param patternId 수정할 패턴 id(edit일 때)
 * @param facList   설비 목록 [{ fac_code, fac_name, fac_no }] — 화면이 이미 받아 둔 것
 * @param onSaved   저장 성공 뒤(목록 다시 읽기 등)
 */

const VAL_KEYS = Array.from({ length: 50 }, (_, i) => `ptrn_val_${String(i + 1).padStart(3, '0')}`);

/** ez_bot 원본 BotMstPattern 도메인 주석의 칸 이름 — 코멘트가 없을 때만 쓴다. */
const DEFAULT_LABELS = {
  ptrn_val_001: '설비코드2', ptrn_val_002: '설비코드3', ptrn_val_003: '설비코드4',
  ptrn_val_004: '작업표준구분', ptrn_val_005: '리포트타입', ptrn_val_006: '준비사항', ptrn_val_007: '작업시간',
  ptrn_val_009: '작업비고1', ptrn_val_010: '작업비고2', ptrn_val_011: '금형비고1', ptrn_val_012: '금형비고2',
  ptrn_val_013: 'NH3', ptrn_val_014: 'CH3OH', ptrn_val_015: '냉각방법',
  ptrn_val_030: '가스설정 1-1', ptrn_val_031: '가스설정 1-2', ptrn_val_032: '가스설정 1-3',
  ptrn_val_033: '가스설정 2-1', ptrn_val_034: '가스설정 2-2', ptrn_val_035: '가스설정 2-3',
  ptrn_val_036: '가스설정 2-4', ptrn_val_037: '가스설정 2-5', ptrn_val_038: '가스설정 2-6',
  ptrn_val_039: '가스설정 2-7', ptrn_val_040: '가스설정 3-1', ptrn_val_041: '가스설정 3-2',
  ptrn_val_042: '가스설정 3-3', ptrn_val_043: '가스설정 4-1', ptrn_val_044: '가스설정 4-2',
  ptrn_val_045: '가스설정 5-1', ptrn_val_046: '가스설정 5-2', ptrn_val_047: '가스설정 5-3',
  ptrn_val_048: '온도설정 1-1',
};

const emptyForm = () => ({
  id: null,
  ptrn_code: '',
  fac_code: '',
  prod_code: '',
  ptrn_note: '',
  use_yn: 'Y',
  ...Object.fromEntries(VAL_KEYS.map((k) => [k, ''])),
});

const str = (v) => (v == null ? '' : String(v));
const orNull = (v) => (String(v ?? '').trim() === '' ? null : String(v).trim());

export default function PatternEditModal({ open, mode, patternId, facList, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState(emptyForm);
  const [errors, setErrors] = useState({});
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [prodList, setProdList] = useState([]);
  const [comments, setComments] = useState([]);
  const [showAll, setShowAll] = useState(false);
  // 불러올 때 값이 있던 칸 — 코멘트에 정의가 없어도 보여 준다(입력 중 값을 지워도 칸이 사라지지 않게 처음 값 기준)
  const [filledKeys, setFilledKeys] = useState(() => new Set());

  // 열 때마다 초기화 — 수정이면 상세를 읽어 채운다
  useEffect(() => {
    if (!open) return undefined;
    let alive = true;
    setErrors({});
    setShowAll(false);
    setForm(emptyForm());
    setFilledKeys(new Set());
    mstPatternApi.prodList().then((d) => alive && setProdList(d ?? []), () => {});
    if (mode === 'edit' && patternId != null) {
      setLoading(true);
      mstPatternApi.detail(patternId)
        .then((d) => {
          if (!alive || !d) return;
          const next = emptyForm();
          Object.keys(next).forEach((k) => { next[k] = str(d[k]); });
          next.id = d.id;
          next.use_yn = d.use_yn || 'Y';
          setForm(next);
          setFilledKeys(new Set(VAL_KEYS.filter((k) => next[k] !== '')));
        })
        .catch((e) => toast.error(getErrorMessage(e)))
        .finally(() => alive && setLoading(false));
    }
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, mode, patternId]);

  // 설비가 정해지면 그 설비의 패턴 코멘트(칸 정의)를 읽는다
  useEffect(() => {
    if (!open || !form.fac_code) {
      setComments([]);
      return undefined;
    }
    let alive = true;
    mstPatternApi.comment.list({ facCode: form.fac_code })
      .then((d) => alive && setComments(d ?? []))
      .catch(() => alive && setComments([]));
    return () => { alive = false; };
  }, [open, form.fac_code]);

  /** 보여 줄 패턴값 칸 — [{ key, label, unit, defined }] */
  const valueFields = useMemo(() => {
    const byKey = new Map(
      comments
        .filter((c) => VAL_KEYS.includes(String(c.col_name ?? '').trim()))
        .map((c) => [String(c.col_name).trim(), c]),
    );
    const hasComments = byKey.size > 0;
    const defined = [...byKey.values()]
      .sort((a, b) => (Number(a.sort_order) || 0) - (Number(b.sort_order) || 0))
      .map((c) => ({ key: String(c.col_name).trim(), label: c.col_comment || c.col_name, unit: c.col_unit, defined: true }));
    const rest = VAL_KEYS
      .filter((k) => !byKey.has(k))
      .filter((k) => showAll || !hasComments || filledKeys.has(k))
      .map((k) => ({ key: k, label: DEFAULT_LABELS[k] || k, unit: '', defined: false }));
    return [...defined, ...rest];
  }, [comments, showAll, filledKeys]);

  const setField = (name, value) => {
    setForm((f) => ({ ...f, [name]: value }));
    if (errors[name]) setErrors((e) => ({ ...e, [name]: undefined }));
  };

  const save = async () => {
    const next = {};
    if (mode === 'add' && !form.ptrn_code.trim()) next.ptrn_code = '패턴코드를 입력해주세요.';
    if (!form.fac_code) next.fac_code = '설비를 선택해주세요.';
    setErrors(next);
    if (Object.keys(next).length) return;

    const body = {
      fac_code: form.fac_code,
      prod_code: orNull(form.prod_code),
      ptrn_note: orNull(form.ptrn_note),
      ...Object.fromEntries(VAL_KEYS.map((k) => [k, orNull(form[k])])),
    };
    setSaving(true);
    try {
      const msg = mode === 'add'
        ? await mstPatternApi.insert({ ...body, ptrn_code: form.ptrn_code.trim() })
        : await mstPatternApi.update({ ...body, id: form.id, use_yn: form.use_yn });
      toast.success(msg);
      onSaved?.();
      onClose();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const hasComments = valueFields.some((f) => f.defined);

  return (
    <Modal
      open={open}
      title={mode === 'add' ? '패턴 추가' : '패턴 수정'}
      width={760}
      onClose={onClose}
      busy={saving}
      footer={(
        <>
          <button type="button" className="ui-btn" onClick={onClose} disabled={saving}>취소</button>
          <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={saving || loading}>
            {saving ? '저장 중…' : '저장'}
          </button>
        </>
      )}
    >
      {loading ? (
        <div className="ptrn-modal-loading">불러오는 중…</div>
      ) : (
        <>
          <FormSection>기본정보</FormSection>
          <FormGrid cols={3}>
            <FormField
              label="패턴코드"
              required={mode === 'add'}
              error={errors.ptrn_code}
              hint={mode === 'edit' ? '패턴코드는 수정할 수 없습니다.' : undefined}
            >
              <input
                type="text"
                value={form.ptrn_code}
                maxLength={50}
                disabled={mode === 'edit'}
                onChange={(e) => setField('ptrn_code', e.target.value)}
              />
            </FormField>
            <FormField label="설비" required error={errors.fac_code}>
              <select value={form.fac_code} onChange={(e) => setField('fac_code', e.target.value)}>
                <option value="">선택</option>
                {facList.map((f) => (
                  <option key={f.fac_code} value={String(f.fac_code)}>
                    {f.fac_name ?? ''}{f.fac_no ? ` (${f.fac_no})` : ''}
                  </option>
                ))}
                {form.fac_code && !facList.some((f) => String(f.fac_code) === form.fac_code) && (
                  <option value={form.fac_code}>{form.fac_code} (미사용 설비)</option>
                )}
              </select>
            </FormField>
            <FormField label="제품">
              <select value={form.prod_code} onChange={(e) => setField('prod_code', e.target.value)}>
                <option value="">선택 안 함</option>
                {prodList.map((p) => (
                  <option key={p.prod_code} value={String(p.prod_code)}>
                    {p.prod_name ?? p.prod_code}{p.prod_no ? ` (${p.prod_no})` : ''}
                  </option>
                ))}
                {form.prod_code && prodList.length > 0 && !prodList.some((p) => String(p.prod_code) === form.prod_code) && (
                  <option value={form.prod_code}>{form.prod_code} (미사용 제품)</option>
                )}
              </select>
            </FormField>
          </FormGrid>
          {mode === 'edit' && (
            <FormGrid cols={3}>
              <FormField label="사용여부">
                <select value={form.use_yn} onChange={(e) => setField('use_yn', e.target.value)}>
                  <option value="Y">활성</option>
                  <option value="N">비활성</option>
                </select>
              </FormField>
            </FormGrid>
          )}

          <FormSection>
            <span className="ptrn-modal-section">
              패턴값
              <span className="ptrn-modal-section-hint">
                {!form.fac_code
                  ? ' — 설비를 고르면 그 설비의 패턴 코멘트로 칸이 정해집니다'
                  : hasComments
                    ? ' — 이 설비의 패턴 코멘트 기준'
                    : ' — 이 설비에 패턴 코멘트가 없어 기본 칸 이름으로 표시합니다'}
              </span>
              {form.fac_code && hasComments && (
                <label className="ptrn-modal-showall">
                  <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />
                  모든 칸 보기
                </label>
              )}
            </span>
          </FormSection>
          {form.fac_code && (
            <div className="ptrn-modal-values">
              {valueFields.map((f) => (
                <FormField key={f.key} label={`${f.label}${f.unit ? ` (${f.unit})` : ''}`} hint={f.defined ? undefined : f.key}>
                  <input
                    type="text"
                    value={form[f.key]}
                    maxLength={50}
                    title={f.key}
                    onChange={(e) => setField(f.key, e.target.value)}
                  />
                </FormField>
              ))}
            </div>
          )}

          <FormSection>특이사항</FormSection>
          <FormField>
            <textarea
              rows={3}
              maxLength={500}
              value={form.ptrn_note}
              onChange={(e) => setField('ptrn_note', e.target.value)}
            />
          </FormField>
        </>
      )}
    </Modal>
  );
}
