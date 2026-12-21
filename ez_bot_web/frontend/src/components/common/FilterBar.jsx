import { IconSearch } from '@tabler/icons-react';

/**
 * 목록 화면 위 검색 조건 줄. ez_bot의 .filter-card(라벨 + 셀렉트/입력칸 + 조회 버튼 + 오른쪽 건수)를 옮긴 것.
 *
 * 값은 화면이 들고 있고(제어 컴포넌트), FilterBar는 그리기만 한다:
 *   const [filters, setFilters] = useState({ facCode: '', useYn: 'Y', searchVal: '' });
 *   <FilterBar fields={FIELDS} values={filters}
 *              onChange={(name, v) => setFilters((f) => ({ ...f, [name]: v }))}
 *              onSearch={load} right={<span>전체 3건</span>} />
 *
 * fields 항목:
 *   { name, label, type: 'text' | 'select' | 'date', options: [{ value, label }], placeholder, width }
 *   { name, label, render: (value, setValue) => <커스텀 입력칸 /> }   // 설비 셀렉트 등
 * intro: 조회 줄 맨 위에 한 줄 전체로 그리는 설명(선택, 2026-12-21 추론모델 화면 — 회색 설명이 잘 안 보여 여기로).
 * 텍스트칸에서 Enter를 치면 onSearch가 불린다. 셀렉트는 바꾸는 즉시 조회하지 않는다(원본과 같다).
 */
export default function FilterBar({ fields, values, onChange, onSearch, right, intro, searchLabel = '조회' }) {
  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.nativeEvent.isComposing) onSearch?.();
  };

  return (
    <div className="ui-filter-bar">
      {intro && <div className="ui-filter-intro">{intro}</div>}
      {fields.map((f) => {
        const value = values[f.name] ?? '';
        const setValue = (v) => onChange(f.name, v);
        const style = f.width ? { width: f.width } : undefined;

        let input;
        if (f.render) {
          input = f.render(value, setValue);
        } else if (f.type === 'select') {
          input = (
            <select value={value} onChange={(e) => setValue(e.target.value)} style={style}>
              {f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          );
        } else {
          input = (
            <input
              type={f.type === 'date' ? 'date' : 'text'}
              value={value}
              placeholder={f.placeholder}
              onChange={(e) => setValue(e.target.value)}
              onKeyDown={handleKeyDown}
              style={style}
            />
          );
        }

        return (
          <div key={f.name} className="ui-filter-item">
            {f.label && <label>{f.label}</label>}
            {input}
          </div>
        );
      })}

      {onSearch && (
        <button type="button" className="ui-btn ui-btn-primary" onClick={onSearch}>
          <IconSearch size={15} />
          {searchLabel}
        </button>
      )}

      {right && <div className="ui-filter-right">{right}</div>}
    </div>
  );
}

/** 사용여부 필터에 공통으로 쓰는 선택지 */
export const USE_YN_OPTIONS = [
  { value: '', label: '전체' },
  { value: 'Y', label: '활성' },
  { value: 'N', label: '비활성' },
];
