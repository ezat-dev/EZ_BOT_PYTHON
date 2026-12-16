package com.mes.common.exception;

import java.sql.SQLException;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.MissingServletRequestParameterException;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

import com.mes.common.response.ApiResponse;

/**
 * EZ BOT 관리화면(com.mes.controller.bot) 전용 예외 처리.
 *
 * <p>
 * ez_bot(JSP)의 util.BotExceptionHandler를 옮긴 것이다. 원본은 컨트롤러마다 try/catch로
 * 감싸 handle(e)를 불렀지만, 여기서는 advice 하나가 받으므로 bot 컨트롤러에 try/catch를 두지 않는다.
 * 오류 코드와 문구(INVALID_INPUT, DB 오류 번호별 안내 등)는 원본 그대로다 —
 * 테이블 스키마 관리 화면이 ALTER 실패 사유를 이 문구로 보여 준다.
 * </p>
 *
 * <p>
 * GlobalExceptionHandler보다 먼저 걸리도록 우선순위를 가장 높게 두고, 범위는 bot 컨트롤러로 한정한다.
 * </p>
 */
@RestControllerAdvice(basePackages = "com.mes.controller.bot")
@Order(Ordered.HIGHEST_PRECEDENCE)
public class BotExceptionHandler {

    private static final Logger log = LoggerFactory.getLogger(BotExceptionHandler.class);

    @ExceptionHandler(BusinessException.class)
    public ResponseEntity<ApiResponse<Void>> handleBusinessException(BusinessException e) {
        log.warn("[BOT] BusinessException: {}", e.getMessage());
        return ResponseEntity.status(HttpStatus.BAD_REQUEST)
                .body(ApiResponse.error(e.getErrorCode().getCode(), e.getMessage()));
    }

    /** 설비가 정해진 사용자가 범위 밖 설비·PLC·출처를 건드렸을 때(2026-12-07) */
    @ExceptionHandler(BotScopeDeniedException.class)
    public ResponseEntity<ApiResponse<Void>> handleScopeDenied(BotScopeDeniedException e) {
        log.warn("[BOT] 설비 범위 거부: {}", e.getMessage());
        return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", e.getMessage()));
    }

    /** 서비스에서 입력값 검증에 실패해 직접 던진 것 */

    @ExceptionHandler(IllegalArgumentException.class)
    public ResponseEntity<ApiResponse<Void>> handleIllegalArgument(IllegalArgumentException e) {
        log.warn("[BOT] IllegalArgumentException: {}", e.getMessage());
        return ResponseEntity.status(HttpStatus.BAD_REQUEST)
                .body(ApiResponse.error("INVALID_INPUT", e.getMessage()));
    }

    /** 화면이 보낸 JSON이 깨졌거나 필드 타입이 안 맞을 때(id에 문자열 등) — 서버 오류가 아니다. */
    @ExceptionHandler(HttpMessageNotReadableException.class)
    public ResponseEntity<ApiResponse<Void>> handleNotReadable(HttpMessageNotReadableException e) {
        log.warn("[BOT] HttpMessageNotReadableException: {}", e.getMessage());
        return ResponseEntity.status(HttpStatus.BAD_REQUEST)
                .body(ApiResponse.error("INVALID_INPUT", "요청 형식이 올바르지 않습니다."));
    }

    /** 필수 파라미터가 빠졌거나(?tgtTable= 없음) 타입이 안 맞을 때(id=abc) — 화면 쪽 실수라 400으로 돌려준다. */
    @ExceptionHandler({ MissingServletRequestParameterException.class, MethodArgumentTypeMismatchException.class })
    public ResponseEntity<ApiResponse<Void>> handleBadParameter(Exception e) {
        log.warn("[BOT] 잘못된 요청 파라미터: {}", e.getMessage());
        return ResponseEntity.status(HttpStatus.BAD_REQUEST)
                .body(ApiResponse.error("INVALID_INPUT", "요청 파라미터가 올바르지 않습니다: " + e.getMessage()));
    }

    @ExceptionHandler(Exception.class)
    public ResponseEntity<ApiResponse<Void>> handleException(Exception e) {
        SQLException sqlEx = findSqlException(e);
        if (sqlEx != null) {
            log.warn("[BOT] SQLException({}): {}", sqlEx.getErrorCode(), sqlEx.getMessage());
            return ResponseEntity.status(HttpStatus.BAD_REQUEST).body(handleSql(sqlEx));
        }

        log.error("[BOT] Unhandled exception", e);
        return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR)
                .body(ApiResponse.error("UNKNOWN", "알 수 없는 오류: " + e.getMessage()));
    }

    private static ApiResponse<Void> handleSql(SQLException e) {
        int code = e.getErrorCode();

        if (code == 1118) {
            return ApiResponse.error("ROW_TOO_LARGE", "행 크기 초과 (8126 bytes)\n컬럼이 너무 많습니다.");
        } else if (code == 1060) {
            return ApiResponse.error("DUPLICATE_COLUMN", "이미 존재하는 컬럼명입니다.");
        } else if (code == 1054) {
            return ApiResponse.error("UNKNOWN_COLUMN", "존재하지 않는 컬럼입니다.");
        } else if (code == 1025 || code == 1091) {
            return ApiResponse.error("DROP_FAILED", "인덱스나 FK가 걸려있어 삭제할 수 없습니다.");
        } else if (code == 1265) {
            return ApiResponse.error("DATA_TRUNCATED", "기존 데이터가 잘릴 수 있습니다.\n길이를 확인해 주세요.");
        } else if (code == 1366) {
            return ApiResponse.error("TYPE_MISMATCH", "기존 데이터와 타입이 맞지 않습니다.");
        } else {
            return ApiResponse.error("DB_ERROR", "DB 오류 (Code: " + code + ")\n" + e.getMessage());
        }
    }

    // MyBatis/스프링은 SQLException을 한두 번 감싸기 때문에 원인을 따라가 꺼낸다
    private static SQLException findSqlException(Throwable e) {
        Throwable cause = e;
        while (cause != null) {
            if (cause instanceof SQLException sqlEx) return sqlEx;
            cause = cause.getCause();
        }
        return null;
    }
}
