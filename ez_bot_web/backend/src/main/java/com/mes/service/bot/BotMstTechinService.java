package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import com.mes.domain.bot.BotMstTechin;

public interface BotMstTechinService {

    List<Map<String, Object>> getTechinList(Map<String, Object> param);

    List<Map<String, Object>> getHtList();

    /** 신규 등록(id가 없을 때만) */
    void saveTechin(BotMstTechin domain);

    /** 수정(id가 있을 때만) — 기술번호(tech_no)는 바꾸지 않는다. */
    void updateTechin(BotMstTechin domain);

    /** 활성/비활성 토글 — {id, use_yn}만 실린 요청(기술루트 없음)일 때만 처리한다. */
    void deleteTechin(BotMstTechin domain);
}
