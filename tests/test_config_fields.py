from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, Field, ValidationError
from ruamel.yaml import YAML

from module.config.config_typing import ConfigModel
from module.config.fields import get_field, set_field

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = REPO_ROOT / "module" / "config"
EXAMPLE_PATH = REPO_ROOT / "assets" / "config" / "config.example.yaml"


class _Leaf(BaseModel):
    note: str | None = None


class _Root(BaseModel):
    leaf: _Leaf = Field(default_factory=_Leaf)
    optional_leaf: _Leaf | None = None


def test_nested_field_resolution_and_missing_paths() -> None:
    model = _Root()

    assert get_field(model, "leaf.note", "fallback") is None
    assert get_field(model, "leaf.missing", "fallback") == "fallback"
    assert get_field(model, "optional_leaf.note", "fallback") == "fallback"

    for bad_key in ("missing.note", "optional_leaf.note", "leaf.missing", "leaf.model_dump"):
        with pytest.raises(AttributeError):
            set_field(model, bad_key, "x")


def test_set_field_runs_pydantic_validation_on_config_model() -> None:
    defaults: dict[str, Any] = YAML().load(EXAMPLE_PATH.read_text(encoding="utf-8"))
    cfg_model = ConfigModel(**defaults)

    assert set_field(cfg_model, "use_continuous_combat_select", 3) is True
    assert set_field(cfg_model, "use_continuous_combat_select", 3) is False
    assert cfg_model.use_continuous_combat_select == 3

    # field_validator 下限为 1，验证不是裸 setattr
    assert set_field(cfg_model, "use_continuous_combat_select", 0) is True
    assert cfg_model.use_continuous_combat_select == 1

    with pytest.raises(ValidationError):
        set_field(cfg_model, "use_continuous_combat_select", "not-an-int")
    assert cfg_model.use_continuous_combat_select == 1


def test_module_config_has_zero_qt_or_app_imports() -> None:
    forbidden = {"PySide6", "qfluentwidgets", "app"}
    violations: list[str] = []

    for py_file in sorted(CONFIG_DIR.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in forbidden:
                        violations.append(f"{py_file.name}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.split(".")[0] in forbidden:
                    violations.append(f"{py_file.name}:{node.lineno}: from {node.module}")

    assert violations == []
