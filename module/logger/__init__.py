import logging

# "AALC" logger 的控制台与文件 handler 由入口构造 module.logger.my_log.Logger() 时挂上，
# UI 日志面板 handler 由 app.common.log_dispatcher.attach_ui_logging() 挂载。
# 这里只按名取它、不构造，所以业务模块 `from module.logger import log` 不会顺带初始化日志 handler。
log = logging.getLogger("AALC")

__all__ = ["log"]
