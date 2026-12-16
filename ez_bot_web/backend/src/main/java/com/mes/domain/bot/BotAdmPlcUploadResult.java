package com.mes.domain.bot;

import java.util.Map;

import com.mes.service.bot.ladder.LadderParseResult.UnknownInstruction;

/**
 * 래더 CSV 업로드 / 다시 파싱 결과 — 분류 하나.
 *
 * @param categoryId          bot_adm_plc_category.id
 * @param categoryCode        분류 코드
 * @param categoryName        분류 이름
 * @param fileName            파싱한 파일명
 * @param replacedOutputCount 지우고 바꾼 이전 출력 수
 * @param outputCount         저장한 출력 수
 * @param nodeCount           저장한 노드 수
 * @param incompleteCount     불완전으로 표시한 출력 수
 * @param unknownInstructions 사전에 없어 무시한 명령 → 건수·Step No.
 * @param message             화면에 그대로 보여 줄 요약 문구
 */
public record BotAdmPlcUploadResult(Long categoryId, String categoryCode, String categoryName, String fileName,
                                    int replacedOutputCount, int outputCount, int nodeCount, int incompleteCount,
                                    Map<String, UnknownInstruction> unknownInstructions, String message) {
}
