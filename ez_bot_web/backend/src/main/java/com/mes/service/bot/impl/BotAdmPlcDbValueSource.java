package com.mes.service.bot.impl;

import java.math.BigDecimal;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import com.mes.dao.bot.BotAdmPlcDao;
import com.mes.domain.bot.BotAdmPlc;
import com.mes.service.bot.BotAdmPlcValueSource;

/**
 * 테스트용 값 출처 — ez_scada.tb_plc_device_value(192.168.1.19)를 PLC 코드(bot_adm_plc.plc_code)로 읽고 쓴다.
 * 실제 PLC 값은 이 클래스가 아니라 BotPlcPythonClient(Python 경유)로 읽는다 — BotAdmPlcValueSource 주석 참고.
 */
@Component
public class BotAdmPlcDbValueSource implements BotAdmPlcValueSource {

    @Autowired
    private BotAdmPlcDao botAdmPlcDao;

    @Override
    public Map<String, BigDecimal> read(BotAdmPlc plc, Collection<String> devices) {
        Map<String, BigDecimal> result = new LinkedHashMap<>();
        for (Map<String, Object> row : botAdmPlcDao.getDeviceValues(plc.getPlc_code(), devices)) {
            Object v = row.get("value");
            result.put(String.valueOf(row.get("device")), v instanceof BigDecimal b ? b : new BigDecimal(String.valueOf(v)));
        }
        return result;
    }

    @Override
    public void write(BotAdmPlc plc, String device, BigDecimal value, String updatedBy) {
        botAdmPlcDao.upsertDeviceValue(plc.getPlc_code(), device, value, updatedBy);
    }
}
