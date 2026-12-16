package com.mes.common.exception;

/** 설비가 정해진 사용자가 범위 밖 설비·PLC·데이터 출처를 건드렸을 때 (2026-12-07) — BotExceptionHandler 가 403 으로 돌려준다 */
public class BotScopeDeniedException extends RuntimeException {

    public BotScopeDeniedException(String message) {
        super(message);
    }
}
