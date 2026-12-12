# coding: utf-8
# 来源：Small-tailqwq 的 AAALC（https://github.com/Small-tailqwq/AhabAssistantLimbusCompany）
# 原作者 Small-tailqwq 及贡献者，采用 GNU GPL-3.0 许可证。
# 本文件由该项目 commit 58f13cd9aa1095ecbebcf881f0c3af666a9b6a38 的
# DesktopClone.Windows/{AutorunGuard,CloneStateFiles}.cs 移植为 Python 实现，
# 保留原版权声明。
# 依据 GPL-3.0 第 13 条与 AALC 的 AGPL-3.0 组合，衍生作品沿用 GPL-3.0 授权。
"""分身会话登录窗口期临时抑制 explorer 重放的 Run 自启动项。

Child Session 是完整交互登录，explorer 会重放当前用户的 ``HKCU\\Run``
自启动项。Steam 设了开机自启动时，分身刚登录 ``steam.exe -silent`` 就启动，
Steam 单实例会直接接管/关掉主桌面的 Steam——这发生在分身内 AALC 启动之前，
游戏侧的对象桥接根本来不及介入。

解法：创建子会话**之前**给 Explorer 策略写 DWORD 1，禁止 explorer 重放
Run/RunOnce；分身登录完成后恢复原值。主桌面的 explorer 只在登录时读一次
策略，运行中改它不受影响。原值存到 marker 文件，程序崩溃/异常退出后由
下次启动恢复，不会把系统自启动永久关掉。

HKLM 部分需要管理员权限；无法写入时跳过该项，不影响 HKCU 抑制。
"""
from __future__ import annotations

import json
import os
import tempfile
import uuid
from pathlib import Path

POLICY_KEY = r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer"
POLICY_VALUES = (
    "DisableLocalMachineRun",
    "DisableLocalMachineRunOnce",
    "DisableCurrentUserRun",
    "DisableCurrentUserRunOnce",
)
USER_MARKER = ".autorun-guard.json"
MACHINE_MARKER = ".autorun-guard-machine.json"


def _state_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        local = os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return Path(local) / "AALC" / "desktop-clone"


def _marker_path(name: str) -> Path:
    return _state_dir() / name


def _write_atomic(path: Path, content: str) -> None:
    """先写临时文件再替换，避免崩溃留下半截 marker 导致无法恢复。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    except Exception:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def _read_previous(path: Path) -> dict[str, int | None]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        # 记录损坏就改名保留，别让它每次启动都卡在同一处失败。
        try:
            path.rename(path.with_name(f"{path.name}.corrupt.{uuid.uuid4().hex[:8]}"))
        except OSError:
            pass
        raise ValueError(f"自启动抑制记录损坏，已改名保留：{path}", error) from error
    if not isinstance(raw, dict):
        raise ValueError(f"自启动抑制记录格式错误：{path}")
    return raw


def is_active() -> bool:
    """有没有尚未恢复的抑制记录（含遗留）。"""
    return any(
        _marker_path(name).exists()
        for name in (USER_MARKER, MACHINE_MARKER)
    )


def _suppress_hive(root, marker_name: str) -> str | None:
    """抑制单个注册表根键；返回错误信息，成功返回 None。"""
    import winreg

    marker = _marker_path(marker_name)
    if marker.exists():
        return None  # 已处于抑制状态，保留最初的快照

    try:
        key = winreg.CreateKeyEx(root, POLICY_KEY, 0, winreg.KEY_READ | winreg.KEY_WRITE)
    except OSError as error:
        return f"打开 Explorer 策略键失败：{error}"

    previous: dict[str, int | None] = {}
    try:
        for name in POLICY_VALUES:
            try:
                value, value_type = winreg.QueryValueEx(key, name)
            except FileNotFoundError:
                previous[name] = None
                continue
            if value_type != winreg.REG_DWORD:
                raise ValueError(f"Explorer 策略值 {name} 不是 DWORD，跳过自启动抑制")
            previous[name] = int(value)
        _write_atomic(marker, json.dumps(previous, ensure_ascii=False))
        for name in POLICY_VALUES:
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)
    except Exception as error:
        # 快照写成功但改策略失败时保留 marker，让 restore 能回滚。
        return str(error)
    finally:
        winreg.CloseKey(key)
    return None


def suppress() -> list[str]:
    """抑制 explorer 自启动，返回未能抑制的项目（空列表表示全部成功）。"""
    import winreg

    failures: list[str] = []
    for root, marker in ((winreg.HKEY_CURRENT_USER, USER_MARKER),
                         (winreg.HKEY_LOCAL_MACHINE, MACHINE_MARKER)):
        error = _suppress_hive(root, marker)
        if error:
            failures.append(error)
    return failures


def _restore_hive(root, marker_name: str) -> str | None:
    import winreg

    marker = _marker_path(marker_name)
    if not marker.exists():
        return None
    try:
        previous = _read_previous(marker)
    except ValueError as error:
        return str(error)

    try:
        key = winreg.CreateKeyEx(root, POLICY_KEY, 0, winreg.KEY_READ | winreg.KEY_WRITE)
    except OSError as error:
        return f"打开 Explorer 策略键失败：{error}"
    try:
        for name in POLICY_VALUES:
            prior = previous.get(name)
            if prior is None:
                try:
                    winreg.DeleteValue(key, name)
                except FileNotFoundError:
                    pass
            else:
                winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, int(prior))
    except OSError as error:
        return f"恢复 Explorer 策略失败：{error}"
    finally:
        winreg.CloseKey(key)
    try:
        marker.unlink()
    except OSError as error:
        return f"删除抑制记录失败：{error}"
    return None


def restore() -> list[str]:
    """恢复 explorer 自启动原值，返回失败项（空列表表示全部成功）。"""
    import winreg

    failures: list[str] = []
    for root, marker in ((winreg.HKEY_CURRENT_USER, USER_MARKER),
                         (winreg.HKEY_LOCAL_MACHINE, MACHINE_MARKER)):
        error = _restore_hive(root, marker)
        if error:
            failures.append(error)
    return failures


def restore_if_needed(log=None) -> None:
    """程序启动时调用：恢复崩溃遗留的抑制，不标记当前会话。"""
    if not is_active():
        return
    for error in restore():
        if log:
            log.warning(f"桌面分身：恢复自启动抑制失败：{error}")
