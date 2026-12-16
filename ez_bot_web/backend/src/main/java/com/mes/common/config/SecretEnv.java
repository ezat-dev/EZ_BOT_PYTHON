package com.mes.common.config;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.util.HashMap;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/**
 * 비밀값(외부 DB 계정·API 키) 읽기 — 표(DB)에는 키 이름만 두고 값은 여기서 찾는다 (2026-11-28).
 *
 * <ol>
 *   <li>실행 환경변수 (run-backend.bat 의 set …)</li>
 *   <li>ez_bot/.env (Python 과 같은 파일 — 비밀을 한 곳에 둔다). 경로: ezbot.env-file (기본 ../../ez_bot/.env)</li>
 * </ol>
 * 값은 로그·응답에 쓰지 않는다. 화면에는 {@link #has} 로 "있음/없음"만 알려 준다.
 * .env 는 바뀐 시각을 보고 다시 읽는다(재시작 없이 키 추가 반영).
 */
@Component
public class SecretEnv {

    private static final Logger log = LoggerFactory.getLogger(SecretEnv.class);

    private final Path envFile;
    private Map<String, String> fileValues = Map.of();
    private FileTime loadedAt;

    public SecretEnv(@Value("${ezbot.env-file:../../ez_bot/.env}") String envFile) {
        this.envFile = Path.of(envFile).toAbsolutePath().normalize();
        if (!Files.exists(this.envFile)) {
            log.warn("[SecretEnv] .env 파일이 없습니다: {} — 실행 환경변수만 씁니다", this.envFile);
        }
    }

    /** 키 값 — 없으면 null */
    public String get(String key) {
        if (key == null || key.isBlank()) return null;
        String v = System.getenv(key);
        if (v != null && !v.isEmpty()) return v;
        v = file().get(key);
        return v == null || v.isEmpty() ? null : v;
    }

    public boolean has(String key) {
        return get(key) != null;
    }

    private synchronized Map<String, String> file() {
        try {
            if (!Files.exists(envFile)) return Map.of();
            FileTime t = Files.getLastModifiedTime(envFile);
            if (loadedAt == null || !loadedAt.equals(t)) {
                fileValues = parse(Files.readString(envFile, StandardCharsets.UTF_8));
                loadedAt = t;
            }
        } catch (IOException e) {
            log.warn("[SecretEnv] .env 를 읽지 못했습니다: {}", e.getClass().getSimpleName());
        }
        return fileValues;
    }

    /** KEY=VALUE 줄만 읽는다. # 주석, 앞의 export, 감싼 따옴표를 처리한다. */
    static Map<String, String> parse(String text) {
        Map<String, String> out = new HashMap<>();
        for (String raw : text.split("\\r?\\n")) {
            String line = raw.strip();
            if (line.isEmpty() || line.startsWith("#")) continue;
            if (line.startsWith("export ")) line = line.substring(7).strip();
            int eq = line.indexOf('=');
            if (eq <= 0) continue;
            String k = line.substring(0, eq).strip();
            String v = line.substring(eq + 1).strip();
            if (v.length() >= 2 && ((v.startsWith("\"") && v.endsWith("\"")) || (v.startsWith("'") && v.endsWith("'")))) {
                v = v.substring(1, v.length() - 1);
            }
            out.put(k, v);
        }
        return out;
    }
}
