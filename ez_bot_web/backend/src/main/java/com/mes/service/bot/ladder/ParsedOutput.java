package com.mes.service.bot.ladder;

/**
 * 파싱된 출력 하나 — bot_adm_plc_device_output 한 행 + 그 조건 트리.
 *
 * @param device      출력 디바이스 (M601, Y10 …)
 * @param controlType 출력 종류 — 명령 사전의 outputType (OUT / SET / RST / FF / PLS / PLF)
 * @param section     렁 설명(Line Statement). 없으면 빈 문자열
 * @param startStepNo 이 출력이 속한 렁의 시작 Step No. (모르면 null)
 * @param endStepNo   출력 명령 줄의 Step No. (모르면 null)
 * @param incomplete  렁 안에 미등록 명령이 있어 조건이 불완전할 수 있음
 * @param tree        조건 트리
 */
public record ParsedOutput(String device, String controlType, String section,
                           Integer startStepNo, Integer endStepNo, boolean incomplete, ConditionNode tree) {
}
