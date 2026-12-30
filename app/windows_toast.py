try:
    from windows_toasts import (
        InteractableWindowsToaster,
        Toast,
        ToastActivatedEventArgs,
        ToastAudio,
        ToastButton,
        ToastButtonColour,
        ToastDisplayImage,
        ToastDuration,
        ToastImage,
        ToastImagePosition,
    )

    IMPORT_SUCCESS = True
except ImportError:
    IMPORT_SUCCESS = False
    from typing import TYPE_CHECKING

    if TYPE_CHECKING:
        from windows_toasts import (
            InteractableWindowsToaster,
            Toast,
            ToastActivatedEventArgs,
            ToastAudio,
            ToastButton,
            ToastButtonColour,
            ToastDisplayImage,
            ToastDuration,
            ToastImage,
            ToastImagePosition,
        )

try:
    from ..module.config import cfg
    from ..module.logger import log  # 正常导入方式
except ImportError:
    # 如果作为脚本直接运行，使用绝对路径
    import os
    import sys

    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from module.config import cfg
    from module.logger import log

import logging as _logging
import queue as _queue
import sys
import threading as _threading
import time as _time
from enum import Enum
from pathlib import Path
from typing import Callable

from PySide6.QtWidgets import QApplication

from app import mediator
from utils.os_flags import IS_WINDOWS

if IS_WINDOWS:
    import winreg

APPID = "AALC_Notification"
"""注册表内的应用ID"""
APPNAME = "AALC"
"""显示的通知名称"""
ICONPATH = r"assets\logo\my_icon.png"
"""图标路径"""


class TemplateToast(Enum):
    """通知模板"""

    NoneTemplate = 0
    TestTemplate = 1
    NormalTemplate = 2


def _register_hkey(appId: str = APPID, appName: str = APPNAME, iconPath: Path | None = None):
    """实际注册行为"""
    winreg.ConnectRegistry(None, winreg.HKEY_CURRENT_USER)
    keyPath = f"SOFTWARE\\Classes\\AppUserModelId\\{appId}"
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, keyPath) as masterKey:
        winreg.SetValueEx(masterKey, "DisplayName", 0, winreg.REG_SZ, appName)
        if iconPath:
            winreg.SetValueEx(masterKey, "IconUri", 0, winreg.REG_SZ, str(iconPath))


def _register_toast(key_name: str = APPID, app_name: str = APPNAME, icon_path: str = ICONPATH) -> bool:
    """注册通知"""
    try:
        relative_path = icon_path

        absolute_path = Path(relative_path).resolve()

        _register_hkey(key_name, app_name, absolute_path)
        log.debug(f"成功注册 AALC Toast, 图标路径: {absolute_path}")
        return True

    except Exception as e:
        log.error(f"通过注册表注册通知时出错: {type(e)}: {e}")
        return False


def unregister_toast(appId: str = APPID):
    """注销注册的通知"""
    _unregister_toast(appId)


def _unregister_toast(appId: str):
    """实际注销行为"""
    keyPath = "SOFTWARE\\Classes\\AppUserModelId\\"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, keyPath) as uperKey:
            winreg.DeleteKey(uperKey, appId)
    except Exception as e:
        log.error(f"通过注册表注销通知时出错: {type(e)}: {e}")


def _send_template_toast(
    title: str = "AALC",
    msg: str | list[str] = "默认消息",
    app_name: str = APPNAME,
    app_id: str = APPID,
    icon_path: str = ICONPATH,
    template: TemplateToast = TemplateToast.NoneTemplate,
    on_activated: Callable | None = None,
    **kwargs,
) -> bool:
    """发送模板通知"""
    try:
        _register_toast(app_id, app_name, icon_path)
        if template is TemplateToast.TestTemplate:
            _test_template_toast(title, msg, app_id, on_activated)
        elif template is TemplateToast.NormalTemplate:
            _normal_template_toast(title, msg, app_id, on_activated, **kwargs)
        log.debug(f"发送模板通知成功: {template.name}")
        return True
    except Exception as e:
        log.error(f"发送模板通知失败: {type(e)}: {e}")
        return False


def _normal_template_toast(title, msg, app_id, on_activated, **kwargs):
    """常用的模板通知"""
    toaster = InteractableWindowsToaster("AALC", app_id)
    toaster.clear_toasts()
    hero_image = ToastDisplayImage.fromPath(imagePath=ICONPATH, position=ToastImagePosition.Hero)

    def on_click(args: ToastActivatedEventArgs):
        log.debug(f"用户点击了通知，参数: {args.arguments}, 输入: {args.inputs}")
        if args.arguments == "close":
            mediator.kill_signal.emit()

    confirm_botton = ToastButton(content=QApplication.translate("WindowsToast", "知道了"), arguments="confirm")
    close_botton = ToastButton(
        content=QApplication.translate("WindowsToast", "关闭 AALC"),
        arguments="close",
        colour=ToastButtonColour.Red,
    )
    toast = Toast(
        text_fields=[title, msg] if isinstance(msg, str) else [title] + msg,
        duration=ToastDuration.Default,
        images=[hero_image],
        actions=[confirm_botton, close_botton],
    )

    toast.on_activated = on_activated if on_activated is not None else on_click
    toaster.show_toast(toast)


def _test_template_toast(title, msg, app_id, on_activated):
    """测试用的模板通知
    展示了各种功能"""
    # 创建通知管理器
    toaster = InteractableWindowsToaster("AALC", app_id)
    # 清除之前的通知以刷新通知名称和图标
    toaster.clear_toasts()
    # 创建图标, *altText* 是无障碍阅读器使用的文本
    # 无位置参数为默认位置, 即通知内容中
    image1 = ToastDisplayImage.fromPath(imagePath=ICONPATH, altText="这是一个图标")
    # Hero 位置为通知上方的大图
    image2 = ToastDisplayImage.fromPath(imagePath=ICONPATH, position=ToastImagePosition.Hero)
    # AppLogo 位置为通知左侧的小图
    image3 = ToastDisplayImage.fromPath(imagePath=ICONPATH, position=ToastImagePosition.AppLogo)
    # 按钮的图标 压缩为16x16
    botton_image = ToastImage(ICONPATH)
    # 创建按钮, *tooltip* 为无障碍阅读器使用的文本
    # arguments 是用户点击按钮时传递的参数
    botton1 = ToastButton(
        content="都是你的错",
        arguments="action=botton1",
        image=botton_image,
        tooltip="点我点我",
    )
    # colour 定义按钮颜色 有默认, 绿色, 红色三种
    botton2 = ToastButton(
        content="以实玛丽",
        arguments="action=botton2",
        image=botton_image,
        colour=ToastButtonColour.Green,
    )
    botton3 = ToastButton(
        content="伊莎玛拉",
        arguments="action=botton3",
        image=botton_image,
        colour=ToastButtonColour.Red,
    )
    # inContextMenu 定义按钮是否放在右上角的菜单中, 对于旧版本的 Windows (8+), 该按钮会被放置在通知下方, 即正常按钮的位置
    hide_botton = ToastButton(
        content="亚哈",
        arguments="action=hide",
        inContextMenu=True,
        image=botton_image,
        colour=ToastButtonColour.Red,
    )
    # 构建通知
    toast = Toast(
        text_fields=[title],
        duration=ToastDuration.Default,
        images=[image1, image2, image3],
        actions=[botton1, botton2, botton3, hide_botton],
    )
    # 添加发送通知时的音频
    if cfg.resonate_with_Ahab:
        from random import randint

        toast.audio = ToastAudio(Path(r"assets\audio\This_is_all_your_fault_" + f"{randint(1, 4)}.mp3"))

    # 定义回调函数
    def on_click(args: ToastActivatedEventArgs):
        log.info(f"用户点击了通知，参数: {args.arguments}, 输入: {args.inputs}")

    # 设置回调函数
    if on_activated is not None:
        toast.on_activated = on_activated
    else:
        toast.on_activated = on_click

    if isinstance(msg, str):
        toast.text_fields.append(msg)
    else:
        toast.text_fields += msg

    # 发送通知
    toaster.show_toast(toast)


def send_toast(
    title: str,
    msg: str | list[str],
    app_name: str = APPNAME,
    app_id: str = APPID,
    icon_path: str = ICONPATH,
    template: TemplateToast = TemplateToast.NoneTemplate,
    on_activated: Callable | None = None,
    **kwargs,
) -> bool:
    """发送 Windows 通知
    Args:
        title (str): 通知标题
        msg (str | list[str]): 通知内容，支持多行 ( Windows 最多2行)
        app_name (str, optional): 应用名称.
        app_id (str, optional): 应用ID.
        icon_path (str, optional): 图标路径.
        template (TemplateToast, optional): 使用的模板.
        on_activated (Callable, optional): 用户点击通知时的回调函数.
        **kwargs: 其他参数，传递给模板函数.
    Returns:
        bool: 发送是否成功
    """
    if IMPORT_SUCCESS is False:
        return True
    if template is not TemplateToast.NoneTemplate:
        title = QApplication.translate("WindowsToast", title)
        if isinstance(msg, str):
            msg = QApplication.translate("WindowsToast", msg)
        else:
            for index, content in enumerate(msg):
                msg[index] = QApplication.translate("WindowsToast", content)

        return _send_template_toast(title, msg, app_name, app_id, icon_path, template, on_activated, **kwargs)

    try:
        _register_toast(app_id, app_name, icon_path)

        return True
    except Exception as e:
        log.error(f"发送 Windows 通知失败: {type(e)}: {e}")

        return False


class _DingTalkNotifier(_logging.Filter):
    """纯 Python 钉钉异步推送器，支持任务完成、报错/异常、定时启动前、日志条数与关键词触发。"""

    def __init__(self) -> None:
        super().__init__()
        self._queue: _queue.Queue[str] = _queue.Queue(maxsize=64)
        self._worker_started = False
        self._lock = _threading.Lock()
        self._log_count = 0
        self._last_error_ts = 0.0
        self._last_scheduled_ts = 0.0
        self._last_keyword_ts = 0.0

    def _ensure_worker(self) -> None:
        if self._worker_started:
            return
        with self._lock:
            if self._worker_started:
                return
            thread = _threading.Thread(target=self._run_worker, name="DingTalkNotifier", daemon=True)
            thread.start()
            self._worker_started = True

    def _run_worker(self) -> None:
        from module.notify import load_dingtalk_settings, send_dingtalk_message

        while True:
            content = self._queue.get()
            try:
                settings = load_dingtalk_settings()
                if settings.webhook:
                    send_dingtalk_message(settings.webhook, settings.secret, content)
            except Exception:
                pass
            finally:
                self._queue.task_done()

    def enqueue(self, msg: str, *, bypass_filter: bool = False) -> bool:
        if not bool(cfg.get_value("dingtalk_notify_enabled", True)):
            return False
        from module.notify import format_message_with_logs, load_dingtalk_settings, should_send_message

        settings = load_dingtalk_settings()
        if not settings.webhook:
            return False
        if not bypass_filter and not should_send_message(msg, settings):
            return False
        prepared = format_message_with_logs(msg, settings)
        if not prepared:
            return False
        self._ensure_worker()
        try:
            self._queue.put_nowait(prepared)
            return True
        except _queue.Full:
            return False

    def filter(self, record: _logging.LogRecord) -> bool:
        try:
            if not bool(cfg.get_value("dingtalk_notify_enabled", True)):
                return True
            from module.notify import load_dingtalk_settings, parse_keywords

            settings = load_dingtalk_settings()
            if not settings.webhook:
                return True

            msg = record.getMessage()
            now = _time.monotonic()

            if settings.notify_on_error and record.levelno >= _logging.ERROR and now - self._last_error_ts >= 30.0:
                self._last_error_ts = now
                self.enqueue(f"【AALC】运行报错：{msg[:240]}", bypass_filter=True)

            if settings.notify_before_scheduled and (
                ("接收到命令行参数" in msg and "autodaily" in msg) or "开始通过命令行参数启动程序" in msg
            ):
                if now - self._last_scheduled_ts >= 60.0:
                    self._last_scheduled_ts = now
                    self.enqueue("【AALC】定时任务即将开始执行", bypass_filter=True)

            if settings.notify_on_log_count and record.levelno >= _logging.INFO:
                self._log_count += 1
                threshold = max(1, int(settings.log_count_threshold))
                if self._log_count >= threshold:
                    self._log_count = 0
                    self.enqueue(f"【AALC】已新增 {threshold} 条运行日志（最新：{msg[:120]}）", bypass_filter=True)

            if settings.notify_on_keyword and settings.keyword:
                keywords = parse_keywords(settings.keyword)
                if any(kw in msg for kw in keywords) and now - self._last_keyword_ts >= 15.0:
                    self._last_keyword_ts = now
                    self.enqueue(f"【AALC】日志命中关键词触发：{msg[:200]}", bypass_filter=True)
        except Exception:
            pass
        return True


_dingtalk_notifier = _DingTalkNotifier()
log.addFilter(_dingtalk_notifier)

_orig_send_toast = send_toast


def send_toast(
    title: str,
    msg: str | list[str],
    app_name: str = APPNAME,
    app_id: str = APPID,
    icon_path: str = ICONPATH,
    template: TemplateToast = TemplateToast.NoneTemplate,
    on_activated: Callable | None = None,
    **kwargs,
) -> bool:
    result = _orig_send_toast(title, msg, app_name, app_id, icon_path, template, on_activated, **kwargs)
    try:
        if template is not TemplateToast.TestTemplate:
            body_text = "\n".join(msg) if isinstance(msg, list) else str(msg)
            _dingtalk_notifier.enqueue(f"【AALC】{title}\n{body_text}".strip())
    except Exception:
        pass
    return result


if __name__ == "__main__":
    send_toast(
        "运行结束",
        ["第一行", "第二行", "第三行"],
        template=TemplateToast.TestTemplate,
    )

    # sleep(5)
    # unregister_toast(APPID)
