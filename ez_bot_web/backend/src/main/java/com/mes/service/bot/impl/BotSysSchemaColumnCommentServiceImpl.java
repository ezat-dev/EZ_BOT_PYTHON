package com.mes.service.bot.impl;

import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import com.mes.dao.bot.BotSysSchemaColumnCommentDao;
import com.mes.domain.bot.BotSysSchemaColumnComment;
import com.mes.service.bot.BotSysSchemaColumnCommentService;

@Service
public class BotSysSchemaColumnCommentServiceImpl implements BotSysSchemaColumnCommentService {

    @Autowired
    private BotSysSchemaColumnCommentDao botSysSchemaColumnCommentDao;

    // _comment 계열 테이블만 이 서비스로 다룰 수 있도록 화이트리스트 고정
    // (Mapper에서 ${tableName} 문자열 치환을 쓰기 때문에 반드시 여기서 막아야 한다)
    private static final Set<String> ALLOWED_TABLES = new HashSet<>(Arrays.asList(
            "bot_mst_facility_comment",
            "bot_mst_pattern_comment",
            "bot_prc_temp_comment",
            "bot_prc_work_comment"
    ));

    @Override
    public List<Map<String, Object>> getFacilities() {
        return botSysSchemaColumnCommentDao.getFacilities();
    }

    @Override
    public List<BotSysSchemaColumnComment> getComments(String tableName, String facCode) {
        validateTableName(tableName);
        return botSysSchemaColumnCommentDao.getComments(tableName, facCode);
    }

    @Override
    public void addComment(String tableName, BotSysSchemaColumnComment dto) {
        validateTableName(tableName);
        validateColName(dto.getColName());
        if (dto.getFacCode() == null) {
            throw new IllegalArgumentException("설비코드(facCode)는 필수입니다.");
        }
        botSysSchemaColumnCommentDao.addComment(tableName, dto);
    }

    @Override
    public void modifyComment(String tableName, Long id, BotSysSchemaColumnComment dto) {
        validateTableName(tableName);
        validateColName(dto.getColName());
        botSysSchemaColumnCommentDao.modifyComment(tableName, id, dto);
    }

    @Override
    public void deleteComment(String tableName, Long id) {
        validateTableName(tableName);
        botSysSchemaColumnCommentDao.deleteComment(tableName, id);
    }

    // ── 검증 로직 ──────────────────────────────

    private void validateTableName(String tableName) {
        if (tableName == null || !ALLOWED_TABLES.contains(tableName)) {
            throw new IllegalArgumentException(
                "허용되지 않은 테이블입니다: " + tableName);
        }
    }

    private void validateColName(String colName) {
        // work_val_001, temp_val_001 등 - 영문, 숫자, 언더바만 허용
        if (colName == null || !colName.matches("^[a-zA-Z0-9_]+$")) {
            throw new IllegalArgumentException(
                "컬럼명은 영문, 숫자, 언더바(_)만 사용 가능합니다.");
        }
    }
}
