package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import com.mes.domain.bot.BotMstPattern;
import com.mes.domain.bot.BotMstPatternComment;

public interface BotMstPatternService {

    List<Map<String, Object>> getPatternList(Map<String, Object> param);

    List<Map<String, Object>> getFacList();

    /** 패턴 1건 전체(수정 창용). 없으면 null */
    Map<String, Object> getPatternDetail(Map<String, Object> param);

    /** 제품 드롭다운 */
    List<Map<String, Object>> getProdList();

    /** 신규 등록(id가 없을 때만) — 패턴코드·설비 필수, 패턴코드 중복 불가. 사용여부는 'Y'로 시작한다. */
    void savePattern(BotMstPattern domain);

    /** 수정(id가 있을 때만) — 패턴코드는 바꾸지 않는다. */
    void updatePattern(BotMstPattern domain);

    /** 활성/비활성 토글 — {id, use_yn}만 실린 요청(ptrn_code 없음)일 때만 처리한다. */
    void deletePattern(BotMstPattern domain);

    List<Map<String, Object>> getPatternCommentList(Map<String, Object> param);

    /** 코멘트 등록(id가 없을 때만) */
    void savePatternComment(BotMstPatternComment domain);

    /** 코멘트 수정(id가 있을 때만) */
    void updatePatternComment(BotMstPatternComment domain);

    /** 코멘트 삭제(논리삭제) */
    void deletePatternComment(BotMstPatternComment domain);

    /** 패턴 하나의 편차 줄 — param: facCode, ptrnCode */
    List<Map<String, Object>> getPatternTolList(Map<String, Object> param);

    /** 설비의 온도 이력 칸 이름(비교할 현재값 후보) — param: facCode */
    List<Map<String, Object>> getTempColList(Map<String, Object> param);

    /** 기준 범위 항목(bot_mst_pattern_range) + 칸 이름 — param: facCode (2026-12-07, 온도·CP·속도 알람) */
    List<Map<String, Object>> getPatternRangeList(Map<String, Object> param);

    /** 편차 저장 — 줄마다 넣거나 고친다. 현재값 칸·편차가 모두 비면 그 줄은 지운다. → 처리한 줄 수 */
    int savePatternTol(Map<String, Object> body, String user);
}
