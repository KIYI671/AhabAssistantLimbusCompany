"""钉钉自定义机器人配置读写、MAA 风格触发规则与测试发送（兼容 %LOCALAPPDATA%/AALCNotify/dingtalk.json）。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

DINGTALK_WEBHOOK_PREFIX = "https://oapi.dingtalk.com/robot/send?access_token="

_NOISE_LOG_TOKENS = (
    "目标图片：",
    "点击位置:",
    "匹配目标特征图片：",
    "图片缓存已清除",
)


@dataclass
class DingTalkSettings:
    webhook: str = ""
    secret: str = ""
    notify_on_complete: bool = True
    notify_on_error: bool = True
    notify_on_stall: bool = False
    notify_before_scheduled: bool = False
    notify_on_log_count: bool = False
    log_count_threshold: int = 50
    notify_on_keyword: bool = False
    keyword: str = ""
    include_recent_logs: bool = False


def get_dingtalk_config_path() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "AALCNotify" / "dingtalk.json"
    return Path.home() / ".aalc_notify" / "dingtalk.json"


def normalize_dingtalk_webhook(raw: str) -> str:
    """支持输入完整 Webhook URL 或仅输入 access_token。"""
    text = (raw or "").strip()
    if not text:
        return ""
    if text.startswith(("http://", "https://")):
        return text
    if text.startswith("access_token="):
        text = text.split("=", 1)[1].strip()
    return f"{DINGTALK_WEBHOOK_PREFIX}{text}"


def load_dingtalk_settings(config_path: Path | None = None) -> DingTalkSettings:
    path = config_path or get_dingtalk_config_path()
    if not path.is_file():
        return DingTalkSettings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return DingTalkSettings()
        threshold = data.get("log_count_threshold", 50)
        try:
            threshold = max(1, int(threshold))
        except (TypeError, ValueError):
            threshold = 50
        return DingTalkSettings(
            webhook=str(data.get("webhook", "") or "").strip(),
            secret=str(data.get("secret", "") or "").strip(),
            notify_on_complete=bool(data.get("notify_on_complete", True)),
            notify_on_error=bool(data.get("notify_on_error", True)),
            notify_on_stall=bool(data.get("notify_on_stall", False)),
            notify_before_scheduled=bool(data.get("notify_before_scheduled", False)),
            notify_on_log_count=bool(data.get("notify_on_log_count", False)),
            log_count_threshold=threshold,
            notify_on_keyword=bool(data.get("notify_on_keyword", False)),
            keyword=str(data.get("keyword", "") or "").strip(),
            include_recent_logs=bool(data.get("include_recent_logs", False)),
        )
    except Exception:
        return DingTalkSettings()


def save_dingtalk_settings(settings: DingTalkSettings, config_path: Path | None = None) -> Path:
    path = config_path or get_dingtalk_config_path()
    existing: dict = {}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except Exception:
            existing = {}

    payload = asdict(settings)
    payload["webhook"] = normalize_dingtalk_webhook(settings.webhook)
    payload["secret"] = (settings.secret or "").strip()
    payload["log_count_threshold"] = max(1, int(settings.log_count_threshold or 50))
    payload["keyword"] = (settings.keyword or "").strip()
    existing.update(payload)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_dingtalk_config(config_path: Path | None = None) -> tuple[str, str]:
    settings = load_dingtalk_settings(config_path)
    return settings.webhook, settings.secret


def save_dingtalk_config(webhook: str, secret: str, config_path: Path | None = None) -> Path:
    settings = load_dingtalk_settings(config_path)
    settings.webhook = webhook
    settings.secret = secret
    return save_dingtalk_settings(settings, config_path)


def build_signed_url(webhook: str, secret: str, *, timestamp_ms: int | None = None) -> str:
    """按钉钉自定义机器人加签协议拼接 timestamp 与 sign 参数。"""
    url = normalize_dingtalk_webhook(webhook)
    sec = (secret or "").strip()
    if not url or not sec:
        return url
    ts = str(int(time.time() * 1000) if timestamp_ms is None else int(timestamp_ms))
    string_to_sign = f"{ts}\n{sec}".encode("utf-8")
    digest = hmac.new(sec.encode("utf-8"), string_to_sign, digestmod=hashlib.sha256).digest()
    sign = base64.b64encode(digest).decode("utf-8")
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}{urlencode({'timestamp': ts, 'sign': sign})}"


def should_send_message(message: str, settings: DingTalkSettings) -> bool:
    """按 MAA 风格勾选条件判断该条内部监控消息是否应当发送。"""
    text = str(message or "")
    if any(tok in text for tok in ("没有新日志", "停滞")):
        return settings.notify_on_stall
    if any(tok in text for tok in ("错误", "异常", "闪退", "卡死重启", "失败")):
        return settings.notify_on_error
    if any(tok in text for tok in ("所有任务已完成", "已完成", "运行结束")):
        return settings.notify_on_complete
    return True


def read_recent_log_lines(log_path: Path | None = None, max_lines: int = 10) -> list[str]:
    """读取最近若干条非噪声的关键日志，用于“附带先前日志”。"""
    path = log_path or Path("./logs/debugLog.log")
    if not path.is_file():
        return []
    try:
        raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    kept: list[str] = []
    for line in reversed(raw_lines[-300:]):
        if not any(level in line for level in ("[INFO]", "[WARNING]", "[ERROR]", "[CRITICAL]")):
            continue
        if any(noise in line for noise in _NOISE_LOG_TOKENS):
            continue
        kept.append(line.strip())
        if len(kept) >= max_lines:
            break
    kept.reverse()
    return kept


def format_message_with_logs(
    message: str,
    settings: DingTalkSettings,
    *,
    log_path: Path | None = None,
    max_lines: int = 10,
) -> str:
    text = str(message or "")
    if not settings.include_recent_logs or "最近日志：" in text:
        return text
    recent = read_recent_log_lines(log_path=log_path, max_lines=max_lines)
    if not recent:
        return text
    return f"{text}\n\n最近日志：\n" + "\n".join(recent)


def parse_keywords(raw: str) -> list[str]:
    if not raw:
        return []
    parts = raw.replace("，", ",").replace("\n", ",").split(",")
    return [p.strip() for p in parts if p.strip()]


def send_dingtalk_message(
    webhook: str,
    secret: str,
    content: str,
    *,
    timeout: float = 10.0,
) -> tuple[bool, str]:
    """向钉钉发送文本消息，返回 (是否成功, 提示信息)。"""
    url = build_signed_url(webhook, secret)
    if not url:
        return False, "请先填写 Webhook 地址或 access_token"

    payload = json.dumps(
        {
            "msgtype": "text",
            "text": {"content": content},
        },
        ensure_ascii=False,
    ).encode("utf-8")
    req = Request(url, data=payload, headers={"Content-Type": "application/json; charset=utf-8"}, method="POST")
    try:
        with urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
        result = json.loads(body)
        if isinstance(result, dict) and result.get("errcode") == 0:
            return True, "发送成功！"
        errmsg = result.get("errmsg", body) if isinstance(result, dict) else body
        return False, f"钉钉返回错误：{errmsg}"
    except HTTPError as exc:
        return False, f"HTTP 请求失败（{exc.code}）"
    except URLError as exc:
        return False, f"网络连接失败：{exc.reason}"
    except Exception as exc:
        return False, f"发送失败：{exc}"


def send_dingtalk_test_message(
    webhook: str,
    secret: str,
    *,
    timeout: float = 10.0,
) -> tuple[bool, str]:
    ok, msg = send_dingtalk_message(webhook, secret, "【AALC】钉钉通知测试消息，配置正常！", timeout=timeout)
    return ok, ("测试消息发送成功！" if ok else msg)
