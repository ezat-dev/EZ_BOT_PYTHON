package com.mes.controller.bot;

import java.util.ArrayList;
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
import com.mes.service.bot.BotAdmPlcIoService;

import jakarta.servlet.http.HttpSession;

/**
 * PLC I/O 마스터(bot_adm_plc_io_point) — PLC관리 > I/O 마스터 관리.
 * 권한은 BotAccessRules 의 /bot/adm/plc/io 규칙(sidebar.plc_io_point)을 인터셉터가 URL 접미사로 판정한다
 * (조회 Q_S, 등록 Q_I, 수정 Q_U, 삭제 Q_D).
 */
@RestController
@RequestMapping("/bot/adm/plc/io")
public class BotAdmPlcIoController {

    @Autowired
    private BotAdmPlcIoService service;

    /** → [{ device, io_kind, signal_name, … , is_sample, sort_order, ladder_comment }] */
    @GetMapping("/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> list(@RequestParam Long plcId,
                                                       @RequestParam(required = false) String ioKind,
                                                       @RequestParam(required = false) String searchVal) {
        return ApiResponse.success(service.getList(plcId, ioKind, searchVal));
    }

    /** 래더에 나오는데 아직 등록 안 된 X/Y → [{ device, comment }] */
    @GetMapping("/candidates/Q_S")
    public ApiResponse<List<Map<String, Object>>> candidates(@RequestParam Long plcId) {
        return ApiResponse.success(service.getCandidates(plcId));
    }

    /** 한 행 저장 — { plcId, origDevice(고칠 때 원래 주소, 새로 만들 때 없음), device, io_kind, … } */
    @PostMapping("/save/Q_U")
    public ApiResponse<String> save(@RequestBody Map<String, Object> body, HttpSession session) {
        service.save(toLong(body.get("plcId")), body, BotLoginSession.getLoginId(session));
        return ApiResponse.success("저장되었습니다.");
    }

    /** 래더에서 가져오기 — { plcId, devices: [X0F, Y40 …] } → 추가된 수 */
    @PostMapping("/import/Q_I")
    public ApiResponse<Integer> importFromLadder(@RequestBody Map<String, Object> body, HttpSession session) {
        return ApiResponse.success(service.importFromLadder(toLong(body.get("plcId")), toList(body.get("devices")),
                BotLoginSession.getLoginId(session)));
    }

    /** { plcId, devices: [...] } → 지운 수 */
    @PostMapping("/delete/Q_D")
    public ApiResponse<Integer> delete(@RequestBody Map<String, Object> body) {
        return ApiResponse.success(service.delete(toLong(body.get("plcId")), toList(body.get("devices"))));
    }

    /** 이 PLC의 "예시 데이터" 표시를 모두 해제 — { plcId } → 바뀐 수 */
    @PostMapping("/sample/clear/Q_U")
    public ApiResponse<Integer> clearSample(@RequestBody Map<String, Object> body, HttpSession session) {
        return ApiResponse.success(service.clearSample(toLong(body.get("plcId")), BotLoginSession.getLoginId(session)));
    }

    private static Long toLong(Object v) {
        if (v == null || String.valueOf(v).isBlank()) throw new IllegalArgumentException("plcId가 필요합니다.");
        return Long.valueOf(String.valueOf(v));
    }

    private static List<String> toList(Object v) {
        List<String> out = new ArrayList<>();
        if (v instanceof List<?> l) {
            for (Object o : l) if (o != null) out.add(String.valueOf(o));
        }
        return out;
    }
}
