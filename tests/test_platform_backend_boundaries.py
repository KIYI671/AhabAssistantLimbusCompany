"""
平台与后端判定的架构契约：按平台、按后端选实现只在 `module/controller/`、`module/system/` 里做。
"""

import ast
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLATFORM_LAYER = [ROOT / "module" / "controller", ROOT / "module" / "system", ROOT / "utils" / "os_flags.py"]
UI_AND_BUSINESS_ROOTS = {"PySide6", "qfluentwidgets", "app", "tasks"}
WINDOWS_ONLY_ROOTS = {"winreg", "pywintypes", "pythoncom"}
BACKEND_SETTINGS = {"simulator", "simulator_type"}


def python_files(*paths: Path) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        files.extend([path] if path.is_file() else sorted(path.rglob("*.py")))
    return files


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def imported_modules(tree: ast.Module) -> Iterator[tuple[int, str]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.lineno, node.module
            for alias in node.names:
                yield node.lineno, f"{node.module}.{alias.name}"


def is_windows_only(module: str) -> bool:
    root = module.split(".")[0]
    return root.startswith("win32") or root in WINDOWS_ONLY_ROOTS or module == "ctypes.windll"


def platform_checks(tree: ast.Module) -> Iterator[tuple[int, str]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            owner = ast.unparse(node.value)
            name = f"{owner}.{node.attr}"
            if name in ("sys.platform", "os.name", "platform.system") or node.attr == "windll":
                yield node.lineno, name
            elif node.attr in BACKEND_SETTINGS and owner.split(".")[0] == "cfg":
                yield node.lineno, name
        elif isinstance(node, ast.Call) and any(
            isinstance(arg, ast.Constant) and arg.value in BACKEND_SETTINGS for arg in node.args
        ):
            yield node.lineno, ast.unparse(node)


@pytest.mark.parametrize("path", python_files(*PLATFORM_LAYER), ids=rel)
def test_platform_layer_does_not_depend_on_ui_or_tasks(path: Path):
    violations = [
        f"{rel(path)}:{lineno} import {module}"
        for lineno, module in imported_modules(parse(path))
        if module.split(".")[0] in UI_AND_BUSINESS_ROOTS
    ]

    assert violations == []


def test_os_flags_only_uses_the_standard_library():
    path = ROOT / "utils" / "os_flags.py"
    non_stdlib = [
        module for _, module in imported_modules(parse(path)) if module.split(".")[0] not in sys.stdlib_module_names
    ]

    assert non_stdlib == []


@pytest.mark.parametrize("path", python_files(ROOT / "tasks"), ids=rel)
def test_tasks_ask_backend_capabilities_instead_of_checking_platform_or_settings(path: Path):
    tree = parse(path)
    violations = [
        f"{rel(path)}:{lineno} import {module}"
        for lineno, module in imported_modules(tree)
        if is_windows_only(module) or module.startswith("utils.os_flags")
    ]
    violations += [f"{rel(path)}:{lineno} {expr}" for lineno, expr in platform_checks(tree)]

    assert violations == []


# 在 Windows 上模拟非 Windows：os_flags 报告 Linux，仓库代码导入 Windows 专属模块或访问
# ctypes.windll 时抛出 ImportError。第三方库不受影响，它们在真实的非 Windows 上会走自己的分支。
NON_WINDOWS_IMPORT_SCENARIO = r"""
import builtins
import ctypes
import sys
from pathlib import Path

repo = Path(sys.argv[1]).resolve()
venv = repo / ".venv"
blocked_roots = {"winreg", "pywintypes", "pythoncom"}


def from_repo(module_globals):
    file = (module_globals or {}).get("__file__")
    if not file:
        return False
    path = Path(file).resolve()
    return path.is_relative_to(repo) and not path.is_relative_to(venv)


real_import = builtins.__import__


def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = name.split(".")[0]
    windows_only = root in blocked_roots or root.startswith("win32")
    windll = name == "ctypes" and "windll" in (fromlist or ())
    if level == 0 and (windows_only or windll) and from_repo(globals):
        raise ImportError(f"{globals['__name__']} 导入了 Windows 专属模块 {name} {fromlist or ''}")
    return real_import(name, globals, locals, fromlist, level)


builtins.__import__ = guarded_import

class WinDllGuard:
    def __init__(self, real):
        self._real = real

    def __getattr__(self, attr):
        caller = sys._getframe(1).f_globals
        if from_repo(caller):
            raise ImportError(f"{caller['__name__']} 访问了 ctypes.windll.{attr}")
        return getattr(self._real, attr)


ctypes.windll = WinDllGuard(ctypes.windll)

import utils.os_flags as os_flags

os_flags.IS_WIN = False
os_flags.IS_LINUX = True
os_flags.OS_NAME = "linux"

import module.controller
from module.controller.emulator import AdbBackend
from module.automation.input_handlers.simulator.simulator_control import SimulatorControl
import module.automation
from module.automation.screenshot import ScreenShot

print("ok")
"""


@pytest.mark.parametrize("simulator", [False, True])
def test_emulator_backend_and_automation_import_without_windows_modules(tmp_path: Path, simulator: bool) -> None:
    shutil.copytree(ROOT / "assets" / "config", tmp_path / "assets" / "config")
    if simulator:
        (tmp_path / "config.yaml").write_text("simulator: true\nsimulator_type: 2\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-c", NON_WINDOWS_IMPORT_SCENARIO, str(ROOT)],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-3000:]
