package com.mes.service.bot.ladder;

/**
 * 명령의 역할 — 파서가 그 명령을 만났을 때 스택에서 무엇을 할지.
 *
 * <p>
 * 명령 이름(LD, LDP, MOV …)과 역할의 연결은 PLC 명령 세트별로 bot_adm_plc_instruction 테이블에서 관리한다.
 * 역할 자체는 코드다 — 기존 역할로 표현되는 명령은 테이블에 등록만 하면 되고, 완전히 새로운 동작이 필요할 때만
 * 여기에 역할을 추가한다. 값은 테이블의 role 컬럼 문자열과 같다.
 * </p>
 */
public enum InstructionRole {
    /** 새 블록을 여는 접점 (LD, LDI, LDP, LDF) — 옵션: negated, edge */
    LOAD,
    /** 직렬 접점 (AND, ANI, ANDP, ANDF) */
    AND,
    /** 병렬 접점 (OR, ORI, ORP, ORF) */
    OR,
    /** 새 블록을 여는 비교 (LD=, LDD&lt;&gt; …) — 옵션: compareOp, compareSize. 다음 줄의 디바이스를 S2로 소비한다 */
    COMPARE_LOAD,
    /** 직렬 비교 (AND&gt; …) */
    COMPARE_AND,
    /** 병렬 비교 (OR&lt;= …) */
    COMPARE_OR,
    /** 블록 직렬 결합 (ANB) */
    BLOCK_AND,
    /** 블록 병렬 결합 (ORB) */
    BLOCK_OR,
    /** 분기 저장 (MPS) */
    PUSH,
    /** 분기 읽기 (MRD) */
    READ,
    /** 분기 꺼내기 (MPP) */
    POP,
    /** 출력 — 옵션: outputType(OUT/SET/RST/FF/PLS/PLF) */
    OUTPUT,
    /** 연산결과 반전 (INV) */
    INVERT,
    /** 연산결과 펄스화 (MEP, MEF) — 옵션: edge */
    PULSE,
    /** 마스터 컨트롤 시작 (MC) — 현재 조건이 MCR까지의 모든 출력에 AND로 걸린다 */
    MASTER_ON,
    /** 마스터 컨트롤 해제 (MCR) */
    MASTER_OFF,
    /** 응용명령 (MOV, BMOVP, +, FLT, END …) — 조건 트리에는 넣지 않고 렁 끝으로 본다 */
    APPLICATION,
    /** 아무 영향 없음 (NOP 등) */
    IGNORE
}
