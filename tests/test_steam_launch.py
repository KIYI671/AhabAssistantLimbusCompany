import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from module import steam_launch


class TestWindowsSteamLaunch(unittest.TestCase):
    def test_launch_uses_selected_height_and_preserves_executable_path(self):
        exe = r"C:\Program Files (x86)\Steam\steam.exe"
        for height, width in ((720, 1280), (900, 1600)):
            with self.subTest(height=height):
                with (
                    patch.object(steam_launch, "_find_windows_steam", return_value=exe),
                    patch.object(steam_launch.subprocess, "Popen") as spawn,
                ):
                    self.assertTrue(steam_launch.launch_windows_steam_game(height))
                self.assertEqual(
                    spawn.call_args.args[0],
                    [
                        exe,
                        "-applaunch",
                        "1973530",
                        "-screen-fullscreen",
                        "0",
                        "-screen-width",
                        str(width),
                        "-screen-height",
                        str(height),
                    ],
                )

    def test_missing_steam_leaves_launch_to_caller(self):
        with (
            patch.object(steam_launch, "_find_windows_steam", return_value=None),
            patch.object(steam_launch.subprocess, "Popen") as spawn,
        ):
            self.assertFalse(steam_launch.launch_windows_steam_game(720))
        spawn.assert_not_called()

    def test_steam_spawn_failure_leaves_launch_to_caller(self):
        with (
            patch.object(steam_launch, "_find_windows_steam", return_value="steam.exe"),
            patch.object(steam_launch.subprocess, "Popen", side_effect=OSError),
        ):
            self.assertFalse(steam_launch.launch_windows_steam_game(720))

    def test_uses_machine_install_path_when_user_entry_is_stale(self):
        with TemporaryDirectory() as directory:
            exe = Path(directory) / "steam.exe"
            exe.touch()
            key = MagicMock()
            opens = MagicMock(return_value=key)
            registry = SimpleNamespace(
                HKEY_CURRENT_USER=1,
                HKEY_LOCAL_MACHINE=2,
                KEY_READ=4,
                KEY_WOW64_32KEY=8,
                KEY_WOW64_64KEY=16,
                OpenKey=opens,
                QueryValueEx=MagicMock(side_effect=[(str(exe.parent / "stale.exe"), 1), OSError(), (directory, 1)]),
            )
            with patch.dict(sys.modules, {"winreg": registry}):
                self.assertEqual(steam_launch._find_windows_steam(), str(exe))
            self.assertEqual(opens.call_args.args, (2, r"Software\Valve\Steam", 0, 12))
