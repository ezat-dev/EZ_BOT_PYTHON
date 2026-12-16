package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_adm_mapping — MES 소스 컬럼 ↔ 챗봇 테이블 컬럼 연동 매핑 한 줄.
 *
 * <p>필드명은 ez_bot 원본 그대로(camelCase)다. 화면이 보내는 JSON 키와 매퍼의 #{} 이름이 이것이다.</p>
 */
@Data
public class BotAdmSys {
    private Long   id;
    private String mapGroupNm;  // 매핑 그룹명
    private String facCode;     // 설비코드
    private String srcDb;       // MES 소스 스키마명 (예: ez_scada, ez_own_mes)
    private String srcTable;    // MES 테이블명
    private String srcColumn;   // MES 컬럼명
    private String tgtTable;    // 챗봇 테이블명
    private String tgtColumn;   // 챗봇 컬럼명
    private String useYn;
    private String createdBy;
    private String updatedBy;
}
