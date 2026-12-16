import { useEffect, useState } from 'react';
import mstFacilityApi from '../../api/bot/mstFacilityApi';

/* 설비 목록은 알람·점검보고서·보전이력·매핑 등 여러 화면이 같은 것을 부른다.
   화면을 옮겨 다닐 때마다 다시 받지 않게 한 번 받은 것을 모듈 안에 들고 있는다.
   설비를 추가·수정하는 화면(설비 관리)은 저장 뒤 refreshFacilities()로 비운다. */
let cache = null;

function loadFacilities() {
  if (!cache) {
    cache = mstFacilityApi.list({ useYn: 'Y' }).catch((e) => {
      cache = null; // 실패한 결과를 붙잡아 두지 않는다 — 다음에 다시 시도
      throw e;
    });
  }
  return cache;
}

/** 다음 사용 때 서버에서 다시 받게 한다. */
export function refreshFacilities() {
  cache = null;
}

/** 사용 중인 설비 목록. [{ fac_code, fac_name, ... }] — 받기 전/실패 시 빈 배열 */
export function useFacilities() {
  const [list, setList] = useState([]);
  useEffect(() => {
    let alive = true;
    loadFacilities().then((data) => alive && setList(data ?? []), () => {});
    return () => { alive = false; };
  }, []);
  return list;
}

/**
 * 설비 드롭다운. 보이는 글자는 원본과 같이 "설비코드 - 설비명".
 *
 * @param emptyLabel 맨 위 빈 값 항목 글자 — 검색 조건이면 '전체', 입력 폼이면 '선택'
 */
export default function FacilitySelect({ value, onChange, emptyLabel = '전체', ...rest }) {
  const facilities = useFacilities();

  return (
    <select value={value ?? ''} onChange={(e) => onChange(e.target.value)} {...rest}>
      <option value="">{emptyLabel}</option>
      {facilities.map((f) => (
        <option key={f.fac_code} value={f.fac_code}>{f.fac_code} - {f.fac_name}</option>
      ))}
      {/* 비활성화된 설비를 쓰는 기존 행을 수정할 때 값이 사라지지 않게 남겨 둔다 */}
      {value && facilities.length > 0 && !facilities.some((f) => f.fac_code === value) && (
        <option value={value}>{value} (미사용 설비)</option>
      )}
    </select>
  );
}
