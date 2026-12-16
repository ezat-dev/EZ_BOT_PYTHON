package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import com.mes.domain.bot.BotMstFacility;
import com.mes.domain.bot.BotMstFacilityComment;

public interface BotMstFacilityService {

    List<Map<String, Object>> getFacilityList(Map<String, Object> param);

    // ===== 설비 관리 화면(mst_facility) =====

    List<Map<String, Object>> getFacTypeList();

    /** 신규 등록(id가 없을 때만) — 사용여부는 항상 'Y'로 시작한다. */
    void saveFacility(BotMstFacility domain);

    /** 수정(id가 있을 때만) */
    void updateFacility(BotMstFacility domain);

    /** 활성/비활성 토글 — {id, use_yn}만 실린 요청(fac_name 없음)일 때만 처리한다. */
    void deleteFacility(BotMstFacility domain);

    List<Map<String, Object>> getCommentList(Map<String, Object> param);

    /** 스펙 등록(id가 없을 때만) */
    void saveComment(BotMstFacilityComment domain);

    /** 스펙 수정(id가 있을 때만) */
    void updateComment(BotMstFacilityComment domain);

    /** 스펙 삭제(논리삭제) */
    void deleteComment(BotMstFacilityComment domain);
}
