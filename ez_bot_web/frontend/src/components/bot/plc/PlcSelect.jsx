import { useEffect, useState } from 'react';
import plcApi from '../../../api/bot/plcApi';

const STORAGE_KEY = 'bot_plc_selected';

/** 마지막으로 고른 PLC id — 화면을 옮겨 다녀도 같은 PLC를 보게 한다 */
export function readSelectedPlc() {
  try {
    const v = localStorage.getItem(STORAGE_KEY);
    return v ? Number(v) : null;
  } catch {
    return null;
  }
}

export function rememberSelectedPlc(id) {
  try {
    if (id) localStorage.setItem(STORAGE_KEY, String(id));
  } catch {
    // 저장 못 해도 선택 자체는 동작한다
  }
}

/** 사용 중인 PLC 목록 */
export function usePlcList(reloadKey = 0) {
  const [list, setList] = useState([]);
  const [loaded, setLoaded] = useState(false);
  useEffect(() => {
    let alive = true;
    plcApi.list({ useYn: 'Y' })
      .then((d) => alive && setList(d ?? []))
      .catch(() => alive && setList([]))
      .finally(() => alive && setLoaded(true));
    return () => { alive = false; };
  }, [reloadKey]);
  return { list, loaded };
}

/**
 * PLC 드롭다운. 값이 비어 있으면 마지막으로 고른 PLC(없으면 첫 PLC)를 골라 onChange로 알려 준다.
 */
export default function PlcSelect({ value, onChange, reloadKey, ...rest }) {
  const { list, loaded } = usePlcList(reloadKey);

  useEffect(() => {
    if (!loaded || list.length === 0) return;
    if (value && list.some((p) => p.id === value)) return;
    const remembered = readSelectedPlc();
    const pick = list.find((p) => p.id === remembered) ?? list[0];
    onChange(pick.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded, list, value]);

  return (
    <select
      value={value ?? ''}
      onChange={(e) => {
        const id = e.target.value ? Number(e.target.value) : null;
        rememberSelectedPlc(id);
        onChange(id);
      }}
      {...rest}
    >
      {list.length === 0 && <option value="">{loaded ? '등록된 PLC 없음' : '불러오는 중…'}</option>}
      {list.map((p) => (
        <option key={p.id} value={p.id}>{p.plc_name} ({p.plc_code})</option>
      ))}
    </select>
  );
}
