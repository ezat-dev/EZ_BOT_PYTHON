package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import com.mes.domain.bot.BotSysSchemaColumnComment;

/** _comment 계열 테이블(설비별 컬럼 라벨) 공용 CRUD — tableName은 화이트리스트 4개만 허용 */
public interface BotSysSchemaColumnCommentService {

    /** 사용 중 설비(facCode, facName, facNo, facType) */
    List<Map<String, Object>> getFacilities();

    List<BotSysSchemaColumnComment> getComments(String tableName, String facCode);

    void addComment(String tableName, BotSysSchemaColumnComment dto);

    void modifyComment(String tableName, Long id, BotSysSchemaColumnComment dto);

    void deleteComment(String tableName, Long id);
}
