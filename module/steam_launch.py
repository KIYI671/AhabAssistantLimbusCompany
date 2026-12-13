"""Start the Windows Steam game with per-launch display options."""

import shutil
import subprocess
from pathlib import Path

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


def launch_windows_steam_game(height: int) -> bool:
    """Return whether Steam was launched; the caller keeps its existing fallback."""
    if height <= 0:
        return False
    width = height * 16 // 9
    try:
        steam = _find_windows_steam()
        if steam is None:
            return False
        subprocess.Popen(  # noqa: S603
            [
                steam,
                "-applaunch",
                _LIMBUS_APP_ID,
                "-screen-fullscreen",
                "0",
                "-screen-width",
                str(width),
                "-screen-height",
                str(height),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return True
