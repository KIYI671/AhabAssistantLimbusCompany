"""
游戏控制后端注册表：按“操作系统 + 是否模拟器 + 模拟器类型”选出唯一后端。

这是全仓唯一判断该用哪个后端的地方。新平台接入时向注册表登记 `BackendSpec`，
不需要改动 `tasks/` 或这里的选择逻辑。
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from module.logger import log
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

    每次调用都按当前配置重新匹配：用户在两次运行之间切换了模拟器设置时换成新后端并释放旧后端的连接，
    匹配结果不变时复用同一个实例（连接状态保存在实例里）。`cfg` 默认为全局配置。
    """
    global _active_backend
    if cfg is None:
        from module.config import cfg as global_cfg

        cfg = global_cfg
    spec = registry.find_for(cfg)
    with _active_lock:
        previous = _active_backend
        if previous is not None and previous.capabilities == spec.capabilities:
            return previous
        current = _active_backend = spec.factory(cfg)
    # 在锁外释放：断开连接可能要等模拟器响应，不能阻塞其他线程取后端
    if previous is not None:
        try:
            previous.cleanup()
        except Exception:
            log.exception(f"切换后端时释放{previous.capabilities.display_name}的连接失败")
    return current


def peek_active_backend() -> GameBackend | None:
    """
    返回正在使用的后端实例，不按配置重新匹配；还没有创建过后端时返回 None。

    用于停止任务：用户在任务运行期间改了设置时，仍然作用于实际在运行的那个后端。
    """
    with _active_lock:
        return _active_backend


def release_backend(backend: GameBackend) -> None:
    """
    恢复游戏窗口样式（不切回前台）并释放连接，任一步失败只记录日志。用于停止任务和任务异常退出。
    """
    name = backend.capabilities.display_name
    try:
        backend.reset_window(activate=False)
    except Exception:
        log.exception(f"恢复{name}的游戏窗口失败")
    try:
        backend.cleanup()
    except Exception:
        log.exception(f"释放{name}的连接失败")


def reset_active_backend() -> None:
    """
    丢弃当前后端实例，下次 `get_active_backend()` 时重新构造；不会断开已有连接。
    """
    global _active_backend
    with _active_lock:
        _active_backend = None
