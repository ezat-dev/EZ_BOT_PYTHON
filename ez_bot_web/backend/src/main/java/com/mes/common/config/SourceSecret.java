package com.mes.common.config;

import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.Base64;

import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

/**
 * 연동 출처(bot_adm_source) 계정·비밀번호 암호화 (2026-12-22 — 화면에서 입력, 저장은 암호화)
 *
 * <p>형식 "v1:" + base64(IV 12바이트 + 암호문 + 태그 16바이트), AES-256-GCM.
 * 키는 .env SOURCE_SECRET_KEY(base64 32바이트) — Python app/core/source_secret.py 와 같은 키·형식.</p>
 * <p>값은 로그·오류 문구에 쓰지 않는다.</p>
 */
@Component
public class SourceSecret {

    public static final String PREFIX = "v1:";
    public static final String KEY_ENV = "SOURCE_SECRET_KEY";
    private static final SecureRandom RANDOM = new SecureRandom();

    @Autowired
    private SecretEnv secretEnv;

    public boolean configured() {
        try {
            key();
            return true;
        } catch (IllegalStateException e) {
            return false;
        }
    }

    private byte[] key() {
        String raw = secretEnv.get(KEY_ENV);
        if (raw == null || raw.isBlank()) throw new IllegalStateException("암호화 키(.env " + KEY_ENV + ")가 없습니다.");
        byte[] k;
        try {
            k = Base64.getDecoder().decode(raw.trim());
        } catch (IllegalArgumentException e) {
            throw new IllegalStateException("암호화 키(.env " + KEY_ENV + ") 형식이 올바르지 않습니다.");
        }
        if (k.length != 32) throw new IllegalStateException("암호화 키(.env " + KEY_ENV + ")는 32바이트여야 합니다.");
        return k;
    }

    public static boolean isEncrypted(String v) {
        return v != null && v.startsWith(PREFIX);
    }

    public String encrypt(String plain) {
        try {
            byte[] iv = new byte[12];
            RANDOM.nextBytes(iv);
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(key(), "AES"), new GCMParameterSpec(128, iv));
            byte[] ct = c.doFinal(plain.getBytes(StandardCharsets.UTF_8));
            byte[] out = new byte[iv.length + ct.length];
            System.arraycopy(iv, 0, out, 0, iv.length);
            System.arraycopy(ct, 0, out, iv.length, ct.length);
            return PREFIX + Base64.getEncoder().encodeToString(out);
        } catch (IllegalStateException e) {
            throw e;
        } catch (Exception e) {
            throw new IllegalStateException("계정을 암호화하지 못했습니다.");
        }
    }

    /** 암호문 → 평문. 암호문 형식이 아니면(예전 평문) 그대로, 비었으면 null. */
    public String decrypt(String v) {
        if (v == null || v.isEmpty()) return null;
        if (!isEncrypted(v)) return v;
        try {
            byte[] data = Base64.getDecoder().decode(v.substring(PREFIX.length()));
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.DECRYPT_MODE, new SecretKeySpec(key(), "AES"), new GCMParameterSpec(128, data, 0, 12));
            return new String(c.doFinal(Arrays.copyOfRange(data, 12, data.length)), StandardCharsets.UTF_8);
        } catch (IllegalStateException e) {
            throw e;
        } catch (Exception e) {
            throw new IllegalStateException("저장된 계정을 풀지 못했습니다(암호화 키가 바뀌었을 수 있습니다).");
        }
    }
}
