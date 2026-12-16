import { useId, useState } from 'react';

/**
 * 타이핑해서 고르는 입력칸(input + datalist) — 원본 매핑 표의 소스/테이블/컬럼 칸.
 *
 * 보이는 글자(text)로 검색하고, 목록에 정확히 있는 값을 고른 순간에만 onSelect(value)를 부른다.
 * 목록에 없는 글자를 치고 나가면(blur) 원래 값으로 되돌린다 — 원본도 오타/엉뚱한 값 저장을 이렇게 막았다.
 *
 * @param options [{ value, text }]
 * @param value   지금 값(options의 value). 목록에 아직 없으면(로딩 전) 값 자체를 보여 준다.
 */
export default function DatalistInput({ options, value, onSelect, placeholder = '입력해서 검색...', className }) {
  const listId = useId();
  const [draft, setDraft] = useState(null); // null이면 편집 중이 아님

  const current = options.find((o) => o.value === value);
  const shown = draft ?? (current ? current.text : (value || ''));

  const handleChange = (e) => {
    const text = e.target.value;
    const matched = options.find((o) => o.text === text);
    if (matched) {
      setDraft(null);
      if (matched.value !== value) onSelect(matched.value);
    } else {
      setDraft(text);
    }
  };

  return (
    <>
      <input
        type="text"
        className={className}
        list={listId}
        placeholder={placeholder}
        value={shown}
        onChange={handleChange}
        onBlur={() => setDraft(null)}
      />
      <datalist id={listId}>
        {options.map((o) => <option key={o.value} value={o.text} />)}
      </datalist>
    </>
  );
}
