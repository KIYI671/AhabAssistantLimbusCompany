from module.notify import (
    DINGTALK_WEBHOOK_PREFIX,
    DingTalkSettings,
    build_signed_url,
    format_message_with_logs,
    load_dingtalk_settings,
    normalize_dingtalk_webhook,
    parse_keywords,
    save_dingtalk_settings,
    should_send_message,
)


def test_normalize_and_sign_webhook():
    token = "abc123token"
    assert normalize_dingtalk_webhook(token) == f"{DINGTALK_WEBHOOK_PREFIX}{token}"
    assert normalize_dingtalk_webhook(f"access_token={token}") == f"{DINGTALK_WEBHOOK_PREFIX}{token}"

    signed = build_signed_url(token, "SECtestsecret", timestamp_ms=1700000000000)
    assert signed.startswith(f"{DINGTALK_WEBHOOK_PREFIX}{token}&")
    assert "timestamp=1700000000000" in signed
    assert "sign=" in signed


def test_save_and_load_dingtalk_settings(tmp_path):
    cfg_path = tmp_path / "dingtalk.json"
    saved = DingTalkSettings(
        webhook="my_token",
        secret="SEC123",
        notify_on_complete=True,
        notify_on_error=False,
        notify_on_stall=True,
        notify_before_scheduled=True,
        notify_on_log_count=True,
        log_count_threshold=25,
        notify_on_keyword=True,
        keyword="超时，错误",
        include_recent_logs=True,
    )
    save_dingtalk_settings(saved, config_path=cfg_path)
    loaded = load_dingtalk_settings(config_path=cfg_path)

    assert loaded.webhook == f"{DINGTALK_WEBHOOK_PREFIX}my_token"
    assert loaded.secret == "SEC123"
    assert loaded.notify_on_error is False
    assert loaded.notify_on_stall is True
    assert loaded.log_count_threshold == 25
    assert parse_keywords(loaded.keyword) == ["超时", "错误"]


def test_should_send_message_and_recent_logs(tmp_path):
    settings = DingTalkSettings(
        notify_on_complete=False,
        notify_on_error=True,
        notify_on_stall=False,
        include_recent_logs=True,
    )
    assert should_send_message("所有任务已完成", settings) is False
    assert should_send_message("任务执行失败", settings) is True
    assert should_send_message("长时间没有新日志", settings) is False

    log_file = tmp_path / "debugLog.log"
    log_file.write_text(
        "[INFO] 开始执行 体力换饼\n[DEBUG] 目标图片：foo.png\n[ERROR] 执行失败\n",
        encoding="utf-8",
    )
    formatted = format_message_with_logs("【AALC】告警", settings, log_path=log_file)
    assert "开始执行 体力换饼" in formatted
    assert "执行失败" in formatted
    assert "目标图片：" not in formatted
