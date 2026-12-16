package com.mes.service.bot.ladder;

/** 펄스(에지) 종류 — 펄스 접점(LDP/LDF …)과 연산결과 펄스화(MEP/MEF)에 쓴다. 테이블의 edge 컬럼 값과 같다. */
public enum Edge {
    /** 상승(OFF→ON 순간) */
    RISING,
    /** 하강(ON→OFF 순간) */
    FALLING
}
