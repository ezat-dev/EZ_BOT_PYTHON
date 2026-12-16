package com.mes.service.bot.impl;

import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import com.mes.dao.bot.BotMstAlarmDao;
import com.mes.domain.bot.BotMstAlarm;
import com.mes.service.bot.BotMstAlarmService;

@Service
public class BotMstAlarmServiceImpl implements BotMstAlarmService {

    @Autowired
    private BotMstAlarmDao botMstAlarmDao;

    @Override
    public List<Map<String, Object>> getAlarmList(Map<String, Object> param) {
        return botMstAlarmDao.getAlarmList(param);
    }

    @Override
    public void saveAlarm(BotMstAlarm domain) {
        if (domain.getId() == null) {
            botMstAlarmDao.insertAlarm(domain);
        }
    }

    @Override
    public void updateAlarm(BotMstAlarm domain) {
        if (domain.getId() != null) {
            botMstAlarmDao.updateAlarm(domain);
        }
    }

    // ✅ product 패턴과 동일: 토글 버튼은 {id, use_yn}만 보내서 alarm_nm이 비어있음 —
    //    그 경우에만 토글로 처리(전체 항목이 실린 요청이 실수로 여기로 오는 걸 방지)
    @Override
    public void deleteAlarm(BotMstAlarm domain) {
        if (domain.getAlarm_nm() == null) {
            botMstAlarmDao.toggleUseYn(domain);
        }
    }
}
