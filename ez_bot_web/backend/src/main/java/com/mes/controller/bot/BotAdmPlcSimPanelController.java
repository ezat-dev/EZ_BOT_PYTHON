package com.mes.controller.bot;

import java.util.LinkedHashMap;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.mes.common.config.SecretEnv;
import com.mes.common.response.ApiResponse;
import com.mes.common.session.BotLoginSession;
import com.mes.service.bot.BotAdmPermissionService;
import com.mes.service.bot.BotFacilityScope;
import com.mes.service.bot.impl.BotSourceRegistry;

import jakarta.servlet.http.HttpSession;

/**
 * PLC관리 › 시뮬레이터 값 변경 (2026-12-03, 시험용) — 수집기의 시뮬레이터 패널(/sim/) iframe 주소를 내려 준다.
 * 참조: ez_bot/fererence/chatbot-bigdata/시뮬레이터-패널.md, SimPanelController.java
 *
 * <ul>
 *   <li>키: .env(또는 환경변수) BIGDATA_SIM_PANEL_KEY — 비어 있으면 "사용 안 함"으로 응답한다(운영에서는 비워 둔다).</li>
 *   <li>주소: 연동 출처 중 종류 BIGDATA_API 인 첫 출처의 API 주소 (없으면 192.168.1.102:8090).</li>
 *   <li>키는 # 뒤에 붙어 서버 로그·Referer 에 남지 않는다. 이 주소는 권한(sidebar.plc_sim)이 있는 사람에게만 준다.</li>
 * </ul>
 */
@RestController
@RequestMapping("/bot/adm/plc/sim")
public class BotAdmPlcSimPanelController {

    private static final String UNIFIED = "sidebar.plc_alarm_plan";   // 2026-12-07 알람 관리 한 화면으로 합침 — 그 권한이면 이 API 도 쓸 수 있다
    private static final String RESOURCE = "sidebar.plc_sim";
    private static final String KEY_ENV = "BIGDATA_SIM_PANEL_KEY";
    private static final String DEFAULT_BASE = "http://192.168.1.102:8090";

    @Autowired
    private SecretEnv secretEnv;

    @Autowired
    private BotSourceRegistry sourceRegistry;

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;

    /** 설비가 정해진 사용자(2026-12-07) — 시뮬레이터 화면은 모든 시뮬레이터 PLC 를 바꿀 수 있어 열어 주지 않는다 */
    @Autowired
    private BotFacilityScope botFacilityScope;

    /** → { url } (키 포함) 또는 오류. equip = 수집기 PLC 번호, addr = 태그 주소 */
    @GetMapping("/url/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> url(@RequestParam(required = false) Integer equip,
                                                               @RequestParam(required = false) String addr,
                                                               HttpSession session) {
        String loginId = BotLoginSession.getLoginId(session);
        if (loginId == null || loginId.isBlank()) {
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED).body(ApiResponse.error("UNAUTHORIZED", "로그인이 필요합니다."));
        }
        if (!botAdmPermissionService.hasPermission(loginId, RESOURCE, "read")
                && !botAdmPermissionService.hasPermission(loginId, UNIFIED, "read")) {
            return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "시뮬레이터 화면의 권한이 없습니다."));
        }
        if (botFacilityScope.isRestricted(loginId)) {
            return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN",
                    "설비가 정해진 계정은 시뮬레이터 화면을 쓸 수 없습니다(다른 설비 값도 바뀝니다). 알람테스트에서 자기 설비 값만 바꾸세요."));
        }
        String key = secretEnv.get(KEY_ENV);
        if (key == null || key.isBlank()) {
            return ResponseEntity.ok(ApiResponse.error("SIM_DISABLED",
                    "시뮬레이터 패널 키(" + KEY_ENV + ")가 없어 쓸 수 없습니다. 시험 환경의 ez_bot/.env 에 넣어 주세요."));
        }
        if (addr != null && !addr.isBlank() && !addr.matches("[A-Za-z0-9.]{1,20}")) {
            return ResponseEntity.badRequest().body(ApiResponse.error("BAD_REQUEST", "주소 형식이 올바르지 않습니다."));
        }
        String base = DEFAULT_BASE;
        String src = sourceRegistry.firstOfKind(BotSourceRegistry.KIND_BIGDATA);
        if (src != null) {
            Map<String, Object> info = sourceRegistry.info(src);
            Object api = info == null ? null : info.get("apiBaseUrl");
            if (api != null && !String.valueOf(api).isBlank()) base = String.valueOf(api).trim();
        }
        if (base.endsWith("/")) base = base.substring(0, base.length() - 1);
        // 2026-12-03: 브라우저에는 포털과 같은 주소의 /sim/ 을 준다 — 포털 서버(vite proxy)가 수집기로 넘긴다.
        //   외부 주소(ezat.iptime.org:1051)로 들어와도 내부 IP 를 직접 부르지 않아 404/연결 실패가 없다. base 는 참고용.
        StringBuilder sb = new StringBuilder("/sim/#k=").append(key.trim());
        if (equip != null) sb.append("&equip=").append(equip);
        if (addr != null && !addr.isBlank()) sb.append("&addr=").append(addr.trim());
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("url", sb.toString());
        m.put("base", base);
        return ResponseEntity.ok(ApiResponse.success(m));
    }
}
