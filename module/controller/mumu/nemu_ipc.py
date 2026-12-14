"""
MuMu 12 的 nemu IPC：加载 external_renderer_ipc.dll，连接实例，读分辨率、截图，注入触控、按键和文字。
"""

import asyncio
import ctypes
import os
import sys
import threading
from collections.abc import Callable
from functools import partial
from typing import Any

import cv2
import numpy as np

from module.config import cfg
from module.logger import log

from .manager import MuMuManager

SUPPORTED_DLL_VERSIONS = ("12.0", "15.0")
CONNECT_RETRY_THRESHOLD = 3
_ADAPTED_WINDOW_HEIGHTS = (720, 900, 1080, 1440, 1800, 2160)


class NemuIpcIncompatible(Exception):
    pass


class NemuIpcError(Exception):
    pass


class CaptureStd:
    """
    Capture stdout and stderr from both python and C library
    https://stackoverflow.com/questions/5081657/how-do-i-prevent-a-c-shared-library-to-print-on-stdout-in-python/17954769

    ```
    with CaptureStd() as capture:
        # String wasn't printed
        print('whatever')
    # But captured in ``capture.stdout``
    print(f'Got stdout: "{capture.stdout}"')
    print(f'Got stderr: "{capture.stderr}"')
    ```
    """

    def __init__(self):
        self.stdout = b""
        self.stderr = b""
        self._capture_enabled = False

    def _redirect_stdout(self, to):
        sys.stdout.close()
        os.dup2(to, self.fdout)
        sys.stdout = os.fdopen(self.fdout, "w")

    def _redirect_stderr(self, to):
        sys.stderr.close()
        os.dup2(to, self.fderr)
        sys.stderr = os.fdopen(self.fderr, "w")

    def __enter__(self):
        try:
            self.fdout = sys.stdout.fileno()
            self.fderr = sys.stderr.fileno()
        except (AttributeError, OSError, ValueError):
            # PyInstaller GUI builds can provide no standard streams.
            return self

        self._capture_enabled = True
        self.reader_out, self.writer_out = os.pipe()
        self.reader_err, self.writer_err = os.pipe()
        self.old_stdout = os.dup(self.fdout)
        self.old_stderr = os.dup(self.fderr)

        file_out = os.fdopen(self.writer_out, "w")
        file_err = os.fdopen(self.writer_err, "w")
        self._redirect_stdout(to=file_out.fileno())
        self._redirect_stderr(to=file_err.fileno())
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if not self._capture_enabled:
            return

        self._redirect_stdout(to=self.old_stdout)
        self._redirect_stderr(to=self.old_stderr)
        os.close(self.old_stdout)
        os.close(self.old_stderr)

        self.stdout = self.recvall(self.reader_out)
        self.stderr = self.recvall(self.reader_err)
        os.close(self.reader_out)
        os.close(self.reader_err)
        self._capture_enabled = False

    @staticmethod
    def recvall(reader, length=1024) -> bytes:
        fragments = []
        while chunk := os.read(reader, length):
            fragments.append(chunk)
        return b"".join(fragments)


class CaptureNemuIpc(CaptureStd):
    instance = None

    def __init__(self, logger):
        super().__init__()
        self.logger = logger

    def is_capturing(self):
        """
        Only capture at the topmost wrapper to avoid nested capturing
        If a capture is ongoing, this instance does nothing
        """
        cls = self.__class__
        return isinstance(cls.instance, cls) and cls.instance != self

    def __enter__(self):
        if self.is_capturing():
            return self
        super().__enter__()
        CaptureNemuIpc.instance = self
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.is_capturing():
            return

        CaptureNemuIpc.instance = None
        super().__exit__(exc_type, exc_val, exc_tb)

        self.check_stdout()
        self.check_stderr()

    def check_stdout(self):
        if not self.stdout:
            return
        self.logger.info(f"NemuIpc stdout: {self.stdout}")

    def check_stderr(self):
        if not self.stderr:
            return
        self.logger.error(f"NemuIpc stderr: {self.stderr}")

        # Calling an old MuMu12 player
        # Tested on 3.4.0
        # b'nemu_capture_display rpc error: 1783\r\n'
        # Tested on 3.7.3
        # b'nemu_capture_display rpc error: 1745\r\n'
        if b"error: 1783" in self.stderr or b"error: 1745" in self.stderr:
            raise NemuIpcIncompatible("NemuIpc requires MuMu12 version >= 3.8.13, please check your version")
        # contact_id incorrect
        # b'nemu_capture_display cannot find rpc connection\r\n'
        if b"cannot find rpc connection" in self.stderr:
            raise NemuIpcError(self.stderr)
        # Emulator died
        # b'nemu_capture_display rpc error: 1722\r\n'
        # MuMuVMMSVC.exe died
        # b'nemu_capture_display rpc error: 1726\r\n'
        # No idea how to handle yet
        if b"error: 1722" in self.stderr or b"error: 1726" in self.stderr:
            raise NemuIpcError("Emulator instance is probably dead")


def _alternate_dll_version(version: str) -> str:
    return "12.0" if version == "15.0" else "15.0"


class NemuIpc:
    def __init__(self, manager: MuMuManager, display_id: int = 0) -> None:
        self.manager = manager
        self.display_id = display_id
        self.lib: Any = None
        self._ev = asyncio.new_event_loop()
        # 输入、截图等 NemuIpc 调用共用同一个 asyncio 事件循环，必须在最底层串行化，避免并发 run_until_complete。
        # 截图卡死时 NemuScreenCapture 会整个换掉这把锁。
        self.lock = threading.RLock()
        self._dll_version: str | None = None
        self._loaded_dll_version: str | None = None
        self.connect_failures = 0
        self.connect_id = 0
        self.width = 0
        self.height = 0

    def record_connect_failure(self) -> None:
        self.connect_failures += 1
        if self.connect_failures < CONNECT_RETRY_THRESHOLD:
            return

        current_version = self._loaded_dll_version or self._dll_version or "12.0"
        next_version = _alternate_dll_version(current_version)
        self._dll_version = next_version
        self.connect_failures = 0
        log.warning(
            f"连续 {CONNECT_RETRY_THRESHOLD} 次 Nemu IPC 连接失败，切换 DLL 版本: {current_version} -> {next_version}"
        )

    def load_dll(self) -> None:
        install_dir = self.manager.install_dir()
        nemu_folder = os.path.dirname(install_dir)
        version = self._dll_version
        if version not in SUPPORTED_DLL_VERSIONS:
            version = "15.0" if self.manager.android_version() == "15.0" else "12.0"
        self._dll_version = version

        candidate_paths: list[tuple[str, str | None]] = []
        seen_paths = set()

        def add_candidate(path: str, candidate_version: str | None = None) -> None:
            normalized_path = os.path.abspath(path)
            if normalized_path not in seen_paths:
                seen_paths.add(normalized_path)
                candidate_paths.append((normalized_path, candidate_version))

        # Try both versioned DLLs before the legacy unversioned paths so a fallback
        # really tests the alternate Android version first.
        for candidate_version in (version, _alternate_dll_version(version)):
            add_candidate(
                os.path.join(nemu_folder, f"./nx_device/{candidate_version}/shell/sdk/external_renderer_ipc.dll"),
                candidate_version,
            )

        add_candidate(os.path.join(nemu_folder, "./shell/sdk/external_renderer_ipc.dll"))
        if self.manager.major_version != 5:
            add_candidate(os.path.join(install_dir, "sdk", "external_renderer_ipc.dll"))
        nx_device_root = os.path.join(nemu_folder, "nx_device")
        if os.path.isdir(nx_device_root):
            for entry in sorted(os.listdir(nx_device_root)):
                candidate = os.path.join(nx_device_root, entry, "shell", "sdk", "external_renderer_ipc.dll")
                add_candidate(candidate, entry if entry in SUPPORTED_DLL_VERSIONS else None)

        self.lib = None
        self._loaded_dll_version = None
        for ipc_dll, candidate_version in candidate_paths:
            if not os.path.exists(ipc_dll):
                continue
            try:
                self.lib = ctypes.CDLL(ipc_dll)
            except OSError as e:
                log.error(e.__str__())
                log.error(f"ipc_dll={ipc_dll} 存在, 但无法加载")
                continue
            except Exception as e:
                log.error(e.__str__())
                continue
            self._loaded_dll_version = candidate_version or version
            log.debug(f"ipc_dll={ipc_dll} 加载成功")
            return

        log.error("NemuIpc 需要 MuMu12 版本 >= 3.8.13，请检查您的版本。")
        log.error("以下路径均不存在")
        for path, _ in candidate_paths:
            log.error(f"{path}")
        raise NemuIpcIncompatible("请在AALC设置中检查您的MuMu模拟器12版本和安装路径。")

    def connect(self) -> None:
        if self.connect_id > 0:
            return

        nemu_folder = os.path.dirname(self.manager.install_dir())
        connect_id = self.run(self.lib.nemu_connect, nemu_folder, self.manager.instance)
        if connect_id == 0:
            raise NemuIpcError("连接失败，请检查nemu_folder是否正确，模拟器是否正在运行")

        self.connect_id = connect_id
        self.connect_failures = 0
        log.debug(f"NemuIpc 连接成功: {connect_id}")

    def disconnect(self) -> None:
        if self.connect_id == 0:
            return

        try:
            self.run(self.lib.nemu_disconnect, self.connect_id)
            log.debug(f"NemuIpc 断开连接: {self.connect_id}")
        except Exception as e:
            # 模拟器已退出或 IPC 卡死时无法正常断开，直接丢弃旧连接，后续可以重新连接
            log.warning(f"NemuIpc 断开连接 {self.connect_id} 失败，已丢弃该连接: {type(e).__name__}: {e}")
        finally:
            self.connect_id = 0

    async def _call(self, func: Callable[..., int], *args: Any, timeout: float = 1) -> int:
        """
        Raises:
            asyncio.TimeoutError: If function call timeout
        """
        # 原生 IPC 超时后执行器线程不会立即停止；调用方应给它足够时间完成，避免并发堆积。
        return await asyncio.wait_for(self._ev.run_in_executor(None, partial(func, *args)), timeout=timeout)

    def run(self, func: Callable[..., int], *args: Any) -> int:
        """
        调用一个 nemu 导出函数；失败时在捕获标准输出的情况下再调一次，从 DLL 打印的错误里分辨原因。

        Raises:
            asyncio.TimeoutError: If function call timeout
            NemuIpcIncompatible:
            NemuIpcError
        """
        with self.lock:
            result = self._ev.run_until_complete(self._call(func, *args))
            failed = result == 0 if func.__name__ == "nemu_connect" else result > 0
            if failed:
                log.warning(f"调用 {func.__name__} 失败，结果={result}")
                with CaptureNemuIpc(log):
                    result = self._ev.run_until_complete(self._call(func, *args))
            return result

    def read_resolution(self) -> None:
        """
        读出模拟器分辨率存进 `width`、`height`；高度是常见档位时顺带改写 `set_win_size`。
        """
        if self.connect_id == 0:
            self.connect()

        width_ptr = ctypes.pointer(ctypes.c_int(0))
        height_ptr = ctypes.pointer(ctypes.c_int(0))
        nullptr = ctypes.POINTER(ctypes.c_int)()

        ret = self.run(
            self.lib.nemu_capture_display,
            self.connect_id,
            self.display_id,
            0,
            width_ptr,
            height_ptr,
            nullptr,
        )
        if ret > 0:
            raise NemuIpcError("nemu_capture_display在get_resolution（）期间失败")
        self.width = width_ptr.contents.value
        self.height = height_ptr.contents.value
        log.debug(f"获取到模拟器分辨率: {self.width} x {self.height}")
        self.sync_win_size()

    def capture_display(self) -> tuple[np.ndarray, bool]:
        """
        Returns:
            tuple: RGB image already flipped upright, and whether the DLL reported a new size
        """
        width, height = self.width, self.height
        actual_size, pixels = self._capture_pixels(width, height)
        size_changed = actual_size != (width, height)
        if size_changed:
            # DLL 会写回当前尺寸，但缓冲区不符时照样返回成功、只填一部分；
            # 连接时恰逢游戏启动的竖屏画面会让缓存尺寸一直错下去，所以按新尺寸重截。
            log.info(f"模拟器画面尺寸 {width}x{height} -> {actual_size[0]}x{actual_size[1]}，按新尺寸重新截图")
            width, height = actual_size
            _, pixels = self._capture_pixels(width, height)

        image = pixels.reshape((height, width, 4))
        image = cv2.cvtColor(image, cv2.COLOR_RGBA2RGB)
        cv2.flip(image, 0, dst=image)
        return image, size_changed

    def _capture_pixels(self, width: int, height: int) -> tuple[tuple[int, int], np.ndarray]:
        """按给定尺寸截一帧，返回 DLL 报告的当前尺寸与扁平 RGBA 像素。"""
        width_ptr = ctypes.pointer(ctypes.c_int(width))
        height_ptr = ctypes.pointer(ctypes.c_int(height))
        length = width * height * 4
        pixels_pointer = ctypes.pointer((ctypes.c_ubyte * length)())

        # wait_for 超时不会停止正在执行的 ctypes 调用；工作线程必须在调用结束前
        # 持有全局 IPC 锁，避免截图与输入操作同时进入 MuMu DLL。
        with self.lock:
            ret = self.lib.nemu_capture_display(
                self.connect_id,
                self.display_id,
                length,
                width_ptr,
                height_ptr,
                pixels_pointer,
            )
        if ret > 0:
            raise NemuIpcError("nemu_capture_display failed during screenshot()")
        actual_size = (width_ptr.contents.value, height_ptr.contents.value)
        return actual_size, np.ctypeslib.as_array(pixels_pointer.contents)

    def sync_win_size(self) -> None:
        if int(cfg.set_win_size) != int(self.height) and self.height in _ADAPTED_WINDOW_HEIGHTS:
            cfg.set_value("set_win_size", self.height)
            log.debug(f"自动将AALC识别的分辨率适配模拟器设置: {self.width} x {self.height}")

    def down(self, x: float, y: float) -> None:
        """
        Contact down, continuous contact down will be considered as swipe
        """
        if self.connect_id == 0:
            self.connect()
        if self.height == 0:
            self.read_resolution()

        ret = self.run(self.lib.nemu_input_event_touch_down, self.connect_id, self.display_id, int(x), int(y))
        if ret > 0:
            raise NemuIpcError("nemu_input_event_touch_down failed")

    def up(self) -> None:
        if self.connect_id == 0:
            self.connect()

        ret = self.run(self.lib.nemu_input_event_touch_up, self.connect_id, self.display_id)
        if ret > 0:
            raise NemuIpcError("nemu_input_event_touch_up failed")

    def key_down(self, key_code: int) -> None:
        if self.connect_id == 0:
            self.connect()

        ret = self.run(self.lib.nemu_input_event_key_down, self.connect_id, self.display_id, key_code)
        if ret > 0:
            raise NemuIpcError("nemu_input_event_key_down failed")

    def key_up(self, key_code: int) -> None:
        if self.connect_id == 0:
            self.connect()

        ret = self.run(self.lib.nemu_input_event_key_up, self.connect_id, self.display_id, key_code)
        if ret > 0:
            raise NemuIpcError("nemu_input_event_key_up failed")

    def input_text(self, text: str) -> int:
        text_bytes = text.encode("utf-8")
        return self.run(self.lib.nemu_input_text, self.connect_id, len(text_bytes), ctypes.c_char_p(text_bytes))
