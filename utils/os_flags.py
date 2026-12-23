import sys
from typing import Literal

OsName = Literal["windows", "macos", "linux", "other"]

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

OS_NAME: OsName = "windows" if IS_WINDOWS else "macos" if IS_MAC else "linux" if IS_LINUX else "other"
