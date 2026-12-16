/*
 * PLC 답변 글 표시기 (2026-12-15) — 2026-12-16 부터 모든 말풍선이 쓰는 BotText 와 같은 규칙.
 * PLC 답변은 서버가 줄을 이미 나눠 보내므로 문장 나누기(split)는 하지 않는다.
 */
import BotText from '../BotText'

export default function PlcText({ text }) {
  return <BotText text={text} split={false} />
}
