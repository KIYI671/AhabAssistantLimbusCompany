"""
MuMu 12 的安装位置（从注册表读）和 MuMuManager.exe 命令行：启动、关闭实例，读取状态和设置。
"""

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from module.logger import log
from module.my_error.my_error import userStopError
from utils.utils import run_as_user

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

_UNINSTALL_KEY_NAMES = (
    "MuMuPlayer-12.0",
    "MuMuPlayer",
    "MuMuPlayerGlobal-12.0",
    "MuMuPlayerGlobal",
    "YXArkNights-12.0",
)


def _parse_manager_json(stdout: str) -> dict[str, Any]:
    output_lines = stdout.strip().splitlines()
    return json.loads("\n".join(line for line in output_lines if "Active code page" not in line))


def default_adb_endpoint(instance: int) -> str:
    return f"127.0.0.1:{instance * 32 + 16384}"


class MuMuManager:
    def __init__(self, instance: int) -> None:
        self.instance = instance
        self.install_path: str | None = None
        self.exe_path: str | None = None
        self.major_version: int | None = None

    def locate(self) -> None:
        """
        从注册表的卸载信息里找 MuMu 的安装目录、MuMuManager.exe 和主版本号。
        """
        if os.name != "nt":
            return
        try:
            import winreg

            key = None
            for name in _UNINSTALL_KEY_NAMES:
                try:
                    key = winreg.OpenKey(
                        winreg.HKEY_LOCAL_MACHINE,
                        rf"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{name}",
                    )
                    if key:
                        break
                except Exception:
                    continue
            if not key:
                log.debug("MuMuManager.locate: 未在注册表中找到任何匹配的MuMu安装项")
                return
            install_path = os.path.dirname(winreg.QueryValueEx(key, "DisplayIcon")[0]).strip('"')
            self.install_path = install_path
            mumu_version, _ = winreg.QueryValueEx(key, "DisplayVersion")
            winreg.CloseKey(key)
        except Exception:
            log.error(
                "读取注册表失败，无法获取MuMu安装路径，也可能是未安装MuMu模拟器，或使用了某种特供版本",
                exc_info=True,
            )
            return
        exe_path = os.path.join(install_path, "MuMuManager.exe")
        self.exe_path = exe_path
        log.debug(f"MuMuManager.locate: 注册表命中, install_path={install_path}, mumu_version={mumu_version}")
        if not os.path.isfile(exe_path):
            log.debug(f"MuMuManager.locate: exe_path 默认路径不存在 ({exe_path}), 尝试 shell 降级")
            parts = list(Path(exe_path).parts)
            if len(parts) >= 2:
                parts[-2] = "shell"
            exe_path = str(Path(*parts))
            self.exe_path = exe_path
            if not os.path.isfile(exe_path):
                log.error(f"查找MuMuManager.exe失败，路径{exe_path}不存在，请检查MuMu模拟器是否安装或是否为特供版本")
                return
            log.debug(f"MuMuManager.locate: shell 降级成功, exe_path={exe_path}")

        match = re.match(r"^(\d+)\.", mumu_version)
        self.major_version = int(match.group(1)) if match else None

    def install_dir(self) -> str:
        if self.install_path is None:
            raise FileNotFoundError("未找到MuMu安装目录")
        return self.install_path

    def _control(self, action: str) -> list[str]:
        return [str(self.exe_path), "control", "-v", str(self.instance), action]

    def launch(self) -> None:
        run_as_user(self._control("launch"))

    def shutdown_as_user(self) -> None:
        run_as_user(self._control("shutdown"))

    def shutdown(self) -> None:
        try:
            subprocess.run(self._control("shutdown"), creationflags=NO_WINDOW)
            log.debug(f"MUMU模拟器编号{self.instance}关闭完成")
        except userStopError:
            raise
        except Exception:
            self.locate()
            self.shutdown()

    def adb_endpoint(self) -> str:
        """
        向 MuMuManager 查询实例的 ADB 地址；MuMuManager 的回复缺字段时按默认端口推算。
        """
        # 1536 号以后的实例按 16384 + 32n 推算会超过 65535
        if self.instance > 1536:
            raise ValueError(f"MuMu 实例编号 {self.instance} 超出范围，没有可用的 ADB 端口")
        proc = subprocess.run(
            f"{self.exe_path} adb -v {self.instance}",
            universal_newlines=True,
            capture_output=True,
            encoding="utf-8",
            creationflags=NO_WINDOW,
        )
        adb_info = json.loads(proc.stdout)
        try:
            return f"{adb_info['adb_host']}:{adb_info['adb_port']}"
        except Exception:
            return default_adb_endpoint(self.instance)

    def android_version(self) -> str | bool | None:
        try:
            log.debug("开始获取安卓版本")
            if self.exe_path is None:
                log.warning("android_version: exe_path 为 None, 将触发异常 fallback")
                raise ValueError("exe_path is None")
            proc = subprocess.run(
                f""" "{self.exe_path}" info -v {self.instance}""",
                shell=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                capture_output=True,
                check=True,
                creationflags=NO_WINDOW,
            )
            if not proc.stdout.strip():
                raise ValueError("命令返回空输出")
            try:
                return _parse_manager_json(proc.stdout).get("android_version")
            except json.JSONDecodeError:
                log.error(f"JSON解析失败！原始输出: {proc.stdout}")
                raise
        except subprocess.CalledProcessError as cmd_err:
            log.debug(f"命令执行失败！返回码: {cmd_err.returncode}, 错误输出: {cmd_err.stderr}")
            return False
        except userStopError:
            raise
        except Exception as e:
            log.error(f"获取安卓版本失败：{e}", exc_info=True)
            self.locate()
            return self.android_version()

    def app_keptlive(self) -> bool:
        try:
            log.debug("开始获取应用保活状态")
            if self.exe_path is None:
                log.warning("app_keptlive: exe_path 为 None, 将触发异常 fallback")
                raise ValueError("exe_path is None")
            proc = subprocess.run(
                f""" "{self.exe_path}" setting -v {self.instance} -k app_keptlive""",
                shell=True,
                universal_newlines=True,
                capture_output=True,
                check=True,
                creationflags=NO_WINDOW,
            )
            if not proc.stdout.strip():
                raise ValueError("命令返回空输出")
            try:
                return _parse_manager_json(proc.stdout).get("app_keptlive") == "true"
            except json.JSONDecodeError:
                log.error(f"JSON解析失败！原始输出: {proc.stdout}")
                raise
        except subprocess.CalledProcessError as cmd_err:
            log.debug(f"命令执行失败！返回码: {cmd_err.returncode}, 错误输出: {cmd_err.stderr}")
            return False
        except userStopError:
            raise
        except Exception as e:
            log.error(f"获取应用保活状态失败：{e}", exc_info=True)
            self.locate()
            return self.app_keptlive()

    def disable_app_keptlive(self) -> None:
        try:
            subprocess.run(
                f""" "{self.exe_path}" setting -v {self.instance} -k app_keptlive -val false""",
                shell=True,
                universal_newlines=True,
                capture_output=True,
                creationflags=NO_WINDOW,
            )
        except Exception:
            self.locate()
            self.disable_app_keptlive()

    def launch_status(self) -> str:
        proc = subprocess.run(
            [str(self.exe_path), "info", "-v", str(self.instance)],
            universal_newlines=True,
            capture_output=True,
            encoding="utf-8",
            creationflags=NO_WINDOW,
        )
        info = json.loads(proc.stdout)
        try:
            if "player_state" in info:
                return info["player_state"]
            if info.get("is_android_started") or info.get("is_process_started"):
                return "start_finished"
            return "not_launched"
        except Exception:
            log.warning(f"launch_status: 解析 info 失败，无法获取启动状态，stdout={proc.stdout}")
            return "not_launched"

    def app_info(self) -> str:
        result = subprocess.run(
            [*self._control("app"), "info", "-i"],
            universal_newlines=True,
            capture_output=True,
            check=True,
            encoding="utf-8",
            creationflags=NO_WINDOW,
        )
        return result.stdout
