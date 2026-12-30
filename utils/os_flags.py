"""
当前操作系统标志。

只依赖标准库 `sys`，供 `module/controller/`、`module/system/` 按平台挑选实现；
业务层（`tasks/`）不直接读取这些标志，而是询问后端能力。
"""

import sys
from typing import Literal

OsName = Literal["windows", "macos", "linux", "other"]

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

OS_NAME: OsName = "windows" if IS_WINDOWS else "macos" if IS_MAC else "linux" if IS_LINUX else "other"
