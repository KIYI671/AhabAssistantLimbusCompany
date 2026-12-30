"""
游戏控制后端的能力描述与统一接口。

一个后端负责一种“连到游戏”的方式（Windows 客户端、MuMu、BlueStacks、通用 ADB……），
封装连接、启停游戏、窗口管理、截图和输入。业务层只调用这里的接口、只读 `capabilities`，
不再自己判断 `cfg.simulator`、`cfg.simulator_type` 或当前操作系统。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from utils.os_flags import OsName

if TYPE_CHECKING:
    from PIL.Image import Image

    from .input import AbstractInput

# 滑动手势的实际位移因输入通道而异（窗口消息有惯性、nemu 触控逐像素精确、minitouch 略短），
# 需要精确翻页的任务按它选用各自校准过的滑动距离。
SwipeProfile = Literal["window", "nemu", "minitouch"]


@dataclass(frozen=True)
class BackendCapabilities:
    """
    描述一个后端能做什么，业务层和界面只按这些字段决定流程与显隐。
    """

    # 注册表内的唯一标识，也写进日志方便排查
    backend_id: str
    # 给用户看的名称，用于日志和提示
    display_name: str
    # 该后端可以运行的操作系统
    platforms: frozenset[OsName]
    # 游戏运行在模拟器（安卓）里，而不是本机客户端窗口
    is_emulator: bool
    swipe_profile: SwipeProfile
    # 可以调整游戏窗口大小、位置、置顶等（只有本机客户端窗口可以）
    supports_window_resize: bool = False
    # 可以检测游戏所在显示器是否开启 HDR
    supports_hdr_check: bool = False
    # 可以读取游戏内“渲染比例”设置
    supports_render_scale_check: bool = False
    # 可以整机关闭模拟器（不只是关闭游戏）
    supports_emulator_lifecycle: bool = False
    # 通过 `bluestacks_instance_name` 设置选择模拟器实例
    supports_instance_name: bool = False


class GameBackend(ABC):
    """
    统一的游戏控制后端接口。

    构造函数不得有副作用（不连接设备、不读注册表、不启动进程）：界面会构造后端只为读取
    `capabilities`。真正的连接放在 `connect()` 里。后端持有配置对象的引用、用到时再读取字段，
    以便用户修改端口等设置后无需重建后端。
    """

    capabilities: BackendCapabilities

    @abstractmethod
    def connect(self) -> None:
        """
        建立与游戏所在设备的连接，重复调用时先断开旧连接再重连。
        """

    @abstractmethod
    def cleanup(self) -> None:
        """
        释放 `connect()` 建立的连接，没有连接时什么都不做。
        """

    @abstractmethod
    def is_connected(self) -> bool:
        """
        返回当前是否持有可用的设备连接。
        """

    @abstractmethod
    def start_game(self) -> None:
        """
        启动游戏并等到它可以被操作；游戏已在运行时直接返回。
        """

    @abstractmethod
    def stop_game(self) -> bool:
        """
        结束游戏进程，供卡死恢复与收尾动作使用。
        返回是否实际执行了关闭；游戏未运行或连接不可用时返回 False。
        """

    @abstractmethod
    def is_game_running(self) -> bool:
        """
        返回游戏是否正在运行；尚未连接时返回 False。
        """

    @abstractmethod
    def create_input_handler(self) -> "AbstractInput | None":
        """
        返回当前连接对应的点击、拖动、按键处理器；尚未连接时返回 None。
        """

    @abstractmethod
    def capture_screenshot(self, gray: bool = True) -> "Image | None":
        """
        截取一帧游戏画面，`gray` 为 True 时转为灰度图；截图失败时返回 None。

        用户主动停止产生的 `userStopError` 会继续抛出。
        """

    def prepare_window(self) -> None:
        """
        按用户设置调整游戏窗口（大小、位置、防误触）；没有窗口的后端什么都不做。
        """
        return None

    def reset_window(self, activate: bool = False) -> None:
        """
        撤销 `prepare_window()` 为防误触做的窗口改动；用户未开启防误触或后端没有窗口时什么都不做。

        `activate` 为 False 时只恢复窗口样式，不把游戏切回前台。
        """
        return None

    def unpin_window(self) -> None:
        """
        取消游戏窗口置顶，让用户在长时间等待期间可以正常使用其他窗口。
        """
        return None

    def focus_window(self) -> bool:
        """
        把游戏窗口切到前台，返回 False 表示系统拒绝了这次切换。
        """
        return True

    def get_window_id(self) -> int | None:
        """
        返回当前游戏窗口的标识，窗口重建后标识会变化；没有窗口的后端返回 None。
        """
        return None

    def is_hdr_enabled(self) -> bool:
        """
        返回游戏所在显示器是否开启了 HDR，检测失败时返回 False。
        """
        return False

    def get_rendering_scale(self) -> int | None:
        """
        返回游戏内的渲染比例设置（2 表示“低”），读取失败时返回 None。
        """
        return None

    def close_emulator(self) -> bool:
        """
        整机关闭模拟器，返回 False 表示尚未连接、没有可关闭的实例。
        """
        return False
