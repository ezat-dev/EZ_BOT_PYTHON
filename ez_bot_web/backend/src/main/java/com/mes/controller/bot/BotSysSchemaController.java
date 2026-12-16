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
import com.mes.domain.bot.BotSysSchemaColumn;
import com.mes.service.bot.BotSysSchemaService;

/**
 * 테이블 스키마 관리(sys_schema) — INFORMATION_SCHEMA 조회와 컬럼 ADD/MODIFY/DROP(DDL). URL은 ez_bot 그대로다.
 * ALTER 실패(MySQL 오류 번호별 안내 문구)는 BotExceptionHandler가 원본과 같은 코드/문구로 돌려준다.
 * 원본의 화면 진입용 "/schema"(JSP 반환, 이미 주석 처리돼 있던 것)는 옮기지 않았다.
 */
@RestController
@RequestMapping("/bot/sys/schema")
public class BotSysSchemaController {

    @Autowired
    private BotSysSchemaService botSysSchemaService;

    // 테이블 목록
    @GetMapping("/tables")
    public ApiResponse<List<Map<String, Object>>> getTables() {
        return ApiResponse.success(botSysSchemaService.getTables());
    }

    // 컬럼 목록 조회
    @GetMapping("/columns")
    public ApiResponse<List<Map<String, Object>>> getColumns(@RequestParam String tableName) {
        return ApiResponse.success(botSysSchemaService.getColumns(tableName));
    }

    // 컬럼 추가 — tableName은 쿼리스트링, 컬럼 정의는 JSON 본문
    @PostMapping("/columns/add")
    public ApiResponse<String> addColumn(@RequestParam String tableName, @RequestBody BotSysSchemaColumn dto) {
        botSysSchemaService.addColumn(tableName, dto);
        return ApiResponse.success("컬럼이 추가되었습니다.");
    }

    // 컬럼 수정
    @PostMapping("/columns/modify")
    public ApiResponse<String> modifyColumn(@RequestParam String tableName,
                                            @RequestParam String columnName,
                                            @RequestBody BotSysSchemaColumn dto) {
        botSysSchemaService.modifyColumn(tableName, columnName, dto);
        return ApiResponse.success("컬럼이 수정되었습니다.");
    }

    // 컬럼 삭제 — 원본은 form-urlencoded로 보냈다(@RequestParam이라 쿼리스트링도 그대로 받는다)
    @PostMapping("/columns/drop")
    public ApiResponse<String> dropColumn(@RequestParam String tableName, @RequestParam String columnName) {
        botSysSchemaService.dropColumn(tableName, columnName);
        return ApiResponse.success("컬럼이 삭제되었습니다.");
    }

    // ✅ 데이터 미리보기 — facCode 주면 그 설비만, 안 주면 최신순 N건
    @GetMapping("/preview")
    public ApiResponse<List<Map<String, Object>>> previewData(@RequestParam String tableName,
                                                             @RequestParam(required = false) String facCode,
                                                             @RequestParam(defaultValue = "20") int limit) {
        return ApiResponse.success(botSysSchemaService.previewData(tableName, facCode, limit));
    }
}
