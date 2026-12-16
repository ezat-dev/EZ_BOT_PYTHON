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
import com.mes.domain.bot.BotSysSchemaColumnComment;
import com.mes.service.bot.BotSysSchemaColumnCommentService;

/**
 * _comment 계열 테이블(설비별 N개 로우) 공용 컨트롤러 — 테이블 컬럼 라벨관리(sys_schema_column_comment).
 * tableName 파라미터로 아래 4개 테이블을 전부 커버한다(서비스에서 화이트리스트 검증).
 *  - bot_mst_facility_comment (설비별 컬럼 코멘트)
 *  - bot_mst_pattern_comment  (패턴별 컬럼 코멘트)
 *  - bot_prc_temp_comment     (온도 컬럼 코멘트)
 *  - bot_prc_work_comment     (작업 컬럼 코멘트)
 *
 * BotSysSchemaController(/bot/sys/schema, 물리 스키마 관리)와 이름/경로를 나란히 두되,
 * 로직은 분리되어 있다 (DDL vs 데이터 CRUD). URL은 ez_bot 그대로다.
 */
@RestController
@RequestMapping("/bot/sys/schemaColumnComment")
public class BotSysSchemaColumnCommentController {

    @Autowired
    private BotSysSchemaColumnCommentService botSysSchemaColumnCommentService;

    // 설비 목록 (좌측 패널)
    @GetMapping("/facilities")
    public ApiResponse<List<Map<String, Object>>> getFacilities() {
        return ApiResponse.success(botSysSchemaColumnCommentService.getFacilities());
    }

    // 코멘트 목록 조회 (설비 선택 시)
    @GetMapping("/list")
    public ApiResponse<List<BotSysSchemaColumnComment>> getComments(@RequestParam String tableName,
                                                                    @RequestParam String facCode) {
        return ApiResponse.success(botSysSchemaColumnCommentService.getComments(tableName, facCode));
    }

    // 코멘트 추가 — tableName은 쿼리스트링, 내용은 JSON 본문
    @PostMapping("/add")
    public ApiResponse<String> addComment(@RequestParam String tableName,
                                          @RequestBody BotSysSchemaColumnComment dto) {
        botSysSchemaColumnCommentService.addComment(tableName, dto);
        return ApiResponse.success("코멘트가 추가되었습니다.");
    }

    // 코멘트 수정
    @PostMapping("/modify")
    public ApiResponse<String> modifyComment(@RequestParam String tableName,
                                             @RequestParam Long id,
                                             @RequestBody BotSysSchemaColumnComment dto) {
        botSysSchemaColumnCommentService.modifyComment(tableName, id, dto);
        return ApiResponse.success("코멘트가 수정되었습니다.");
    }

    // 코멘트 삭제 — 원본은 form-urlencoded로 보냈다(@RequestParam이라 쿼리스트링도 그대로 받는다)
    @PostMapping("/delete")
    public ApiResponse<String> deleteComment(@RequestParam String tableName, @RequestParam Long id) {
        botSysSchemaColumnCommentService.deleteComment(tableName, id);
        return ApiResponse.success("코멘트가 삭제되었습니다.");
    }
}
