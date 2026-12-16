package com.mes.controller.bot;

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
import com.mes.domain.bot.BotMstPattern;
import com.mes.domain.bot.BotMstPatternComment;
import com.mes.service.bot.BotMstPatternService;

import jakarta.servlet.http.HttpSession;

/**
 * 패턴 관리(bot_mst_pattern). URL은 ez_bot 시절 그대로다.
 * 예외는 BotExceptionHandler가 받으므로 여기서 try/catch 하지 않는다.
 *
 * <p>
 * 원본 mst_pattern.jsp에는 등록/수정 화면이 없었지만, 사용 예정이라 /save/Q_I, /save/Q_U, /detail/Q_S,
 * /prodList/Q_S를 되살렸다(원본은 상세 쿼리가 매퍼에 없고 도메인에 ptrn_val_008이 빠져 실제로는 동작하지 않았다).
 * /prodList4pattern/Q_S, /listByProd/Q_S는 쓰는 곳이 없어 옮기지 않았다.
 * </p>
 */
@RestController
@RequestMapping("/bot/mst/pattern")
public class BotMstPatternController {

    @Autowired
    private BotMstPatternService botMstPatternService;

    // 패턴 목록 (제품정보 JOIN)
    // ptrnGubn은 원본 시그니처에 있던 파라미터다(쿼리는 쓰지 않는다) — 같은 모양으로 받아 둔다.
    @GetMapping("/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getPatternList(
            @RequestParam(required = false) String facCode,
            @RequestParam(required = false) String ptrnGubn,
            @RequestParam(required = false) String useYn,
            @RequestParam(required = false) String searchVal) {
        Map<String, Object> param = new HashMap<>();
        param.put("facCode", facCode);
        param.put("ptrnGubn", ptrnGubn);
        param.put("useYn", useYn);
        param.put("searchVal", searchVal);
        return ApiResponse.success(botMstPatternService.getPatternList(param));
    }

    // 설비 드롭다운
    @GetMapping("/facList/Q_S")
    public ApiResponse<List<Map<String, Object>>> getFacList() {
        return ApiResponse.success(botMstPatternService.getFacList());
    }

    // 패턴 1건 상세(수정 창용)
    @GetMapping("/detail/Q_S")
    public ApiResponse<Map<String, Object>> getPatternDetail(@RequestParam Long id) {
        Map<String, Object> param = new HashMap<>();
        param.put("id", id);
        return ApiResponse.success(botMstPatternService.getPatternDetail(param));
    }

    // 제품 드롭다운
    @GetMapping("/prodList/Q_S")
    public ApiResponse<List<Map<String, Object>>> getProdList() {
        return ApiResponse.success(botMstPatternService.getProdList());
    }

    // 패턴 등록
    @PostMapping("/save/Q_I")
    public ApiResponse<String> savePattern(@RequestBody BotMstPattern domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstPatternService.savePattern(domain);
        return ApiResponse.success("저장되었습니다.");
    }

    // 패턴 수정 (원본 문구 "슈정되었습니다." 오타는 바로잡았다)
    @PostMapping("/save/Q_U")
    public ApiResponse<String> updatePattern(@RequestBody BotMstPattern domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstPatternService.updatePattern(domain);
        return ApiResponse.success("수정되었습니다.");
    }

    // 활성/비활성 토글 (단건 + 일괄 공통)
    @PostMapping("/save/Q_D")
    public ApiResponse<String> toggleActive(@RequestBody BotMstPattern domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstPatternService.deletePattern(domain);
        return ApiResponse.success("처리되었습니다.");
    }

    // 패턴 코멘트 목록 (설비별)
    @GetMapping("/comment/list/Q_S")
    // facCode는 'COMMON', '2420M001' 같은 문자열이다(DB varchar). 원본은 Long으로 받아 항상 실패했다.
    public ApiResponse<List<Map<String, Object>>> getPatternCommentList(@RequestParam String facCode) {
        Map<String, Object> param = new HashMap<>();
        param.put("facCode", facCode);
        return ApiResponse.success(botMstPatternService.getPatternCommentList(param));
    }

    // 코멘트 등록
    @PostMapping("/comment/save/Q_I")
    public ApiResponse<String> savePatternComment(@RequestBody BotMstPatternComment domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstPatternService.savePatternComment(domain);
        return ApiResponse.success("저장되었습니다.");
    }

    // 코멘트 수정
    @PostMapping("/comment/save/Q_U")
    public ApiResponse<String> updatePatternComment(@RequestBody BotMstPatternComment domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstPatternService.updatePatternComment(domain);
        return ApiResponse.success("저장되었습니다.");
    }

    // 코멘트 삭제(논리삭제)
    @PostMapping("/comment/delete/Q_D")
    public ApiResponse<String> deletePatternComment(@RequestBody BotMstPatternComment domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstPatternService.deletePatternComment(domain);
        return ApiResponse.success("삭제되었습니다.");
    }

    // ===== 기준값·편차 (bot_mst_pattern_tol) — 기준정보알람(ez_bot/app/core/notice.py)이 쓴다 =====

    // 패턴 하나의 편차 줄 (col_name, temp_col, tol_lower, tol_upper, use_yn)
    @GetMapping("/tol/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getPatternTolList(
            @RequestParam String facCode, @RequestParam String ptrnCode) {
        Map<String, Object> param = new HashMap<>();
        param.put("facCode", facCode);
        param.put("ptrnCode", ptrnCode);
        return ApiResponse.success(botMstPatternService.getPatternTolList(param));
    }

    // 비교할 현재값 칸 후보 — 그 설비의 온도 이력 칸 이름(bot_prc_temp_comment)
    @GetMapping("/tempCols/Q_S")
    public ApiResponse<List<Map<String, Object>>> getTempColList(@RequestParam String facCode) {
        Map<String, Object> param = new HashMap<>();
        param.put("facCode", facCode);
        return ApiResponse.success(botMstPatternService.getTempColList(param));
    }

    // ===== 기준 범위 (bot_mst_pattern_range, 2026-12-07) — 온도·CP·속도 알람. 읽기 전용 =====
    // 설비의 범위 항목 (item, category, temp_col, lo_col, hi_col, use_yn + 칸 이름·단위)
    // 하한·상한 값은 MES 기준데이터관리에서 넣고 동기화로 패턴 줄(ptrn_val_NNN)에 들어온다.
    @GetMapping("/range/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getPatternRangeList(@RequestParam String facCode) {
        Map<String, Object> param = new HashMap<>();
        param.put("facCode", facCode);
        return ApiResponse.success(botMstPatternService.getPatternRangeList(param));
    }

    // (예전) 편차 저장 — 판정에는 더 이상 쓰지 않는다(표·API 는 남겨 둠)
    // body {facCode, ptrnCode, rows:[{col_name, temp_col, tol_lower, tol_upper, use_yn}]}
    @PostMapping("/tol/save/Q_U")
    public ApiResponse<String> savePatternTol(@RequestBody Map<String, Object> body, HttpSession session) {
        int n = botMstPatternService.savePatternTol(body, BotLoginSession.getLoginId(session));
        return ApiResponse.success("편차를 저장했습니다(" + n + "줄).");
    }
}
