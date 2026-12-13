"""Launch the Steam game in windowed mode on Windows or Linux."""

import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

from module.process_launch import external_process_environment

IS_WINDOWS = sys.platform == "win32"
IS_LINUX = sys.platform.startswith("linux")
_STEAM_REGISTRY_KEY = r"Software\Valve\Steam"
_LIMBUS_APP_ID = "1973530"


def _find_windows_steam() -> str | None:
    import winreg

    sources = (
        (winreg.HKEY_CURRENT_USER, "SteamExe", 0),
        (winreg.HKEY_CURRENT_USER, "SteamPath", 0),
        (winreg.HKEY_LOCAL_MACHINE, "InstallPath", winreg.KEY_WOW64_32KEY),
        (winreg.HKEY_LOCAL_MACHINE, "InstallPath", winreg.KEY_WOW64_64KEY),
    )
    for hive, name, view in sources:
        try:
            with winreg.OpenKey(hive, _STEAM_REGISTRY_KEY, 0, winreg.KEY_READ | view) as key:
                value, _ = winreg.QueryValueEx(key, name)
            if isinstance(value, str) and value:
                path = Path(value)
                exe = path if name == "SteamExe" else path / "steam.exe"
                if exe.is_file():
                    return str(exe)
        except OSError:
            continue
    return shutil.which("steam.exe")


def _linux_steam_prefixes(env: dict[str, str]) -> Iterator[list[str]]:
    # Debian/Ubuntu Steam can live outside the PATH of a systemd service.
    steam = shutil.which("steam") or shutil.which("/usr/games/steam")
    if steam:
        yield [steam]
    flatpak = shutil.which("flatpak")
    if not flatpak:
        return
    app = "com.valvesoftware.Steam"
    try:
        installed = subprocess.run(  # noqa: S603
            [flatpak, "info", app],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            check=False,
            timeout=3,
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return
    if installed:
        yield [flatpak, "run", app]


def _spawn(command: list[str], env: dict[str, str] | None = None) -> bool:
    try:
        subprocess.Popen(  # noqa: S603
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=IS_LINUX,
            env=env,
        )
    except OSError:
        return False
    return True


def launch_windowed_steam_game(height: int) -> bool:
    """Use the configured size for this launch; do not change saved Steam options."""
    if height <= 0:
        return False
    args = [
        "-applaunch",
        _LIMBUS_APP_ID,
        "-screen-fullscreen",
        "0",
        "-screen-width",
        str(height * 16 // 9),
        "-screen-height",
        str(height),
    ]

    if IS_WINDOWS:
        try:
            steam = _find_windows_steam()
        except OSError:
            return False
        return steam is not None and _spawn([steam, *args])
    if IS_LINUX:
        env = external_process_environment()
        return any(_spawn([*prefix, *args], env) for prefix in _linux_steam_prefixes(env))
    return False
