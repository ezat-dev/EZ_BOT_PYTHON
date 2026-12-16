package com.mes.controller.bot;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.mes.common.response.ApiResponse;
import com.mes.common.session.BotLoginSession;
import com.mes.service.bot.BotAdmPlcService;
import com.mes.service.bot.impl.BotPlcCommService;

import jakarta.servlet.http.HttpSession;

/**
 * 기준관리 &gt; 설비별 PLC관리 — 설비 하나에 PLC 여러 개를 연결한다(bot_adm_plc_facility).
 * 통신 PLC(ez_scada.tb_plc) 목록과 포트 통신 테스트도 여기서 한다.
 *
 * <p>
 * PLC·래더 업로드 화면의 "연결 설비"와 같은 테이블을 본다. 그쪽은 PLC 기준, 여기는 설비 기준이다.
 * 여기서 정한 순서(sort_order)가 챗봇이 그 설비에서 PLC 주소를 찾는 순서다.
 * 예외는 BotExceptionHandler가 받으므로 여기서 try/catch 하지 않는다.
 * </p>
 */
@RestController
@RequestMapping("/bot/mst/plcFacility")
public class BotMstPlcFacilityController {

    @Autowired
    private BotAdmPlcService botAdmPlcService;

    @Autowired
    private BotPlcCommService botPlcCommService;

    // 통신 PLC(ez_scada.tb_plc) 목록 + 게이트웨이 상태
    @GetMapping("/commPlc/list/Q_S")
    public ApiResponse<Map<String, Object>> getCommPlcList() {
        return ApiResponse.success(botPlcCommService.list());
    }

    // 통신 테스트 — 이 서버에서 IP:포트로 TCP 접속만 해 본다(데이터는 보내지 않음). body: { plcId }
    @PostMapping("/commPlc/test/Q_S")
    public ApiResponse<Map<String, Object>> testCommPlc(@RequestBody Map<String, Object> body) {
        Object id = body.get("plcId");
        return ApiResponse.success(botPlcCommService.test(id == null ? null : String.valueOf(id)));
    }

    // 설비 목록 + 연결된 PLC 수
    @GetMapping("/summary/Q_S")
    public ApiResponse<List<Map<String, Object>>> getSummary(
            @RequestParam(required = false) String useYn,
            @RequestParam(required = false) String searchVal) {
        Map<String, Object> param = new HashMap<>();
        param.put("useYn", useYn);
        param.put("searchVal", searchVal);
        return ApiResponse.success(botAdmPlcService.getFacilityPlcSummary(param));
    }

    // 그 설비에 연결된 PLC
    @GetMapping("/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getList(@RequestParam String facCode) {
        return ApiResponse.success(botAdmPlcService.getFacilityPlcs(facCode));
    }

    // 연결 저장 — body: { facCode, plcIds: [순서대로] }
    @PostMapping("/save/Q_U")
    public ApiResponse<String> save(@RequestBody Map<String, Object> body, HttpSession session) {
        List<Long> ids = new ArrayList<>();
        if (body.get("plcIds") instanceof List<?> list) {
            for (Object o : list) {
                if (o == null || String.valueOf(o).isBlank()) continue;
                try {
                    ids.add(Long.valueOf(String.valueOf(o)));
                } catch (NumberFormatException e) {
                    throw new IllegalArgumentException("PLC id가 올바르지 않습니다: " + o);
                }
            }
        }
        Object fc = body.get("facCode");
        botAdmPlcService.saveFacilityPlcs(fc == null ? null : String.valueOf(fc), ids, BotLoginSession.getLoginId(session));
        return ApiResponse.success("저장되었습니다.");
    }
}
