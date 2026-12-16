import { useMemo, useState } from 'react';
import { IconX } from '@tabler/icons-react';
import { useFacilities } from './FacilitySelect';
import './FacilityMultiSelect.css';

/**
 * 설비 여러 개 고르기 — 위에 고른 설비(고른 순서대로, ×로 빼기), 아래에 검색 + 체크 목록.
 *
 * @param value    고른 설비 코드 배열(순서 = 고른 순서)
 * @param onChange (codes) => void
 */
export default function FacilityMultiSelect({ value = [], onChange }) {
  const facilities = useFacilities();
  const [q, setQ] = useState('');

  const nameOf = useMemo(() => {
    const m = new Map(facilities.map((f) => [f.fac_code, f.fac_name]));
    return (code) => m.get(code);
  }, [facilities]);

  const shown = useMemo(() => {
    const k = q.trim().toLowerCase();
    if (!k) return facilities;
    return facilities.filter((f) => f.fac_code.toLowerCase().includes(k) || (f.fac_name ?? '').toLowerCase().includes(k));
  }, [facilities, q]);

  const toggle = (code) => onChange(value.includes(code) ? value.filter((c) => c !== code) : [...value, code]);

  return (
    <div className="fms">
      <div className="fms-chips">
        {value.length === 0 && <span className="fms-none">연결된 설비 없음</span>}
        {value.map((code) => {
          const name = nameOf(code);
          return (
            <span key={code} className={`fms-chip${facilities.length && !name ? ' is-unused' : ''}`}>
              <b>{code}</b>{name ? ` ${name}` : facilities.length ? ' (미사용 설비)' : ''}
              <button type="button" aria-label={`${code} 빼기`} onClick={() => toggle(code)}><IconX size={12} /></button>
            </span>
          );
        })}
      </div>
      <input type="text" className="fms-search" value={q} placeholder="설비 코드·이름 검색" onChange={(e) => setQ(e.target.value)} />
      <div className="fms-list">
        {shown.length === 0 && <div className="fms-empty">{facilities.length ? '검색 결과가 없습니다' : '설비 목록을 불러오는 중…'}</div>}
        {shown.map((f) => (
          <label key={f.fac_code} className={`fms-item${value.includes(f.fac_code) ? ' is-on' : ''}`}>
            <input type="checkbox" checked={value.includes(f.fac_code)} onChange={() => toggle(f.fac_code)} />
            <span className="fms-code">{f.fac_code}</span>
            <span className="fms-name">{f.fac_name}</span>
          </label>
        ))}
      </div>
    </div>
  );
}
