-- 챗봇 DB 보관 기간 (2026-12-03) — ez_bot/app/core/retention.py 가 6시간마다 이 일수보다 오래된 실적·끝난 알림을 지운다.
-- 실제 현장에 적용할 때는 '0' 으로 바꿔 지우지 않게 한다.
INSERT INTO ez_bot_mes.bot_adm_config (config_key, config_value, description)
VALUES ('DATA_RETENTION_DAYS', '90', '챗봇 DB 실적·끝난 알림 보관 일수 (0이면 지우지 않음 — 실제 현장 적용 시 0으로)')
ON DUPLICATE KEY UPDATE config_value = VALUES(config_value), description = VALUES(description);
