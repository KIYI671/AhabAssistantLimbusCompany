import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from module import steam_launch


class TestWindowsSteamLaunch(unittest.TestCase):
    def setUp(self):
        platform = patch.multiple(steam_launch, IS_WINDOWS=True, IS_LINUX=False)
        platform.start()
        self.addCleanup(platform.stop)

    def test_launch_uses_selected_height_and_preserves_executable_path(self):
        exe = r"C:\Program Files (x86)\Steam\steam.exe"
        for height, width in ((720, 1280), (900, 1600)):
            with self.subTest(height=height):
                with (
                    patch.object(steam_launch, "_find_windows_steam", return_value=exe),
                    patch.object(steam_launch.subprocess, "Popen") as spawn,
                ):
                    self.assertTrue(steam_launch.launch_windowed_steam_game(height))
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
            self.assertFalse(steam_launch.launch_windowed_steam_game(720))
        spawn.assert_not_called()

    def test_steam_spawn_failure_leaves_launch_to_caller(self):
        with (
            patch.object(steam_launch, "_find_windows_steam", return_value="steam.exe"),
            patch.object(steam_launch.subprocess, "Popen", side_effect=OSError),
        ):
            self.assertFalse(steam_launch.launch_windowed_steam_game(720))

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


class TestLinuxSteamLaunch(unittest.TestCase):
    def setUp(self):
        platform = patch.multiple(steam_launch, IS_WINDOWS=False, IS_LINUX=True)
        platform.start()
        self.addCleanup(platform.stop)

    def test_debian_launcher_receives_same_window_arguments_with_restored_environment(self):
        with (
            patch.object(steam_launch.shutil, "which", lambda name: name if name == "/usr/games/steam" else None),
            patch.dict("os.environ", {"LD_LIBRARY_PATH": "/bundle", "LD_LIBRARY_PATH_ORIG": "/host"}),
            patch.object(steam_launch.subprocess, "Popen") as spawn,
        ):
            self.assertTrue(steam_launch.launch_windowed_steam_game(900))
        self.assertEqual(
            spawn.call_args.args[0],
            [
                "/usr/games/steam",
                "-applaunch",
                "1973530",
                "-screen-fullscreen",
                "0",
                "-screen-width",
                "1600",
                "-screen-height",
                "900",
            ],
        )
        self.assertEqual(spawn.call_args.kwargs["env"]["LD_LIBRARY_PATH"], "/host")
        self.assertTrue(spawn.call_args.kwargs["start_new_session"])

    def test_flatpak_launch_only_when_steam_is_installed(self):
        run = Mock(return_value=subprocess.CompletedProcess([], 0))
        with (
            patch.object(steam_launch.shutil, "which", lambda name: "/usr/bin/flatpak" if name == "flatpak" else None),
            patch.object(steam_launch.subprocess, "run", run),
            patch.object(steam_launch.subprocess, "Popen") as spawn,
        ):
            self.assertTrue(steam_launch.launch_windowed_steam_game(720))
            self.assertEqual(
                spawn.call_args.args[0],
                [
                    "/usr/bin/flatpak",
                    "run",
                    "com.valvesoftware.Steam",
                    "-applaunch",
                    "1973530",
                    "-screen-fullscreen",
                    "0",
                    "-screen-width",
                    "1280",
                    "-screen-height",
                    "720",
                ],
            )
            run.return_value = subprocess.CompletedProcess([], 1)
            spawn.reset_mock()
            self.assertFalse(steam_launch.launch_windowed_steam_game(720))
            spawn.assert_not_called()
