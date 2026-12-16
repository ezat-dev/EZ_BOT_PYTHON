/*
 * 챗봇 말풍선 글 표시기 (2026-12-16 사용자 요청 — "말풍선 답변은 모두 PLC 입출력 답변처럼, 띄어쓰기·들여쓰기되게")
 *
 * 답변은 대부분 "일반 글"(줄바꿈 + 앞 공백 들여쓰기, 가끔 <br>·**굵게**)이다. 마크다운으로 그리면 줄바꿈 한 번은
 * 이어 붙고 앞 공백은 사라져 한 덩어리가 된다. 여기서는 줄 단위로 그린다.
 *   · "[관련 신호]" 처럼 [ 로 시작하는 줄, "# 제목" 줄 = 칸 제목(굵게, 위 여백, 밑줄)
 *   · "결론:" 줄 = 굵게 / "■ " 줄 = 소제목
 *   · "· " "- " "* " "1. " 줄 = 목록 (줄이 넘쳐도 글머리 뒤에 맞춰 들여쓰기)
 *   · 앞 공백 수만큼 들여쓰기, 빈 줄 = 간격
 *   · split: 한 줄에 문장이 여러 개면("…다. …요.") 문장마다 줄을 나눈다
 *   · **굵게**, <b>굵게</b>, [글](주소) 링크는 그대로 살린다. 그 밖의 HTML 태그는 글만 남긴다
 */
import { Fragment } from 'react'

const isHeader = (t) => /^\[[^\]]+\]/.test(t) && !/^\[(막음|맞음|확인|이상| - )\]/.test(t)
const BULLET = /^(?:[·•\-*]|\d{1,2}[.)])\s/

/** <br>·<b>·<p> 를 줄바꿈·굵게로, 나머지 태그는 지운다 */
function normalize(text) {
  return String(text || '')
    .replace(/\r/g, '')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/p>\s*<p[^>]*>/gi, '\n\n')
    .replace(/<\/?(b|strong)>/gi, '**')
    .replace(/<\/?(?!a\b)[a-z][^>]*>/gi, '')
    .replace(/&nbsp;/g, ' ').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&')
}

/** 한 줄 안 문장 나누기 — "다." "요." "니다." 뒤 공백에서만 (숫자 3.5, 주소 M1.2 는 그대로) */
function splitSentences(line) {
  const indent = line.match(/^\s*/)[0]
  const body = line.slice(indent.length)
  if (body.length < 40 || BULLET.test(body) || isHeader(body)) return [line]
  const parts = body.split(/(?<=[다요죠까][.!?])\s+(?=\S)/)
  return parts.length > 1 ? parts.map((p) => indent + p) : [line]
}

/** **굵게** · [글](주소) · <a href> */
function inline(t, key) {
  const out = []
  const re = /\*\*([^*]+)\*\*|\[([^\]]+)\]\((https?:[^)\s]+)\)|<a\s[^>]*href="([^"]+)"[^>]*>(.*?)<\/a>/gi
  let last = 0, m, n = 0
  while ((m = re.exec(t))) {
    if (m.index > last) out.push(t.slice(last, m.index))
    if (m[1] !== undefined) out.push(<b key={`${key}-${n++}`}>{m[1]}</b>)
    else {
      const href = m[3] || m[4], label = m[2] || m[5]
      out.push(<a key={`${key}-${n++}`} href={href} target="_blank" rel="noopener noreferrer">{label}</a>)
    }
    last = re.lastIndex
  }
  if (last < t.length) out.push(t.slice(last))
  return out.map((x, i) => (typeof x === 'string' ? <Fragment key={`${key}-t${i}`}>{x.replace(/\*\*/g, '')}</Fragment> : x))
}

export default function BotText({ text, split = true }) {
  let lines = normalize(text).split('\n')
  if (split) lines = lines.flatMap(splitSentences)
  // 앞뒤 빈 줄, 연달은 빈 줄 정리
  while (lines.length && !lines[0].trim()) lines.shift()
  while (lines.length && !lines[lines.length - 1].trim()) lines.pop()
  lines = lines.filter((l, i) => l.trim() || (lines[i - 1] || '').trim())
  return (
    <div style={s.wrap}>
      {lines.map((raw, i) => {
        if (!raw.trim()) return <div key={i} style={s.gap} />
        const indent = raw.replace(/\t/g, '  ').match(/^\s*/)[0].length
        let t = raw.trim().replace(/(\S) {2,}(?=\S)/g, '$1 ')
        const pad = `${indent * 7}px`
        const md = /^#{1,6}\s+(.*)$/.exec(t)
        if (md) t = md[1]
        if (md || isHeader(t)) return <div key={i} style={{ ...s.header, ...(i === 0 ? { marginTop: 0 } : {}) }}>{inline(t.replace(/\*\*/g, ''), i)}</div>
        if (/^결론\s*:/.test(t)) return <div key={i} style={s.conclusion}>{inline(t, i)}</div>
        if (/^■\s/.test(t)) return <div key={i} style={{ ...s.sub, paddingLeft: pad }}>{inline(t, i)}</div>
        const b = BULLET.exec(t)
        if (b) {
          const mark = /^[-*•]/.test(b[0]) ? '·' : b[0].trim()
          return (
            <div key={i} style={{ ...s.item, paddingLeft: pad }}>
              <span style={s.mark}>{mark}</span><span style={s.itemText}>{inline(t.slice(b[0].length), i)}</span>
            </div>
          )
        }
        const blocked = /^\[막음\]/.test(t)
        return <div key={i} style={{ ...s.line, paddingLeft: pad, ...(blocked ? s.blocked : {}) }}>{inline(t, i)}</div>
      })}
    </div>
  )
}

const s = {
  wrap: { fontSize: '13.5px', lineHeight: 1.65, color: '#1f2937', wordBreak: 'keep-all', overflowWrap: 'anywhere' },
  gap: { height: '6px' },
  header: { marginTop: '8px', paddingBottom: '2px', borderBottom: '1px solid #e5e7eb', fontWeight: 700, color: '#111' },
  conclusion: { fontWeight: 700, color: '#111', fontSize: '14px' },
  sub: { fontWeight: 600, color: '#111', marginTop: '2px' },
  item: { display: 'flex', gap: '6px' },
  mark: { flex: '0 0 auto', minWidth: '0.8em', color: '#555' },
  itemText: { flex: '1 1 auto', minWidth: 0 },
  line: {},
  blocked: { fontWeight: 600, color: '#111' },
}
