"""
平台与后端判定的架构契约：按平台、按后端选实现只在 `module/controller/`、`module/system/` 里做。
"""

import ast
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
