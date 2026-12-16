import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { IconPlus, IconRefresh } from '@tabler/icons-react';
import mstUserApi from '../../api/bot/mstUserApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { gridFormatters } from '../../components/common/DataGrid';
import FilterBar, { USE_YN_OPTIONS } from '../../components/common/FilterBar';
import Modal, { FormField, FormGrid } from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import useBotList from '../../hooks/useBotList';
import useStableCallback from '../../hooks/useStableCallback';
import useBulkUseYnToggle from '../../hooks/bot/useBulkUseYnToggle';
import { useBotAuth } from '../../context/BotAuthContext';
import FacilityMultiSelect from '../../components/bot/FacilityMultiSelect';
import { useFacilities } from '../../components/bot/FacilitySelect';
import './MstUserPage.css';

/**
 * 사용자 관리 — ez_bot mst_user.jsp를 옮긴 것(bot_mst_user).
 *
 * 삭제는 없고 활성/비활성 토글만 있다(/save/Q_D).
 * 원본과 다른 점
 *  - 부서 드롭다운: 원본은 응답의 row.user_buso를 읽어 "undefined"만 찍혔다 → 실제 키 user_val_003을 쓴다.
 *  - 일괄 활성화/비활성화: 원본은 함수가 없던 미완성 버튼 → 체크한 행마다 같은 토글 API를 부른다.
 *  - 수정 저장 때 화면에 없는 사용자번호(user_val_001)를 행 값 그대로 실어 보낸다 — 원본은 비워 보내서
 *    수정할 때마다 사용자번호가 지워졌다(UPDATE가 user_val_001도 덮어쓴다).
 *  - 이름(*)이 비어 있으면 저장하지 않는다(원본은 라벨에만 *가 있고 검사가 없었다).
 */

/** 등급코드(user_val_009) → [표시명, 뱃지 클래스]. 저장할 때 등급명(user_val_008)도 이 표시명으로 보낸다. */
const GRADES = [
  { value: '0', label: '방문자', badge: 'ui-badge-off' },
  { value: '1', label: '일반 사용자', badge: 'ui-badge-on' },
  { value: '2', label: '관리자', badge: 'user-badge-admin' },
  { value: '3', label: '메인 관리자', badge: 'user-badge-main-admin' },
];
const DEFAULT_GRADE = GRADES[1];

const EMPTY_FORM = {
  id: null,
  user_val_001: null,
  user_val_002: '',
  user_val_011: '',
  user_val_003: '',
  user_val_004: '',
  user_val_013: '',
  user_val_009: '1',
  user_val_005: '',
  sort_order: '',
  use_yn: 'Y',
  fac_codes: [], // 볼 수 있는 설비(2026-12-07) — 비어 있으면 전체. 메인관리자만 고친다
};

/** 서버의 fac_codes("A,B") → 배열 */
const splitCodes = (v) => (v ? String(v).split(',').map((s) => s.trim()).filter(Boolean) : []);

function gradeFormatter(cell) {
  const g = GRADES.find((x) => x.value === String(cell.getValue() ?? '')) ?? DEFAULT_GRADE;
  const span = document.createElement('span');
  span.className = `ui-badge ${g.badge}`;
  span.textContent = g.label;
  return span;
}

const str = (v) => (v == null ? '' : String(v));

export default function MstUserPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const gridRef = useRef(null);
  const { me } = useBotAuth();
  const isMainAdmin = Boolean(me?.isMainAdmin);
  // 설비가 정해진 사용자(2026-12-07) — 등급은 못 바꾸고, 새 사용자는 일반 사용자 + 내 설비로 만들어진다(서버가 정함)
  const restricted = Boolean(me?.restricted);
  const facilities = useFacilities();

  // 상태 기본값 '활성' — 원본 필터와 같다
  const [filters, setFilters] = useState({ userBuso: '', useYn: 'Y', searchVal: '' });
  const { rows, loading, load } = useBotList(() => mstUserApi.list(filters));
  const [busoList, setBusoList] = useState([]);

  const [modal, setModal] = useState(null); // null | 'add' | 'edit'
  const [form, setForm] = useState(EMPTY_FORM);
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    load();
    mstUserApi.busoList()
      .then((data) => setBusoList((data ?? []).map((r) => r.user_val_003).filter(Boolean)))
      .catch((e) => toast.error(getErrorMessage(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load]);

  // ===== 등록/수정 모달 =====

  const openAdd = () => {
    // 정렬순서 자동 채우기 — 지금 목록의 최댓값 + 1 (처음이면 1부터)
    const maxOrder = rows.reduce((max, r) => {
      const v = parseInt(r.sort_order, 10);
      return Number.isNaN(v) ? max : Math.max(max, v);
    }, 0);
    setForm({ ...EMPTY_FORM, sort_order: String(maxOrder + 1) });
    setErrors({});
    setModal('add');
  };

  const openEdit = useStableCallback((row) => {
    setForm({
      id: row.id,
      user_val_001: row.user_val_001 ?? null,
      user_val_002: str(row.user_val_002),
      user_val_011: str(row.user_val_011),
      user_val_003: str(row.user_val_003),
      user_val_004: str(row.user_val_004),
      user_val_013: str(row.user_val_013),
      user_val_009: str(row.user_val_009) || '1',
      user_val_005: str(row.user_val_005),
      sort_order: str(row.sort_order),
      use_yn: row.use_yn ?? 'Y',
      fac_codes: splitCodes(row.fac_codes),
    });
    setErrors({});
    setModal('edit');
  });

  const setField = (name, value) => {
    setForm((f) => ({ ...f, [name]: value }));
    if (errors[name]) setErrors((e) => ({ ...e, [name]: undefined }));
  };

  const save = async () => {
    if (!form.user_val_002.trim()) {
      setErrors({ user_val_002: '이름을 입력해주세요.' });
      return;
    }
    const grade = GRADES.find((g) => g.value === form.user_val_009) ?? DEFAULT_GRADE;
    const body = {
      user_val_002: form.user_val_002.trim(),
      user_val_011: form.user_val_011.trim(),
      user_val_003: form.user_val_003.trim(),
      user_val_004: form.user_val_004.trim(),
      user_val_013: form.user_val_013.trim(),
      user_val_008: grade.label, // 등급명(한글) — 셀렉트 글자 그대로(원본과 같다)
      user_val_009: grade.value, // 등급코드(0~3) — 권한 판단은 이것으로 한다
      user_val_005: form.user_val_005.trim(),
      sort_order: form.sort_order === '' ? null : form.sort_order,
      // 볼 수 있는 설비 — 메인관리자만 보낸다(서버도 확인). 빈 배열 = 전체
      ...(isMainAdmin ? { fac_codes: form.fac_codes } : {}),
    };
    setSaving(true);
    try {
      const msg = modal === 'add'
        ? await mstUserApi.insert(body)
        : await mstUserApi.update({ ...body, id: form.id, user_val_001: form.user_val_001, use_yn: form.use_yn });
      toast.success(msg);
      setModal(null);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  // ===== 활성/비활성 =====

  const toggleActive = useStableCallback(async (row, useYn) => {
    const label = useYn === 'N' ? '비활성화' : '활성화';
    if (!(await confirm(`${row.user_val_002 ?? ''}\n${label} 하시겠습니까?`))) return;
    try {
      await mstUserApi.remove({ id: row.id, use_yn: useYn });
      toast.success(`${label} 완료`);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });

  const bulkToggle = useBulkUseYnToggle(
    gridRef,
    (row, useYn) => mstUserApi.remove({ id: row.id, use_yn: useYn }),
    load,
  );

  // ===== 표 =====

  // 볼 수 있는 설비 칸 — 메인 관리자(등급 3)·미지정은 "전체"
  const facNameOf = useMemo(() => new Map(facilities.map((f) => [f.fac_code, f.fac_name])), [facilities]);
  const facFormatter = useCallback((cell) => {
    const span = document.createElement('span');
    const codes = splitCodes(cell.getValue());
    span.textContent = String(cell.getData().user_val_009) === '3' || codes.length === 0
      ? '전체'
      : codes.map((c) => facNameOf.get(c) || c).join(', ');
    return span;
  }, [facNameOf]);

  const columns = useMemo(() => [
    { title: 'No', formatter: 'rownum', width: 80, hozAlign: 'center', headerSort: false },
    { title: '사용자번호', field: 'user_val_001', width: 140 },
    { title: '사용자명', field: 'user_val_002', width: 140, formatter: gridFormatters.bold },
    { title: '부서', field: 'user_val_003', width: 120 },
    { title: '직책', field: 'user_val_004', width: 90 },
    { title: '로그인ID', field: 'user_val_011', width: 100 },
    { title: '전화번호', field: 'user_val_013', width: 180 },
    { title: '정렬순서', field: 'sort_order', width: 90, hozAlign: 'center' },
    { title: '등급', field: 'user_val_009', width: 110, hozAlign: 'center', formatter: gradeFormatter },
    { title: '설비', field: 'fac_codes', width: 160, formatter: facFormatter },
    { title: '상태', field: 'use_yn', width: 80, hozAlign: 'center', formatter: gridFormatters.useYn },
    {
      title: '관리',
      width: 180,
      hozAlign: 'center',
      headerSort: false,
      formatter: gridFormatters.actions((row) => [
        { label: '수정', variant: 'blue', onClick: openEdit },
        row.use_yn === 'Y'
          ? { label: '비활성화', variant: 'red', onClick: () => toggleActive(row, 'N') }
          : { label: '활성화', variant: 'blue', onClick: () => toggleActive(row, 'Y') },
      ]),
    },
  ], [openEdit, toggleActive, facFormatter]);

  const filterFields = [
    {
      name: 'userBuso',
      label: '부서',
      type: 'select',
      options: [{ value: '', label: '전체' }, ...busoList.map((b) => ({ value: b, label: b }))],
    },
    { name: 'useYn', label: '상태', type: 'select', options: USE_YN_OPTIONS },
    { name: 'searchVal', label: '검색', placeholder: '이름 · 아이디 · 부서 검색' },
  ];

  return (
    <Page>
      <PageHeader
        desc="bot_mst_user · 사용자 조회 및 관리"
        actions={(
          <>
            <button type="button" className="ui-btn" onClick={load}>
              <IconRefresh size={15} />새로고침
            </button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={openAdd}>
              <IconPlus size={15} />사용자 추가
            </button>
          </>
        )}
      />

      <FilterBar
        fields={filterFields}
        values={filters}
        onChange={(name, v) => setFilters((f) => ({ ...f, [name]: v }))}
        onSearch={load}
        right={<span className="ui-count-badge">전체 {rows.length.toLocaleString()}명</span>}
      />

      <Panel
        title="사용자 목록"
        count={rows.length}
        actions={(
          <>
            <button type="button" className="ui-btn ui-btn-sm ui-btn-outline-red" onClick={() => bulkToggle('N')}>
              일괄 비활성화
            </button>
            <button type="button" className="ui-btn ui-btn-sm ui-btn-outline-blue" onClick={() => bulkToggle('Y')}>
              일괄 활성화
            </button>
          </>
        )}
      >
        <DataGrid
          ref={gridRef}
          columns={columns}
          data={rows}
          loading={loading}
          selectable
          onRowDblClick={openEdit}
        />
      </Panel>

      <Modal
        open={modal !== null}
        title={modal === 'add' ? '사용자 추가' : '사용자 수정'}
        onClose={() => setModal(null)}
        busy={saving}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setModal(null)} disabled={saving}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={saving}>
              {saving ? '저장 중…' : '저장'}
            </button>
          </>
        )}
      >
        <FormGrid>
          <FormField label="이름" required error={errors.user_val_002}>
            <input
              type="text"
              value={form.user_val_002}
              placeholder="홍길동"
              onChange={(e) => setField('user_val_002', e.target.value)}
            />
          </FormField>
          <FormField label="아이디">
            <input
              type="text"
              value={form.user_val_011}
              placeholder="로그인 ID"
              onChange={(e) => setField('user_val_011', e.target.value)}
            />
          </FormField>
        </FormGrid>
        <FormGrid>
          <FormField label="부서">
            <input
              type="text"
              value={form.user_val_003}
              placeholder="예: IT사업부"
              onChange={(e) => setField('user_val_003', e.target.value)}
            />
          </FormField>
          <FormField label="직책">
            <input
              type="text"
              value={form.user_val_004}
              placeholder="예: 선임"
              onChange={(e) => setField('user_val_004', e.target.value)}
            />
          </FormField>
        </FormGrid>
        <FormGrid>
          <FormField label="핸드폰">
            <input
              type="text"
              value={form.user_val_013}
              placeholder="010-0000-0000"
              onChange={(e) => setField('user_val_013', e.target.value)}
            />
          </FormField>
          <FormField label="등급" hint={restricted ? '등급은 메인관리자만 바꿀 수 있습니다. 새 사용자는 일반 사용자로, 내 설비만 보도록 만들어집니다.' : undefined}>
            <select value={form.user_val_009} onChange={(e) => setField('user_val_009', e.target.value)} disabled={restricted}>

              {GRADES.map((g) => <option key={g.value} value={g.value}>{g.label}</option>)}
            </select>
          </FormField>
        </FormGrid>
        <FormField label="비고">
          <input
            type="text"
            value={form.user_val_005}
            placeholder="비고"
            onChange={(e) => setField('user_val_005', e.target.value)}
          />
        </FormField>
        <FormField label="정렬순서">
          <input
            type="number"
            value={form.sort_order}
            placeholder="숫자 입력"
            onChange={(e) => setField('sort_order', e.target.value)}
          />
        </FormField>
        {isMainAdmin && (
          <FormField
            label="볼 수 있는 설비"
            hint={form.user_val_009 === '3'
              ? '메인 관리자는 지정과 상관없이 항상 전체 설비를 봅니다.'
              : '비워 두면 전체 설비를 봅니다. 고르면 챗봇과 관리 화면에서 그 설비만 보입니다.'}
          >
            <FacilityMultiSelect value={form.fac_codes} onChange={(codes) => setField('fac_codes', codes)} />
          </FormField>
        )}
        {modal === 'edit' && (
          <FormField label="사용여부">

            <select value={form.use_yn} onChange={(e) => setField('use_yn', e.target.value)}>
              <option value="Y">활성</option>
              <option value="N">비활성</option>
            </select>
          </FormField>
        )}
      </Modal>
    </Page>
  );
}
