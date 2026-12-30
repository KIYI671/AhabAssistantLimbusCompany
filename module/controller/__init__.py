"""
游戏控制后端：窗口、截图、键鼠输入、游戏启停与模拟器连接。

业务层通过 `get_active_backend()` 拿到当前后端，只读 `capabilities`、只调 `GameBackend` 的方法。

一个后端一个包：`__init__.py` 放 `GameBackend` 子类和登记用的 `BackendSpec`，`capture.py` 截图，
`input.py` 放 `AbstractInput` 子类，连接放在 `device.py`（安卓）或 `screen.py` / `game.py`（窗口和进程）。
游戏跑在安卓里的后端继承 `android.AndroidBackend`。平台专属依赖只在方法里导入，任何系统都能导入本包。
新平台（如 macOS PlayCover）照这个布局建包，再用 `register_backend()` 登记。
"""

from .adb import ADB_SPEC
from .backend import BackendCapabilities, GameBackend, SwipeProfile
from .bluestacks import BLUESTACKS_SPEC
from .mumu import MUMU_SPEC
from .registry import (
    ANY_EMULATOR,
    BackendRegistry,
    BackendSpec,
    UnsupportedBackendError,
    get_active_backend,
    peek_active_backend,
    register_backend,
    registry,
    release_backend,
    reset_active_backend,
    select_backend,
)
from .win32 import WIN32_SPEC

for _spec in (WIN32_SPEC, MUMU_SPEC, BLUESTACKS_SPEC, ADB_SPEC):
    register_backend(_spec)

__all__ = [
    "ANY_EMULATOR",
    "BackendCapabilities",
    "BackendRegistry",
    "BackendSpec",
    "GameBackend",
    "SwipeProfile",
    "UnsupportedBackendError",
    "get_active_backend",
    "peek_active_backend",
    "register_backend",
    "registry",
    "release_backend",
    "reset_active_backend",
    "select_backend",
]
