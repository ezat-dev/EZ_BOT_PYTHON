package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import com.mes.domain.bot.BotMstCorp;

public interface BotMstCorpService {

    List<Map<String, Object>> getCorpList(Map<String, Object> param);

    List<Map<String, Object>> getGubnList();

    /** 신규 등록 — 사용여부는 항상 'Y'로 시작한다(원본도 id 검사 없이 등록한다). */
    void saveCorp(BotMstCorp domain);

    void updateCorp(BotMstCorp domain);

    /** 활성/비활성 토글 — {id, use_yn}만 실린 요청(거래처명 없음)일 때만 처리한다. */
    void deleteCorp(BotMstCorp domain);
}
