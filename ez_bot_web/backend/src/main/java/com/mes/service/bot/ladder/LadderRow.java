package com.mes.service.bot.ladder;

/**
 * 래더 instruction-list CSV 한 줄(GX Works "Step No. / Line Statement / Instruction / I/O(Device)").
 *
 * <ul>
 *   <li>lineStmt만 있고 instr가 비면 줄 설명(섹션 제목)이다.</li>
 *   <li>instr가 비고 device만 있으면 바로 윗줄 명령의 두 번째 피연산자다(비교 명령의 S2, OUT T0의 설정값 K10 등).</li>
 * </ul>
 * 빈 칸은 null이 아니라 빈 문자열로 둔다.
 */
public record LadderRow(String stepNo, String lineStmt, String instr, String device) {

    public LadderRow {
        stepNo = stepNo == null ? "" : stepNo.trim();
        lineStmt = lineStmt == null ? "" : lineStmt.trim();
        instr = instr == null ? "" : instr.trim();
        device = device == null ? "" : device.trim();
    }

    /** Step No.를 숫자로. 비었거나 숫자가 아니면 null */
    public Integer stepNoAsInt() {
        if (stepNo.isEmpty()) return null;
        try {
            return Integer.valueOf(stepNo);
        } catch (NumberFormatException e) {
            return null;
        }
    }
}
