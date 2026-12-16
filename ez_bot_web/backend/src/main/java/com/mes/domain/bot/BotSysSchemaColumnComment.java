package com.mes.domain.bot;

import lombok.Data;

/**
 * _comment 계열 테이블(공용) 도메인
 * - bot_mst_facility_comment
 * - bot_mst_pattern_comment
 * - bot_prc_temp_comment
 * - bot_prc_work_comment
 * 위 4개 테이블 모두 동일 컬럼 구조를 가지므로 하나의 Domain으로 공용 처리한다.
 *
 * BotSysSchemaColumn(물리 스키마 컬럼)과 이름은 나란히 두되,
 * 이건 데이터(로우) 관리용이라 역할은 분리되어 있다.
 */
@Data
public class BotSysSchemaColumnComment {
    private Long    id;
    private String  facCode;
    private String  colName;
    private String  colComment;
    private String  colUnit;
    private Double  scaleFactor;
    private Integer sortOrder;
    private String  useYn;
}
