import ast
import re
import shutil
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COLOR_LITERAL_RE = re.compile(r"(#[0-9a-fA-F]{3,8}\b|rgba?\s*\(\s*\d)")

# 以下白名单仅放行历史遗留文件，只减不增；随重构清理完毕后必须从白名单移除。
LEGACY_HARDCODED_COLOR_FILES = frozenset(
    {
        "app/base_combination.py",
        "app/common/ui_config.py",
        "app/team_setting_card.py",
        "app/theme_pack_setting_interface.py",
        "app/widget/dev_watermark.py",
    }
)

LEGACY_QT_TRANSLATE_NOOP_MISUSE_FILES = frozenset(
    {
        "app/base_combination.py",
        "app/farming_interface.py",
        "app/page_card.py",
        "app/setting_interface.py",
        "app/team_setting_card.py",
        "app/tools_interface.py",
        "module/update/check_update.py",
        "tasks/base/script_task_scheme.py",
    }
)

LEGACY_DYNAMIC_I18N_FILES = frozenset(
    {
        "app/page_card.py",
    }
)

LEGACY_UI_CONFIG_QSS_FUNCS = frozenset(
    {
        "get_starlight_cost_label_qss",
        "get_starlight_level_button_qss",
        "get_starlight_selector_qss",
        "get_starlight_tooltip_qss",
        "get_starlight_total_cost_qss",
    }
)

LEGACY_UI_CONFIG_STYLE_CONSTS = frozenset(
    {
        "STARLIGHT_COST_LABEL_STYLES",
        "STARLIGHT_LEVEL_BUTTON_STYLES",
        "STARLIGHT_SELECTOR_STYLES",
        "STARLIGHT_TOOLTIP_STYLES",
        "STARLIGHT_TOTAL_COST_STYLES",
    }
)


UI_SIZE_METHODS = frozenset(
    f"set{limit}{dimension}" for limit in ("Fixed", "Minimum", "Maximum") for dimension in ("Size", "Width", "Height")
) | {"resize", "setGeometry", "setIconSize", "addStrut"}

UI_SPACING_METHODS = frozenset(
    {
        "setContentsMargins",
        "setViewportMargins",
        "setSpacing",
        "setHorizontalSpacing",
        "setVerticalSpacing",
        "addSpacing",
        "insertSpacing",
    }
)

UI_SIZE_OVERRIDE_RE = re.compile(r"#\s*ui-size:\s*\S")

# 每个历史文件里尚未清理的手写尺寸/间距调用数，只减不增。
LEGACY_UI_SIZE_COUNTS = {
    "app/starlight_bonus.py": 3,
    "app/team_setting_card.py": 28,
    "app/theme_pack_setting_interface.py": 14,
}


@lru_cache(maxsize=1)
def _parsed_sources() -> tuple[tuple[str, ast.Module], ...]:
    paths = sorted(p for base in ("app", "tasks", "module") for p in (ROOT / base).rglob("*.py"))
    paths.append(ROOT / "main.py")
    return tuple(
        (path.relative_to(ROOT).as_posix(), ast.parse(path.read_text(encoding="utf-8"), filename=str(path)))
        for path in paths
    )


def _assert_shrinking_allowlist(actual: set[str], allowlist: frozenset[str], *, rule: str) -> None:
    unexpected = sorted(actual - allowlist)
    stale = sorted(allowlist - actual)
    errors: list[str] = []
    if unexpected:
        errors.append(f"{rule} — 新增违规项: {unexpected}")
    if stale:
        errors.append(f"{rule} — 以下白名单项已清理，请从白名单移除: {stale}")
    assert not errors, "\n".join(errors)


def _is_str_literal(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _is_dynamic_str_expr(node: ast.AST) -> bool:
    if isinstance(node, (ast.JoinedStr, ast.BinOp)):
        return True
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format"


def _is_noop_call(func: ast.AST) -> bool:
    if isinstance(func, ast.Name) and func.id == "QT_TRANSLATE_NOOP":
        return True
    return isinstance(func, ast.Attribute) and func.attr == "QT_TRANSLATE_NOOP"


def _is_qcore_translate_call(func: ast.AST) -> bool:
    return (
        isinstance(func, ast.Attribute)
        and func.attr == "translate"
        and isinstance(func.value, ast.Name)
        and func.value.id == "QCoreApplication"
    )


def _string_has_color(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return bool(COLOR_LITERAL_RE.search(node.value))
    if isinstance(node, ast.JoinedStr):
        text = "".join(part.value for part in node.values if isinstance(part, ast.Constant) and isinstance(part.value, str))
        return bool(COLOR_LITERAL_RE.search(text))
    return False


def _file_has_hardcoded_color(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "QColor" and node.args:
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, (str, int)):
                    return True
            if isinstance(func, ast.Attribute) and func.attr in ("setStyleSheet", "setCustomStyleSheet"):
                if any(_string_has_color(arg) for arg in node.args):
                    return True
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
            if "{" in text and "}" in text and ":" in text and COLOR_LITERAL_RE.search(text):
                return True
    return False


class _NoopScopeVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self._func_depth = 0
        self._tr_depth = 0
        self.has_misuse = False

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._func_depth += 1
        self.generic_visit(node)
        self._func_depth -= 1

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node: ast.Call) -> None:
        if _is_noop_call(node.func) and (self._func_depth > 0 or self._tr_depth > 0):
            self.has_misuse = True
        is_tr = (isinstance(node.func, ast.Attribute) and node.func.attr == "tr") or _is_qcore_translate_call(node.func)
        if is_tr:
            self._tr_depth += 1
            self.generic_visit(node)
            self._tr_depth -= 1
            return
        self.generic_visit(node)


def _imports_prefix(tree: ast.Module, prefixes: tuple[str, ...]) -> list[str]:
    hits: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if any(alias.name == p or alias.name.startswith(f"{p}.") for p in prefixes):
                    hits.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            if any(node.module == p or node.module.startswith(f"{p}.") for p in prefixes):
                hits.append(node.module)
    return hits


def _has_handwritten_size(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return False
    method = node.func.attr
    if method not in UI_SIZE_METHODS and method not in UI_SPACING_METHODS:
        return False
    # cv2.resize 和 PIL 的 Image.resize((w, h)) 处理的是图片像素，不是界面尺寸
    if isinstance(node.func.value, ast.Name) and node.func.value.id == "cv2":
        return False
    if method == "resize" and node.args and isinstance(node.args[0], ast.Tuple):
        return False
    values = node.args[1:] if method == "insertSpacing" else node.args
    return any(
        isinstance(part, ast.Constant) and type(part.value) in (int, float) and part.value != 0
        for value in values
        for part in ast.walk(value)
    )


def _unexplained_size_lines(source: str, tree: ast.Module) -> list[int]:
    lines = source.splitlines()
    return sorted(
        node.lineno
        for node in ast.walk(tree)
        if _has_handwritten_size(node)
        and not any(UI_SIZE_OVERRIDE_RE.search(line) for line in lines[node.lineno - 1 : node.end_lineno])
    )


def test_no_unexplained_handwritten_sizes() -> None:
    found = {
        rel: numbers
        for rel, tree in _parsed_sources()
        if (numbers := _unexplained_size_lines((ROOT / rel).read_text(encoding="utf-8"), tree))
    }
    errors = [
        f"{rel}: 应为 {LEGACY_UI_SIZE_COUNTS.get(rel, 0)} 处，实际 {len(found.get(rel, []))} 处，行号 {found.get(rel, [])}"
        for rel in sorted(found.keys() | LEGACY_UI_SIZE_COUNTS.keys())
        if len(found.get(rel, [])) != LEGACY_UI_SIZE_COUNTS.get(rel, 0)
    ]
    assert not errors, (
        "手写尺寸/间距请删掉、改用 Spacing 等常量，或在同一调用上写 `# ui-size: <理由>`；"
        "历史计数减少后请同步调小 LEGACY_UI_SIZE_COUNTS:\n" + "\n".join(errors)
    )


def test_no_new_hardcoded_colors_in_app() -> None:
    violating = {
        rel
        for rel, tree in _parsed_sources()
        if rel.startswith("app/") and rel != "app/common/theme.py" and _file_has_hardcoded_color(tree)
    }
    _assert_shrinking_allowlist(
        violating,
        LEGACY_HARDCODED_COLOR_FILES,
        rule="app/ 禁止新增 hard coded 颜色（请使用 app.common.theme.ThemePalette / render_qss）",
    )


def test_no_misused_qt_translate_noop() -> None:
    violating: set[str] = set()
    for rel, tree in _parsed_sources():
        visitor = _NoopScopeVisitor()
        visitor.visit(tree)
        if visitor.has_misuse:
            violating.add(rel)
    _assert_shrinking_allowlist(
        violating,
        LEGACY_QT_TRANSLATE_NOOP_MISUSE_FILES,
        rule="QT_TRANSLATE_NOOP 仅允许用于模块级数据常量标记，禁止写在函数内或嵌套进 tr()/translate()",
    )


def test_tr_only_called_on_self() -> None:
    violations: list[str] = []
    for rel, tree in _parsed_sources():
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "tr"
                and not (isinstance(node.func.value, ast.Name) and node.func.value.id == "self")
            ):
                violations.append(f"{rel}:{node.lineno}")
    assert not violations, f"禁止调用非 self 的 .tr(...)（请改用 QCoreApplication.translate）: {violations}"


def test_no_dynamic_expressions_in_i18n_calls() -> None:
    violating: set[str] = set()
    for rel, tree in _parsed_sources():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if _is_noop_call(func) or _is_qcore_translate_call(func):
                if any(_is_dynamic_str_expr(arg) for arg in node.args[:2]):
                    violating.add(rel)
            elif isinstance(func, ast.Attribute) and func.attr == "tr":
                if node.args and _is_dynamic_str_expr(node.args[0]):
                    violating.add(rel)
    _assert_shrinking_allowlist(
        violating,
        LEGACY_DYNAMIC_I18N_FILES,
        rule="tr()/translate()/QT_TRANSLATE_NOOP() 参数禁止使用 f-string、拼接或 .format()",
    )


def test_pyproject_lupdate_files_in_sync() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    registered = set(pyproject["tool"]["pyside6-project"]["files"])

    missing_on_disk = sorted(rel for rel in registered if not (ROOT / rel).exists())
    assert not missing_on_disk, f"pyproject.toml [tool.pyside6-project].files 包含不存在的路径: {missing_on_disk}"

    extractable: set[str] = set()
    for rel, tree in _parsed_sources():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if _is_noop_call(func):
                extractable.add(rel)
            elif isinstance(func, ast.Attribute) and func.attr == "tr" and node.args and _is_str_literal(node.args[0]):
                extractable.add(rel)
            elif (
                _is_qcore_translate_call(func)
                and len(node.args) >= 2
                and _is_str_literal(node.args[0])
                and _is_str_literal(node.args[1])
            ):
                extractable.add(rel)

    unregistered = sorted(extractable - registered)
    assert not unregistered, f"包含可提取翻译文案但未在 pyproject.toml 登记的文件: {unregistered}"


def test_myapp_en_ts_has_no_unfinished_entries() -> None:
    ts_root = ET.parse(ROOT / "i18n" / "myapp_en.ts").getroot()
    unfinished = [
        msg.findtext("source", default="")
        for msg in ts_root.iter("message")
        if (tr := msg.find("translation")) is not None and tr.attrib.get("type") == "unfinished"
    ]
    assert not unfinished, f"i18n/myapp_en.ts 存在未完成翻译 (type='unfinished'): {unfinished[:10]}"


def test_myapp_en_ts_compiles_with_lrelease(tmp_path: Path) -> None:
    lrelease = shutil.which("pyside6-lrelease")
    if lrelease is None:
        candidate = Path(sys.executable).with_name("pyside6-lrelease.exe" if sys.platform == "win32" else "pyside6-lrelease")
        lrelease = str(candidate)
    assert Path(lrelease).exists(), f"未找到 pyside6-lrelease: {lrelease}"

    out_qm = tmp_path / "myapp_en.qm"
    proc = subprocess.run(
        [lrelease, str(ROOT / "i18n" / "myapp_en.ts"), "-qm", str(out_qm)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"pyside6-lrelease 编译失败:\n{proc.stdout}\n{proc.stderr}"
    assert out_qm.exists() and out_qm.stat().st_size > 0


def test_theme_module_has_no_app_imports() -> None:
    theme_tree = ast.parse((ROOT / "app" / "common" / "theme.py").read_text(encoding="utf-8"))
    bad = _imports_prefix(theme_tree, ("app", "tasks", "module"))
    assert not bad, f"app/common/theme.py 应保持底层无业务依赖，禁止 import: {bad}"


def test_ui_config_does_not_add_new_qss_helpers() -> None:
    ui_tree = ast.parse((ROOT / "app" / "common" / "ui_config.py").read_text(encoding="utf-8"))
    qss_funcs = {
        node.name
        for node in ui_tree.body
        if isinstance(node, ast.FunctionDef) and node.name.endswith("_qss")
    }
    style_consts = {
        target.id
        for node in ui_tree.body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name) and (target.id.endswith("_STYLES") or target.id.endswith("_QSS"))
    }
    _assert_shrinking_allowlist(
        qss_funcs,
        LEGACY_UI_CONFIG_QSS_FUNCS,
        rule="禁止再向 app/common/ui_config.py 新增 *_qss 函数（新控件样式请放在控件自身）",
    )
    _assert_shrinking_allowlist(
        style_consts,
        LEGACY_UI_CONFIG_STYLE_CONSTS,
        rule="禁止再向 app/common/ui_config.py 新增 *_STYLES / *_QSS 常量（新控件样式请放在控件自身）",
    )
