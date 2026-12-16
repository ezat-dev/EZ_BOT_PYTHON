package com.mes.service.bot.ladder;

import java.util.List;
import java.util.Map;

/**
 * CSV 한 파일(분류 하나)을 파싱한 결과.
 *
 * @param outputs              출력마다 하나씩, 파일에 나온 순서대로
 * @param unknownInstructions  명령 사전에 없어 무시한 명령 → 건수와 처음 몇 개의 Step No. (업로드 결과로 알려 준다)
 */
public record LadderParseResult(List<ParsedOutput> outputs, Map<String, UnknownInstruction> unknownInstructions) {

    /** 결과에 보여 줄 Step No. 개수 */
    public static final int SAMPLE_STEPS = 5;

    /**
     * @param count       나온 횟수
     * @param sampleSteps 처음 나온 Step No. 최대 {@link #SAMPLE_STEPS}개
     */
    public record UnknownInstruction(int count, List<Integer> sampleSteps) {
    }

    public long incompleteCount() {
        return outputs.stream().filter(ParsedOutput::incomplete).count();
    }
}
