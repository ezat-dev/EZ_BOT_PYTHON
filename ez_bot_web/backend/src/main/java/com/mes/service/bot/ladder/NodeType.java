package com.mes.service.bot.ladder;

/** 조건 트리 노드 종류 — bot_adm_plc_condition_node.node_type 값과 같다. */
public enum NodeType {
    /** 자식 둘을 직렬로(모두 참) */
    AND,
    /** 자식 둘을 병렬로(하나라도 참) */
    OR,
    /** a접점 (LD/AND/OR, 펄스면 edge가 붙는다) */
    CONTACT,
    /** b접점 (LDI/ANI/ORI) */
    NOT_CONTACT,
    /** 비교 접점 (LD=, AND>, ORD&lt;&gt; …) */
    COMPARE,
    /** 자식 하나의 반전 (INV) */
    NOT,
    /** 자식 하나의 펄스화 (MEP/MEF — edge가 붙는다) */
    PULSE
}
