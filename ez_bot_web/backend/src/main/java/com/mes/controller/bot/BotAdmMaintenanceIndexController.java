package com.mes.controller.bot;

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
import com.mes.domain.bot.BotAdmMaintenanceIndex;
import com.mes.service.bot.BotAdmMaintenanceIndexService;

import jakarta.servlet.http.HttpSession;

/**
 * 보전이력 인덱스 트리(bot_adm_maintenance_index). URL은 ez_bot 시절 그대로다.
 * rename/move는 원본처럼 @RequestParam(폼/쿼리스트링)으로 받는다.
 */
@RestController
@RequestMapping("/bot/adm/maintenanceIndex")
public class BotAdmMaintenanceIndexController {

    @Autowired
    private BotAdmMaintenanceIndexService botAdmMaintenanceIndexService;

    // 트리 전체(모든 설비의 노드 전부) — 화면에서 한 번에 받아서 트리로 그림
    @GetMapping("/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getIndexList() {
        return ApiResponse.success(botAdmMaintenanceIndexService.getIndexList());
    }

    // 노드 1건 상세 — id로 바로 조회
    @GetMapping("/detail/Q_S")
    public ApiResponse<Map<String, Object>> getIndexDetail(@RequestParam Long id) {
        return ApiResponse.success(botAdmMaintenanceIndexService.getIndexDetail(id));
    }

    @PostMapping("/save/Q_I")
    public ApiResponse<Long> saveIndex(@RequestBody BotAdmMaintenanceIndex domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botAdmMaintenanceIndexService.saveIndex(domain);
        return ApiResponse.success(domain.getId());
    }

    // 요약 저장 (이름은 안 건드림)
    @PostMapping("/save/Q_U")
    public ApiResponse<String> updateIndex(@RequestBody BotAdmMaintenanceIndex domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botAdmMaintenanceIndexService.updateIndex(domain);
        return ApiResponse.success("저장되었습니다.");
    }

    // 이름변경 — 이 한 줄(name)만 바꾸면 끝 (하위 노드는 parent_id로 연결돼있어 영향 없음)
    @PostMapping("/rename/Q_U")
    public ApiResponse<String> renameIndex(@RequestParam Long id, @RequestParam String name) {
        botAdmMaintenanceIndexService.renameIndex(id, name);
        return ApiResponse.success("이름이 변경되었습니다.");
    }

    // 삭제 — 이 노드 한 건만 지움 (하위 노드까지 지우는 건 프론트에서 각 id마다 호출)
    @PostMapping("/save/Q_D")
    public ApiResponse<String> deleteIndex(@RequestBody BotAdmMaintenanceIndex domain) {
        botAdmMaintenanceIndexService.deleteIndex(domain);
        return ApiResponse.success("삭제되었습니다.");
    }

    // 정렬순서 위/아래 이동 — direction: "up" 또는 "down"
    @PostMapping("/move/Q_U")
    public ApiResponse<String> moveIndex(@RequestParam Long id, @RequestParam String direction) {
        botAdmMaintenanceIndexService.moveIndex(id, direction);
        return ApiResponse.success("순서가 변경되었습니다.");
    }
}
