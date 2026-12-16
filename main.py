# ruff: noqa: E402, I001
import os
import sys
import threading

# 尽早清除 SSLKEYLOGFILE，避免 OpenSSL 在建立 HTTPS 连接时因跨 CRT 边界崩溃。
# 该变量通常由调试代理（如 Fiddler/Charles/Wireshark）设置，Python 内嵌的 OpenSSL
# 在 Windows 上不提供 OPENSSL_Applink 符号，一试写文件就会抛错退出。
# 此处仅清除当前进程的环境变量，不影响系统设置和其他进程。
_ORIG_SSLKEYLOGFILE = os.environ.pop("SSLKEYLOGFILE", None)

# 将当前工作目录设置为程序所在的目录，确保无论从哪里执行，其工作目录都正确设置为程序本身的位置，避免路径错误。
os.chdir(
    os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
)
from utils.os_flags import IS_WINDOWS

# 解决 Windows DPI 缩放问题
if IS_WINDOWS:
    from ctypes import c_void_p, windll

    try:
        # 1. 尝试 Win10 1703+ 的最强方案 (Per Monitor V2)
        # -4 对应 DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
        windll.user32.SetProcessDpiAwarenessContext(c_void_p(-4))
    except (AttributeError, OSError):
        try:
            # 2. 尝试 Win8.1+ 的方案 (Per Monitor)
            # 2 对应 PROCESS_PER_MONITOR_DPI_AWARE
            windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            try:
                # 3. 最后的兜底方案 (Win7/Vista)
                windll.user32.SetProcessDPIAware()
            except Exception:
                pass

# 先配好日志（给 "AALC" logger 挂 handler），再 import 会在 import 期就打日志的 app/config 模块，
# 否则那些启动日志会丢。
# noqa: I001 - 导入顺序有依赖：desktop_twin_env 在 import 期可能打日志，必须在 logger 之后；
# 且它必须早于 module.config，不能按字母序重排。此段不参与 ruff 排序。
from app.common.log_dispatcher import attach_ui_logging, translate_logger_message  # noqa: I001
from module.logger import log  # noqa: I001
from module.logger.my_log import Logger  # noqa: I001

Logger(translator=translate_logger_message)
attach_ui_logging()

# 桌面分身参数必须在 config 导入前解析并剥离：分身实例要强制前台输入，
# 且不能把 --desktop-twin-session 转发给同会话的其它 AALC。
import utils.desktop_twin_env  # noqa: F401, E402

# 获取管理员权限
if IS_WINDOWS:
    import pyuac

from app.language_manager import LanguageManager  # noqa: E402
from app.my_app import MainWindow  # noqa: E402
from module.config import cfg  # noqa: E402
from module.system.instance_ipc import (
    InstanceArgsBuffer,
    bind_instance_listener,
    get_instance_ipc_config,
    resolve_install_dir,
    send_args_to_existing_instance,
    serve_instance_listener,
)

if IS_WINDOWS and not pyuac.isUserAdmin():
    try:
        pyuac.runAsAdmin(False)
        sys.exit(0)
    except Exception:
        sys.exit(1)

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication

QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
QApplication.setAttribute(Qt.AA_DontCreateNativeWidgetSiblings)


# 创建一个辅助类用于在主线程处理信号
class ArgumentSignaler(QObject):
    arguments_received = Signal(list)


if __name__ == "__main__":
    if _ORIG_SSLKEYLOGFILE is not None:
        log.warning(f"检测到冲突的环境变量 SSLKEYLOGFILE={_ORIG_SSLKEYLOGFILE}，"
                     f"已在进程内清除，避免 OpenSSL 崩溃")

    ipc_address, ipc_family = get_instance_ipc_config(resolve_install_dir(main_file=__file__))

    # 桌面分身：子会话登录自启/双击启动时，若控制窗口已持有全局分身锁，
    # 当前实例必须退出，否则会占住本会话 pipe 并写共享 config.yaml。
    # 带 --desktop-twin-session 的正牌分身已在上面被识别，不走这里。
    if not utils.desktop_twin_env.in_desktop_twin():
        from utils.desktop_twin import connection_reserved
        from utils.windows_session import child_session_id

        try:
            if child_session_id() is not None and connection_reserved():
                log.info("桌面分身：子会话中已有控制窗口持有分身锁，当前实例退出")
                sys.exit(0)
        except Exception as error:
            log.debug(f"桌面分身锁探测失败，按普通实例继续：{error}")

    # 1. 尝试将参数转发给同一安装目录下的已运行实例
    # desktop_twin_env 在 import 时已剥离分身参数，这里拿到的 sys.argv[1:] 是干净的
    if send_args_to_existing_instance(ipc_address, sys.argv[1:], family=ipc_family):
        sys.exit(0)

    # 2. 绑定后立刻启动监听线程并先缓存参数，避免 MainWindow 初始化期间出现已绑定但无人 accept 的空窗
    ipc_listener = None
    try:
        ipc_listener = bind_instance_listener(ipc_address, family=ipc_family)
    except OSError as exc:
        log.error(f"绑定实例参数监听失败 ({ipc_address}): {exc}")
        if send_args_to_existing_instance(ipc_address, sys.argv[1:], family=ipc_family):
            sys.exit(0)

    args_buffer = InstanceArgsBuffer()
    if ipc_listener is not None:
        threading.Thread(
            target=serve_instance_listener,
            args=(ipc_listener, args_buffer.submit),
            daemon=True,
        ).start()

    # 3. 如果未命中已有实例，开始初始化
    if cfg.zoom_scale != 0:
        os.environ["QT_SCALE_FACTOR"] = str(cfg.zoom_scale / 100)

    app = QApplication(sys.argv)
    app.setAttribute(Qt.AA_DontCreateNativeWidgetSiblings)

    lang_manager = LanguageManager()
    lang = lang_manager.init_language()
    lang_manager.reload_translator(lang)

    # 创建主窗口
    ui = MainWindow(sys.argv)
    lang_manager.retranslate_registered()

    # 4. 接通参数监听信号并回放启动期间收到的转发参数
    signaler = ArgumentSignaler()

    def handle_args(args):
        # 处理新参数的逻辑
        args.insert(0, "aalc")
        ui.command_start(args)
        ui.restore_window()

    signaler.arguments_received.connect(handle_args)
    args_buffer.attach(signaler.arguments_received.emit)

    QTimer.singleShot(50, lambda: lang_manager.set_language(lang))

    # 桌面分身：定时复核会话身份。控制窗口退出、注销或会话身份变化后，
    # 分身里的 AALC 自动退出，避免主桌面关掉后留下孤儿进程。
    if utils.desktop_twin_env.in_desktop_twin():
        from utils.desktop_twin import SessionContext

        twin_watch = SessionContext.from_environment()

        def _check_twin_session():
            try:
                if twin_watch is not None:
                    twin_watch.check()
            except Exception as error:
                log.warning(f"桌面分身会话已失效，分身 AALC 退出：{error}")
                app.quit()

        twin_timer = QTimer()
        twin_timer.timeout.connect(_check_twin_session)
        twin_timer.start(5000)

    sys.exit(app.exec())
