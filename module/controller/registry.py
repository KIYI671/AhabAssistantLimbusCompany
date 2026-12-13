"""
游戏控制后端注册表：按“操作系统 + 是否模拟器 + 模拟器类型”选出唯一后端。

这是全仓唯一判断该用哪个后端的地方。新平台接入时向注册表登记 `BackendSpec`，
不需要改动 `tasks/` 或这里的选择逻辑。
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from utils.os_flags import OS_NAME, OsName

from .backend import BackendCapabilities, GameBackend

# 兜底的模拟器类型：当前平台没有为用户选的 `simulator_type` 登记专属后端时使用
ANY_EMULATOR: Final = -1


class UnsupportedBackendError(RuntimeError):
    """
    当前平台没有与配置匹配的后端。
    """


@dataclass(frozen=True)
class BackendSpec:
    """
    注册表中的一条后端登记。
    """

    capabilities: BackendCapabilities
    # 用配置对象构造后端，构造过程不得有副作用
    factory: Callable[[Any], GameBackend]
    # None 表示本机游戏客户端；整数对应设置里的 `simulator_type`；ANY_EMULATOR 表示兜底的通用模拟器后端
    simulator_type: int | None


class BackendRegistry:
    """
    保存已登记的后端，并按配置选出其中一个。
    """

    def __init__(self) -> None:
        self._specs: list[BackendSpec] = []

    def register(self, spec: BackendSpec) -> None:
        """
        登记后端 `spec`。

        同一平台上同一个 `simulator_type` 只能有一个后端，重复登记会抛出 `ValueError`，
        这样选择结果不依赖登记顺序。
        """
        for existing in self._specs:
            shared = existing.capabilities.platforms & spec.capabilities.platforms
            if shared and existing.simulator_type == spec.simulator_type:
                raise ValueError(
                    f"后端 {spec.capabilities.backend_id} 与 {existing.capabilities.backend_id} "
                    f"在 {sorted(shared)} 上的 simulator_type={spec.simulator_type} 冲突"
                )
        self._specs.append(spec)

    def find(self, *, simulator: bool, simulator_type: int, os_name: OsName = OS_NAME) -> BackendSpec:
        """
        返回操作系统 `os_name` 上与 `simulator`、`simulator_type` 匹配的登记。

        模拟器模式先找 `simulator_type` 完全相同的后端，找不到再用 ANY_EMULATOR 兜底；
        都没有时抛出 `UnsupportedBackendError`。
        """
        candidates = [spec for spec in self._specs if os_name in spec.capabilities.platforms]
        wanted = (simulator_type, ANY_EMULATOR) if simulator else (None,)
        for key in wanted:
            for spec in candidates:
                if spec.simulator_type == key:
                    return spec
        mode = f"模拟器类型 {simulator_type}" if simulator else "游戏客户端"
        raise UnsupportedBackendError(f"当前系统（{os_name}）暂不支持{mode}")

    def find_for(self, cfg: Any, os_name: OsName = OS_NAME) -> BackendSpec:
        """
        返回配置 `cfg` 在操作系统 `os_name` 上对应的登记，只读取 `cfg.simulator` 与 `cfg.simulator_type`。

        `cfg` 标为 Any：全局 `Config` 的字段是运行时动态属性，无法用 Protocol 静态描述。
        """
        return self.find(simulator=bool(cfg.simulator), simulator_type=int(cfg.simulator_type), os_name=os_name)


registry = BackendRegistry()

_active_lock = threading.Lock()
_active_backend: GameBackend | None = None


def register_backend(spec: BackendSpec) -> None:
    """
    向全局注册表登记后端 `spec`。
    """
    registry.register(spec)


def select_backend(cfg: Any, *, os_name: OsName = OS_NAME) -> GameBackend:
    """
    按配置 `cfg` 构造一个新的后端实例，不连接设备。
    """
    return registry.find_for(cfg, os_name).factory(cfg)


def get_active_backend(cfg: Any = None) -> GameBackend:
    """
    返回进程内正在使用的后端。

    每次调用都按当前配置重新匹配：用户在两次运行之间切换了模拟器设置时换成新后端，
    匹配结果不变时复用同一个实例（连接状态保存在实例里）。`cfg` 默认为全局配置。
    """
    global _active_backend
    if cfg is None:
        from module.config import cfg as global_cfg

        cfg = global_cfg
    spec = registry.find_for(cfg)
    with _active_lock:
        if _active_backend is None or _active_backend.capabilities != spec.capabilities:
            _active_backend = spec.factory(cfg)
        return _active_backend


def reset_active_backend() -> None:
    """
    丢弃当前后端实例，下次 `get_active_backend()` 时重新构造；不会断开已有连接。
    """
    global _active_backend
    with _active_lock:
        _active_backend = None
