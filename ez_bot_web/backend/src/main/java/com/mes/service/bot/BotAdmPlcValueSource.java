package com.mes.service.bot;

import java.math.BigDecimal;
import java.util.Collection;
import java.util.Map;

import com.mes.domain.bot.BotAdmPlc;

/**
 * PLC 디바이스 현재값을 어디서 읽고 쓰는지 — 래더 조회 화면의 점등(일치/불일치)이 쓴다.
 *
 * <p>
 * 테스트 테이블(ez_scada.tb_plc_device_value)을 읽고 쓰는 구현({@code impl.BotAdmPlcDbValueSource})만 있다 —
 * 래더 화면의 "● 실시간 값 / 값 바꾸기(테스트)"용이다.
 * </p>
 *
 * <p>
 * ⚠️ 실제 PLC 값은 이 인터페이스로 붙이지 않는다. 관리 백엔드는 C#(5050)을 직접 부르지 않고
 * Python(ez_bot)에 요청만 전달한다 — {@code impl.BotPlcPythonClient}, /bot/adm/plc/ladder/read/Q_S
 * (md/plc-flow-contract.md §8 확정 1·2). 이 인터페이스의 "디바이스당 숫자 하나"로는 카운터·타이머의
 * 접점/현재값, "모름·불확실", 주소 불일치 경고를 담을 수 없기 때문이기도 하다.
 * </p>
 */
public interface BotAdmPlcValueSource {

    /** 디바이스별 현재값. 비트는 0/1, 워드는 숫자. 값이 없는 디바이스는 결과에서 빠진다. */
    Map<String, BigDecimal> read(BotAdmPlc plc, Collection<String> devices);

    /** 값 쓰기 — 지금은 테스트 테이블에만 쓴다. */
    void write(BotAdmPlc plc, String device, BigDecimal value, String updatedBy);
}
