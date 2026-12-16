package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import com.mes.domain.bot.BotMstAlarm;

public interface BotMstAlarmService {

    List<Map<String, Object>> getAlarmList(Map<String, Object> param);

    /** 신규 등록(id가 없을 때만) — 사용여부는 항상 'Y'로 시작한다. */
    void saveAlarm(BotMstAlarm domain);

    /** 수정(id가 있을 때만) */
    void updateAlarm(BotMstAlarm domain);

    /** 활성/비활성 토글 — {id, use_yn}만 실린 요청일 때만 처리한다. */
    void deleteAlarm(BotMstAlarm domain);
}
